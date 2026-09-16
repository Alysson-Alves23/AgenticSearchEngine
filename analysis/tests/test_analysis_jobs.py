from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest

from agent_visibility_analysis.jobs.model import (
    AnalysisBatch,
    AnalysisBatchItem,
    AnalysisFailure,
    AnalysisItemClaim,
    AnalysisJobState,
)
from agent_visibility_analysis.jobs.worker import (
    AnalysisBatchNotRetryableError,
    AnalysisBatchService,
    AnalysisBatchStore,
    AnalysisBatchWorker,
    AnalysisFailureClassifier,
    AnalysisPipelineRunner,
    AnalysisRetryPolicy,
    AnalysisWorkerStatus,
)
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
    AnalysisPipelineResult,
    PipelineReuse,
)

RUN_ID = UUID("10000000-0000-0000-0000-000000000001")
BATCH_ID = UUID("20000000-0000-0000-0000-000000000001")
ITEM_ID = UUID("30000000-0000-0000-0000-000000000001")
CONTEXT_ID = UUID("40000000-0000-0000-0000-000000000001")
CONSOLIDATED_ID = UUID("50000000-0000-0000-0000-000000000001")
NOW = datetime(2026, 9, 11, tzinfo=UTC)
PROFILE_SHA = "a" * 64


def _reference() -> AnalysisContextReference:
    return AnalysisContextReference(
        context_id=CONTEXT_ID,
        context_sha256="b" * 64,
    )


def _claim(*, attempt_count: int = 1, max_attempts: int = 3) -> AnalysisItemClaim:
    return AnalysisItemClaim(
        item_id=ITEM_ID,
        batch_id=BATCH_ID,
        run_id=RUN_ID,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
        lease_token=uuid4(),
        lease_owner="worker-1",
        lease_expires_at=NOW + timedelta(minutes=5),
        context_reference=_reference(),
        analysis_profile=AnalysisPipelineProfile(),
        resolved_profile_sha256=PROFILE_SHA,
    )


def _batch(state: AnalysisJobState) -> AnalysisBatch:
    return AnalysisBatch(
        id=BATCH_ID,
        idempotency_key="execution-1",
        request_sha256="c" * 64,
        context_reference=_reference(),
        analysis_profile=AnalysisPipelineProfile(),
        resolved_profile_sha256=PROFILE_SHA,
        state=state,
        total_items=1,
        succeeded_items=1 if state is AnalysisJobState.SUCCEEDED else 0,
        failed_items=1 if state is AnalysisJobState.FAILED else 0,
        created_at=NOW,
    )


class _Repository:
    def __init__(self, claim: AnalysisItemClaim | None) -> None:
        self.claim = claim
        self.events: list[str] = []
        self.created: dict[str, object] | None = None
        self.failure: dict[str, object] | None = None

    def create_batch(self, **kwargs):
        self.created = kwargs
        return _batch(AnalysisJobState.PENDING)

    def claim_next(self, *, worker_id: str, lease_seconds: int = 120):
        self.events.append("claim")
        value, self.claim = self.claim, None
        return value

    def heartbeat(self, claim, *, lease_seconds=120):
        self.events.append("heartbeat")
        return claim

    def complete(self, claim, *, consolidated_analysis_id):
        self.events.append("complete")
        assert consolidated_analysis_id == CONSOLIDATED_ID
        return _batch(AnalysisJobState.SUCCEEDED)

    def fail(
        self,
        claim,
        *,
        error_code,
        error_summary,
        retryable,
        retry_delay_seconds=0,
    ):
        self.events.append("fail")
        self.failure = {
            "error_code": error_code,
            "error_summary": error_summary,
            "retryable": retryable,
            "retry_delay_seconds": retry_delay_seconds,
        }
        return _batch(
            AnalysisJobState.RETRYABLE_FAILED
            if retryable and claim.attempt_count < claim.max_attempts
            else AnalysisJobState.FAILED
        )


