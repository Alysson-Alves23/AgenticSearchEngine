from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from agent_visibility_analysis.normalization.model import (
    NormalizedProbe,
)
from agent_visibility_analysis.normalization.pending_repository import (
    PendingRun,
    PendingRunPage,
    PendingRunRepository,
)
from agent_visibility_analysis.normalization.processor import (
    PendingRunProcessor,
)
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.normalization.use_case import (
    NormalizationRunner,
)

RUN_1 = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
RUN_2 = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
RUN_3 = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
NOW = datetime(2026, 9, 6, tzinfo=UTC)


class FakePendingRepository:
    def __init__(self, runs: tuple[PendingRun, ...]) -> None:
        self.runs = runs
        self.claimed: list[UUID] = []
        self.registrations = None

    def find_pending(self, registrations, *, limit, after=None):
        self.registrations = registrations
        return PendingRunPage(self.runs[:limit], None)

    @contextmanager
    def claim(self, run_id, normalizer, normalizer_version) -> Iterator[bool]:
        self.claimed.append(run_id)
        yield run_id != RUN_3


class FakeNormalizationRepository:
    def __init__(self, existing: set[UUID]) -> None:
        self.existing = existing

    def exists(self, run_id, normalizer, normalizer_version):
        return run_id in self.existing


class FakeUseCase:
    def __init__(
        self,
        failures_before_success: dict[UUID, int],
        registrations: tuple[tuple[str, str, str, str], ...],
    ) -> None:
        self.failures_before_success = failures_before_success
        self._registrations = registrations
        self.attempts: dict[UUID, int] = {}

    def registrations(self) -> tuple[tuple[str, str, str, str], ...]:
        return self._registrations

    def normalize_run(self, run_id: UUID) -> NormalizedProbe:
        attempt = self.attempts.get(run_id, 0) + 1
        self.attempts[run_id] = attempt
        if attempt <= self.failures_before_success.get(run_id, 0):
            raise RuntimeError(f"transient failure for {run_id}")
        return cast(NormalizedProbe, None)


def pending(run_id: UUID) -> PendingRun:
    return PendingRun(
        run_id=run_id,
        created_at=NOW,
        normalizer="gemini-generate-content",
        normalizer_version="1.0.0",
    )


def test_claimed_run_failure_isolated_and_claim_conflict_is_skipped() -> None:
    pending_repository = FakePendingRepository(
        (pending(RUN_1), pending(RUN_2), pending(RUN_3))
    )
    normalization_repository = FakeNormalizationRepository(set())
    registrations = (
        ("custom", "surface", "custom-normalizer", "2.0.0"),
    )
    use_case = FakeUseCase({RUN_1: 2, RUN_2: 5}, registrations)
    processor = PendingRunProcessor(
        cast(PendingRunRepository, pending_repository),
        cast(NormalizationRepository, normalization_repository),
        cast(NormalizationRunner, use_case),
        retry_attempts=3,
    )

    result = processor.process_pending(limit=10)

    assert result.processed == 1
    assert result.skipped == 1
    assert len(result.failures) == 1
    assert result.failures[0].run_id == RUN_2
    assert result.failures[0].attempts == 3
    assert use_case.attempts[RUN_1] == 3
    assert use_case.attempts[RUN_2] == 3
    assert pending_repository.registrations == registrations
