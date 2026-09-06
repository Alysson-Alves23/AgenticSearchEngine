from __future__ import annotations

from dataclasses import dataclass
from time import sleep
from uuid import UUID

from agent_visibility_analysis.normalization.pending_repository import (
    PendingRunCursor,
    PendingRunRepository,
)
from agent_visibility_analysis.normalization.registry import NormalizerRegistry
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.normalization.use_case import (
    ProbeNormalizationUseCase,
)


@dataclass(frozen=True)
class RunProcessingFailure:
    run_id: UUID
    attempts: int
    error: str


@dataclass(frozen=True)
class ProcessingBatchResult:
    processed: int
    skipped: int
    failures: tuple[RunProcessingFailure, ...]
    next_cursor: PendingRunCursor | None


class PendingRunProcessor:
    def __init__(
        self,
        pending_repository: PendingRunRepository,
        normalization_repository: NormalizationRepository,
        use_case: ProbeNormalizationUseCase,
        registry: NormalizerRegistry | None = None,
        *,
        retry_attempts: int = 1,
        retry_delay_seconds: float = 0.0,
    ) -> None:
        if retry_attempts < 1:
            raise ValueError("retry_attempts must be positive")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds cannot be negative")
        self._pending_repository = pending_repository
        self._normalization_repository = normalization_repository
        self._use_case = use_case
        self._registry = registry or NormalizerRegistry()
        self._retry_attempts = retry_attempts
        self._retry_delay_seconds = retry_delay_seconds

    def process_pending(
        self,
        *,
        limit: int = 100,
        after: PendingRunCursor | None = None,
    ) -> ProcessingBatchResult:
        page = self._pending_repository.find_pending(
            self._registry.registrations(),
            limit=limit,
            after=after,
        )
        processed = 0
        skipped = 0
        failures: list[RunProcessingFailure] = []

        for pending in page.runs:
            with self._pending_repository.claim(
                pending.run_id,
                pending.normalizer,
                pending.normalizer_version,
            ) as claimed:
                if not claimed:
                    skipped += 1
                    continue

                if self._normalization_repository.exists(
                    pending.run_id,
                    pending.normalizer,
                    pending.normalizer_version,
                ):
                    skipped += 1
                    continue

                failure = self._process_one(pending.run_id)
                if failure is None:
                    processed += 1
                else:
                    failures.append(failure)

        return ProcessingBatchResult(
            processed=processed,
            skipped=skipped,
            failures=tuple(failures),
            next_cursor=page.next_cursor,
        )

    def _process_one(self, run_id: UUID) -> RunProcessingFailure | None:
        last_error: Exception | None = None
        for attempt in range(1, self._retry_attempts + 1):
            try:
                self._use_case.normalize_run(run_id)
                return None
            except Exception as error:  # noqa: BLE001
                last_error = error
                if attempt < self._retry_attempts and self._retry_delay_seconds:
                    sleep(self._retry_delay_seconds)

        assert last_error is not None
        return RunProcessingFailure(
            run_id=run_id,
            attempts=self._retry_attempts,
            error=f"{type(last_error).__name__}: {last_error}",
        )