class _Pipeline:
    def __init__(
        self,
        error: Exception | None = None,
        *,
        pause_seconds: float = 0,
    ) -> None:
        self.error = error
        self.pause_seconds = pause_seconds
        self.calls = 0
        self.repository_events: list[str] | None = None

    def profile_sha256(self, profile: AnalysisPipelineProfile) -> str:
        return PROFILE_SHA

    def analyze_run(self, **kwargs) -> AnalysisPipelineResult:
        self.calls += 1
        if self.repository_events is not None:
            assert self.repository_events == ["claim"]
        if self.error is not None:
            raise self.error
        if self.pause_seconds:
            time.sleep(self.pause_seconds)
        ids = [uuid4() for _ in range(6)]
        return AnalysisPipelineResult(
            run_id=RUN_ID,
            normalization_id=ids[0],
            context_id=CONTEXT_ID,
            context_sha256="b" * 64,
            profile_sha256=PROFILE_SHA,
            entity_mention_analysis_id=ids[1],
            recommendation_analysis_id=ids[2],
            perception_analysis_id=ids[3],
            ranking_analysis_id=ids[4],
            citation_attribution_analysis_id=ids[5],
            consolidated_analysis_id=CONSOLIDATED_ID,
            reused=PipelineReuse(
                normalization=False,
                entity_mention=False,
                recommendation=False,
                perception=False,
                ranking=False,
                citation_attribution=False,
            ),
        )


class _Classifier:
    def __init__(self, failure: AnalysisFailure) -> None:
        self.failure = failure

    def classify(self, error: Exception) -> AnalysisFailure:
        return self.failure


def _worker(
    repository: _Repository,
    pipeline: _Pipeline,
    *,
    classifier: _Classifier | None = None,
) -> AnalysisBatchWorker:
    return AnalysisBatchWorker(
        cast(AnalysisBatchStore, repository),
        cast(AnalysisPipelineRunner, pipeline),
        worker_id="worker-1",
        lease_seconds=10,
        heartbeat_seconds=1,
        classifier=cast(AnalysisFailureClassifier | None, classifier),
        retry_policy=AnalysisRetryPolicy(
            base_seconds=5,
            maximum_seconds=60,
            jitter_ratio=0.2,
        ),
        random_source=lambda: 0.5,
    )


def test_batch_service_freezes_resolved_pipeline_profile() -> None:
    repository = _Repository(None)
    pipeline = _Pipeline()
    service = AnalysisBatchService(
        cast(AnalysisBatchStore, repository),
        cast(AnalysisPipelineRunner, pipeline),
    )

    batch = service.create_batch(
        idempotency_key="execution-1",
        run_ids=[RUN_ID],
        context_reference=_reference(),
        analysis_profile=AnalysisPipelineProfile(),
        max_attempts=4,
    )

    assert batch.state is AnalysisJobState.PENDING
    assert repository.created is not None
    assert repository.created["resolved_profile_sha256"] == PROFILE_SHA
    assert repository.created["max_attempts"] == 4


class _RetryRepository(_Repository):
    def __init__(self, source: AnalysisBatch, items: tuple[AnalysisBatchItem, ...]):
        super().__init__(None)
        self.source = source
        self.items = items

    def find_batch(self, batch_id: UUID) -> AnalysisBatch | None:
        return self.source if batch_id == self.source.id else None

    def list_items(self, batch_id: UUID) -> tuple[AnalysisBatchItem, ...]:
        assert batch_id == self.source.id
        return self.items


def _item(run_id: UUID, state: AnalysisJobState) -> AnalysisBatchItem:
    return AnalysisBatchItem(
        id=uuid4(),
        batch_id=BATCH_ID,
        run_id=run_id,
        state=state,
        attempt_count=3 if state is AnalysisJobState.FAILED else 1,
        max_attempts=3,
        available_at=NOW,
        consolidated_analysis_id=(
            CONSOLIDATED_ID if state is AnalysisJobState.SUCCEEDED else None
        ),
        created_at=NOW,
        finished_at=NOW,
        updated_at=NOW,
    )


def test_retry_creates_new_batch_only_for_terminally_failed_items() -> None:
    failed_run = RUN_ID
    succeeded_run = uuid4()
    source = _batch(AnalysisJobState.FAILED).model_copy(
        update={"total_items": 2, "succeeded_items": 1, "failed_items": 1}
    )
    repository = _RetryRepository(
        source,
        (
            _item(failed_run, AnalysisJobState.FAILED),
            _item(succeeded_run, AnalysisJobState.SUCCEEDED),
        ),
    )
    service = AnalysisBatchService(
        cast(AnalysisBatchStore, repository),
        cast(AnalysisPipelineRunner, _Pipeline()),
    )

    retry = service.retry_batch(
        batch_id=BATCH_ID,
        idempotency_key="execution-1-retry-1",
    )

    assert retry.state is AnalysisJobState.PENDING
    assert repository.created is not None
    assert repository.created["run_ids"] == [failed_run]
    assert repository.created["resolved_profile_sha256"] == PROFILE_SHA
    assert repository.created["max_attempts"] == 3


