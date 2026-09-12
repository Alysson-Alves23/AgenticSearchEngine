from __future__ import annotations

import random
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel

from agent_visibility_analysis.jobs.model import (
    AnalysisBatch,
    AnalysisBatchItem,
    AnalysisFailure,
    AnalysisItemClaim,
    AnalysisJobState,
)
from agent_visibility_analysis.jobs.repository import AnalysisLeaseLostError
from agent_visibility_analysis.probe_analysis.gemini_transport import (
    GeminiError,
    GeminiProviderError,
    GeminiStructuredOutputError,
    GeminiTimeoutError,
)
from agent_visibility_analysis.probe_analysis.ollama_transport import (
    OllamaError,
    OllamaProviderError,
    OllamaStructuredOutputError,
    OllamaTimeoutError,
)
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
    AnalysisPipelineResult,
)


class AnalysisBatchStore(Protocol):
    def create_batch(
        self,
        *,
        idempotency_key: str,
        run_ids: Sequence[UUID],
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
        resolved_profile_sha256: str,
        max_attempts: int = 3,
    ) -> AnalysisBatch: ...

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None: ...

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]: ...

    def claim_next(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 120,
        batch_id: UUID | None = None,
    ) -> AnalysisItemClaim | None: ...

    def heartbeat(
        self,
        claim: AnalysisItemClaim,
        *,
        lease_seconds: int = 120,
    ) -> AnalysisItemClaim: ...

    def complete(
        self,
        claim: AnalysisItemClaim,
        *,
        consolidated_analysis_id: UUID,
    ) -> AnalysisBatch: ...

    def fail(
        self,
        claim: AnalysisItemClaim,
        *,
        error_code: str,
        error_summary: str,
        retryable: bool,
        retry_delay_seconds: float = 0,
    ) -> AnalysisBatch: ...


class AnalysisPipelineRunner(Protocol):
    def profile_sha256(self, profile: AnalysisPipelineProfile) -> str: ...

    def analyze_run(
        self,
        *,
        run_id: UUID,
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
    ) -> AnalysisPipelineResult: ...


class AnalysisFailureClassifier(Protocol):
    def classify(self, error: Exception) -> AnalysisFailure: ...


class AnalysisBatchNotFoundError(LookupError):
    """The requested durable batch does not exist."""


class AnalysisBatchNotRetryableError(RuntimeError):
    """A retry was requested before a batch reached terminal failure."""


class DefaultAnalysisFailureClassifier:
    """Separate transient provider failures from deterministic contract errors."""

    def classify(self, error: Exception) -> AnalysisFailure:
        if isinstance(error, (GeminiTimeoutError, OllamaTimeoutError, TimeoutError)):
            return AnalysisFailure(
                code="JUDGE_TIMEOUT",
                summary="Judge request timed out",
                retryable=True,
            )
        if isinstance(error, (GeminiProviderError, OllamaProviderError)):
            return AnalysisFailure(
                code="JUDGE_PROVIDER_ERROR",
                summary="Judge provider request failed",
                retryable=True,
            )
        if isinstance(
            error,
            (GeminiStructuredOutputError, OllamaStructuredOutputError),
        ):
            return AnalysisFailure(
                code="JUDGE_OUTPUT_INVALID",
                summary="Judge returned invalid structured output",
                retryable=True,
            )
        if isinstance(error, (GeminiError, OllamaError)):
            return AnalysisFailure(
                code="JUDGE_RESULT_INVALID",
                summary="Judge result could not be validated",
                retryable=True,
            )
        if isinstance(error, (ConnectionError, OSError)):
            return AnalysisFailure(
                code="ANALYSIS_DEPENDENCY_UNAVAILABLE",
                summary="Analysis dependency is unavailable",
                retryable=True,
            )
        return AnalysisFailure(
            code="ANALYSIS_CONTRACT_ERROR",
            summary=f"Analysis failed with {type(error).__name__}",
            retryable=False,
        )