def test_retry_rejects_non_terminal_batch() -> None:
    repository = _RetryRepository(
        _batch(AnalysisJobState.RUNNING),
        (_item(RUN_ID, AnalysisJobState.FAILED),),
    )
    service = AnalysisBatchService(
        cast(AnalysisBatchStore, repository),
        cast(AnalysisPipelineRunner, _Pipeline()),
    )

    with pytest.raises(AnalysisBatchNotRetryableError):
        service.retry_batch(
            batch_id=BATCH_ID,
            idempotency_key="execution-1-retry-early",
        )


def test_worker_executes_pipeline_outside_claim_and_completes() -> None:
    repository = _Repository(_claim())
    pipeline = _Pipeline()
    pipeline.repository_events = repository.events

    result = _worker(repository, pipeline).process_one()

    assert result.status is AnalysisWorkerStatus.SUCCEEDED
    assert result.consolidated_analysis_id == CONSOLIDATED_ID
    assert pipeline.calls == 1
    assert repository.events == ["claim", "complete"]


def test_worker_schedules_bounded_retry_with_exponential_jitter() -> None:
    repository = _Repository(_claim(attempt_count=2, max_attempts=3))
    pipeline = _Pipeline(RuntimeError("provider overloaded"))
    classifier = _Classifier(
        AnalysisFailure(
            code="JUDGE_PROVIDER_ERROR",
            summary="provider overloaded",
            retryable=True,
        )
    )

    result = _worker(repository, pipeline, classifier=classifier).process_one()

    assert result.status is AnalysisWorkerStatus.RETRY_SCHEDULED
    assert repository.failure == {
        "error_code": "JUDGE_PROVIDER_ERROR",
        "error_summary": "provider overloaded",
        "retryable": True,
        "retry_delay_seconds": 11.0,
    }


def test_worker_stops_retrying_at_max_attempts() -> None:
    repository = _Repository(_claim(attempt_count=3, max_attempts=3))
    pipeline = _Pipeline(RuntimeError("still unavailable"))
    classifier = _Classifier(
        AnalysisFailure(
            code="JUDGE_PROVIDER_ERROR",
            summary="still unavailable",
            retryable=True,
        )
    )

    result = _worker(repository, pipeline, classifier=classifier).process_one()

    assert result.status is AnalysisWorkerStatus.FAILED
    assert repository.failure is not None
    assert repository.failure["retry_delay_seconds"] == 0


def test_worker_rejects_unavailable_resolved_profile_without_paid_call() -> None:
    claim = _claim().model_copy(update={"resolved_profile_sha256": "d" * 64})
    repository = _Repository(claim)
    pipeline = _Pipeline()

    result = _worker(repository, pipeline).process_one()

    assert result.status is AnalysisWorkerStatus.FAILED
    assert result.error_code == "ANALYSIS_PROFILE_UNAVAILABLE"
    assert pipeline.calls == 0
    assert repository.failure is not None
    assert repository.failure["retryable"] is False


def test_worker_renews_lease_while_pipeline_is_running() -> None:
    repository = _Repository(_claim())
    pipeline = _Pipeline(pause_seconds=0.05)
    worker = AnalysisBatchWorker(
        cast(AnalysisBatchStore, repository),
        cast(AnalysisPipelineRunner, pipeline),
        worker_id="worker-1",
        lease_seconds=2,
        heartbeat_seconds=0.01,
    )

    result = worker.process_one()

    assert result.status is AnalysisWorkerStatus.SUCCEEDED
    assert "heartbeat" in repository.events
    assert repository.events[-1] == "complete"


def test_idle_worker_does_not_invoke_pipeline() -> None:
    repository = _Repository(None)
    pipeline = _Pipeline()

    result = _worker(repository, pipeline).process_one()

    assert result.status is AnalysisWorkerStatus.IDLE
    assert pipeline.calls == 0
    assert repository.events == ["claim"]