@dataclass(frozen=True)
class AnalysisRetryPolicy:
    base_seconds: float = 5
    maximum_seconds: float = 300
    jitter_ratio: float = 0.2

    def __post_init__(self) -> None:
        if self.base_seconds <= 0:
            raise ValueError("base_seconds must be positive")
        if self.maximum_seconds < self.base_seconds:
            raise ValueError("maximum_seconds must not be below base_seconds")
        if not 0 <= self.jitter_ratio <= 1:
            raise ValueError("jitter_ratio must be between zero and one")

    def delay(self, attempt_count: int, random_value: float) -> float:
        if attempt_count < 1:
            raise ValueError("attempt_count must be positive")
        if not 0 <= random_value <= 1:
            raise ValueError("random_value must be between zero and one")
        base = min(
            self.maximum_seconds,
            self.base_seconds * (2 ** (attempt_count - 1)),
        )
        jitter = base * self.jitter_ratio * random_value
        return min(self.maximum_seconds, base + jitter)


class AnalysisWorkerStatus(str, Enum):
    IDLE = "IDLE"
    SUCCEEDED = "SUCCEEDED"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    FAILED = "FAILED"
    LEASE_LOST = "LEASE_LOST"


class AnalysisWorkerResult(BaseModel):
    status: AnalysisWorkerStatus
    item_id: UUID | None = None
    batch_id: UUID | None = None
    run_id: UUID | None = None
    consolidated_analysis_id: UUID | None = None
    error_code: str | None = None


class AnalysisBatchService:
    """Create idempotent batches frozen to the currently resolved profile."""

    def __init__(
        self,
        repository: AnalysisBatchStore,
        pipeline: AnalysisPipelineRunner,
    ) -> None:
        self._repository = repository
        self._pipeline = pipeline

    def create_batch(
        self,
        *,
        idempotency_key: str,
        run_ids: Sequence[UUID],
        context_reference: AnalysisContextReference,
        analysis_profile: AnalysisPipelineProfile,
        max_attempts: int = 3,
    ) -> AnalysisBatch:
        return self._repository.create_batch(
            idempotency_key=idempotency_key,
            run_ids=run_ids,
            context_reference=context_reference,
            analysis_profile=analysis_profile,
            resolved_profile_sha256=self._pipeline.profile_sha256(analysis_profile),
            max_attempts=max_attempts,
        )

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None:
        return self._repository.find_batch(batch_id)

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]:
        return self._repository.list_items(batch_id)

    def retry_batch(
        self,
        *,
        batch_id: UUID,
        idempotency_key: str,
    ) -> AnalysisBatch:
        source = self._repository.find_batch(batch_id)
        if source is None:
            raise AnalysisBatchNotFoundError(f"Analysis batch not found: {batch_id}")
        if source.state is not AnalysisJobState.FAILED:
            raise AnalysisBatchNotRetryableError(
                "Only a terminally failed analysis batch can be retried"
            )

        failed_items = tuple(
            item
            for item in self._repository.list_items(batch_id)
            if item.state is AnalysisJobState.FAILED
        )
        if not failed_items:
            raise AnalysisBatchNotRetryableError(
                "Analysis batch has no terminally failed items"
            )

        return self._repository.create_batch(
            idempotency_key=idempotency_key,
            run_ids=[item.run_id for item in failed_items],
            context_reference=source.context_reference,
            analysis_profile=source.analysis_profile,
            resolved_profile_sha256=source.resolved_profile_sha256,
            max_attempts=max(item.max_attempts for item in failed_items),
        )


class AnalysisBatchWorker:
    """Claim, execute, and record one durable item without a long DB transaction."""

    def __init__(
        self,
        repository: AnalysisBatchStore,
        pipeline: AnalysisPipelineRunner,
        *,
        worker_id: str,
        lease_seconds: int = 300,
        heartbeat_seconds: float = 60,
        classifier: AnalysisFailureClassifier | None = None,
        retry_policy: AnalysisRetryPolicy | None = None,
        random_source: Callable[[], float] = random.random,
    ) -> None:
        if heartbeat_seconds <= 0 or heartbeat_seconds >= lease_seconds:
            raise ValueError("heartbeat_seconds must be positive and below the lease")
        self._repository = repository
        self._pipeline = pipeline
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._heartbeat_seconds = heartbeat_seconds
        self._classifier = classifier or DefaultAnalysisFailureClassifier()
        self._retry_policy = retry_policy or AnalysisRetryPolicy()
        self._random_source = random_source

    def process_one(self) -> AnalysisWorkerResult:
        claim = self._repository.claim_next(
            worker_id=self._worker_id,
            lease_seconds=self._lease_seconds,
        )
        if claim is None:
            return AnalysisWorkerResult(status=AnalysisWorkerStatus.IDLE)

        expected_profile = self._pipeline.profile_sha256(claim.analysis_profile)
        if expected_profile != claim.resolved_profile_sha256:
            return self._record_failure(
                claim,
                AnalysisFailure(
                    code="ANALYSIS_PROFILE_UNAVAILABLE",
                    summary=(
                        "Worker component versions do not match the batch profile"
                    ),
                    retryable=False,
                ),
            )

        heartbeat = _LeaseHeartbeat(
            self._repository,
            claim,
            lease_seconds=self._lease_seconds,
            heartbeat_seconds=self._heartbeat_seconds,
        )
        heartbeat.start()
        try:
            result = self._pipeline.analyze_run(
                run_id=claim.run_id,
                context_reference=claim.context_reference,
                analysis_profile=claim.analysis_profile,
            )
        except Exception as error:  # noqa: BLE001 - isolate every durable item failure
            heartbeat.stop()
            if heartbeat.lease_lost:
                return self._lease_lost(claim)
            return self._record_failure(claim, self._classifier.classify(error))
        heartbeat.stop()
        if heartbeat.lease_lost:
            return self._lease_lost(claim)

        try:
            self._repository.complete(
                claim,
                consolidated_analysis_id=result.consolidated_analysis_id,
            )
        except AnalysisLeaseLostError:
            return self._lease_lost(claim)
        return AnalysisWorkerResult(
            status=AnalysisWorkerStatus.SUCCEEDED,
            item_id=claim.item_id,
            batch_id=claim.batch_id,
            run_id=claim.run_id,
            consolidated_analysis_id=result.consolidated_analysis_id,
        )

    def _record_failure(
        self,
        claim: AnalysisItemClaim,
        failure: AnalysisFailure,
    ) -> AnalysisWorkerResult:
        will_retry = failure.retryable and claim.attempt_count < claim.max_attempts
        delay = (
            self._retry_policy.delay(claim.attempt_count, self._random_source())
            if will_retry
            else 0
        )
        try:
            self._repository.fail(
                claim,
                error_code=failure.code,
                error_summary=failure.summary,
                retryable=failure.retryable,
                retry_delay_seconds=delay,
            )
        except AnalysisLeaseLostError:
            return self._lease_lost(claim)
        return AnalysisWorkerResult(
            status=(
                AnalysisWorkerStatus.RETRY_SCHEDULED
                if will_retry
                else AnalysisWorkerStatus.FAILED
            ),
            item_id=claim.item_id,
            batch_id=claim.batch_id,
            run_id=claim.run_id,
            error_code=failure.code,
        )

    @staticmethod
    def _lease_lost(claim: AnalysisItemClaim) -> AnalysisWorkerResult:
        return AnalysisWorkerResult(
            status=AnalysisWorkerStatus.LEASE_LOST,
            item_id=claim.item_id,
            batch_id=claim.batch_id,
            run_id=claim.run_id,
            error_code="LEASE_LOST",
        )


class _LeaseHeartbeat:
    def __init__(
        self,
        repository: AnalysisBatchStore,
        claim: AnalysisItemClaim,
        *,
        lease_seconds: int,
        heartbeat_seconds: float,
    ) -> None:
        self._repository = repository
        self._claim = claim
        self._lease_seconds = lease_seconds
        self._heartbeat_seconds = heartbeat_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            name=f"analysis-heartbeat-{claim.item_id}",
            daemon=True,
        )
        self.lease_lost = False

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        if self._thread.is_alive():
            self.lease_lost = True

    def _run(self) -> None:
        while not self._stop.wait(self._heartbeat_seconds):
            try:
                self._claim = self._repository.heartbeat(
                    self._claim,
                    lease_seconds=self._lease_seconds,
                )
            except Exception:  # noqa: BLE001 - a failed heartbeat loses the lease
                self.lease_lost = True
                return


__all__ = [
    "AnalysisBatchNotFoundError",
    "AnalysisBatchNotRetryableError",
    "AnalysisBatchService",
    "AnalysisBatchWorker",
    "AnalysisFailureClassifier",
    "AnalysisRetryPolicy",
    "AnalysisWorkerResult",
    "AnalysisWorkerStatus",
    "DefaultAnalysisFailureClassifier",
]
