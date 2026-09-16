from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.jobs.model import AnalysisJobState
from agent_visibility_analysis.jobs.repository import (
    AnalysisBatchConflictError,
    AnalysisBatchRepository,
    AnalysisLeaseLostError,
)
from agent_visibility_analysis.jobs.worker import AnalysisBatchService
from agent_visibility_analysis.normalization.model import NormalizationStatus
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
    AnalysisContext,
    ConsolidatedProbeAnalysis,
    ConsolidatedProbeSources,
    EntityDefinition,
)
from agent_visibility_analysis.probe_analysis.pipeline import (
    AnalysisContextReference,
    AnalysisPipelineProfile,
)
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)

RUN_1 = UUID("10000000-0000-0000-0000-000000000061")
RUN_2 = UUID("10000000-0000-0000-0000-000000000062")
PROFILE_SHA = "d" * 64


def _database_url() -> str:
    value = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")
    return value


def _repositories() -> tuple[
    AnalysisBatchRepository,
    AnalysisContextRepository,
    ProbeAnalysisRepository,
]:
    dsn = _database_url()

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn)

    return (
        AnalysisBatchRepository(connect),
        AnalysisContextRepository(connect),
        ProbeAnalysisRepository(connect),
    )


def _context(repository: AnalysisContextRepository) -> AnalysisContextReference:
    persisted = repository.save(
        AnalysisContext(
            language="pt-BR",
            entities=[
                EntityDefinition(
                    entity_id=uuid4(),
                    canonical_name="HubSpot",
                    domains=["hubspot.com"],
                )
            ],
        )
    )
    return AnalysisContextReference(
        context_id=persisted.id,
        context_sha256=persisted.document_sha256,
    )


def _consolidated(
    repository: ProbeAnalysisRepository,
    *,
    run_id: UUID,
    context_reference: AnalysisContextReference,
) -> UUID:
    def reference(name: str) -> AnalysisComponentReference:
        return AnalysisComponentReference(
            analysis_id=uuid4(),
            analysis_type=name,
            document_sha256=uuid4().hex * 2,
        )

    document = ConsolidatedProbeAnalysis(
        run_id=run_id,
        normalization_id=None,
        context_id=context_reference.context_id,
        context_sha256=context_reference.context_sha256,
        schema_version="1.0",
        normalization_status=NormalizationStatus.NORMALIZED,
        language="pt-BR",
        text_available=True,
        analyzer="consolidated-probe",
        analyzer_version="1.0.0",
        sources=ConsolidatedProbeSources(
            entity_mention=reference("entity_mention"),
            recommendation=reference("recommendation"),
            perception=reference("perception"),
            ranking=reference("ranking"),
            citation_attribution=reference("citation_attribution"),
        ),
    )
    return repository.save(ConsolidatedProbeAnalysis.ANALYSIS_TYPE, document)


def test_postgres_batch_is_idempotent_and_workers_claim_distinct_items() -> None:
    batches, contexts, analyses = _repositories()
    reference = _context(contexts)
    key = f"analysis-batch-{uuid4()}"
    profile = AnalysisPipelineProfile()

    first = batches.create_batch(
        idempotency_key=key,
        run_ids=[RUN_1, RUN_2],
        context_reference=reference,
        analysis_profile=profile,
        resolved_profile_sha256=PROFILE_SHA,
    )
    second = batches.create_batch(
        idempotency_key=key,
        run_ids=[RUN_2, RUN_1],
        context_reference=reference,
        analysis_profile=profile,
        resolved_profile_sha256=PROFILE_SHA,
    )

    assert second.id == first.id
    with pytest.raises(AnalysisBatchConflictError):
        batches.create_batch(
            idempotency_key=key,
            run_ids=[RUN_1],
            context_reference=reference,
            analysis_profile=profile,
            resolved_profile_sha256=PROFILE_SHA,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = tuple(
            executor.map(
                lambda worker: batches.claim_next(
                    worker_id=worker,
                    lease_seconds=60,
                    batch_id=first.id,
                ),
                ("worker-a", "worker-b"),
            )
        )
    assert all(claim is not None for claim in claims)
    claimed = [claim for claim in claims if claim is not None]
    assert len({claim.item_id for claim in claimed}) == 2
    assert {claim.run_id for claim in claimed} == {RUN_1, RUN_2}

    first_claim, second_claim = claimed
    failed_batch = batches.fail(
        first_claim,
        error_code="JUDGE_PROVIDER_ERROR",
        error_summary="provider overloaded",
        retryable=True,
        retry_delay_seconds=0,
    )
    assert failed_batch.state in {
        AnalysisJobState.RUNNING,
        AnalysisJobState.RETRYABLE_FAILED,
    }
    second_analysis_id = _consolidated(
        analyses,
        run_id=second_claim.run_id,
        context_reference=reference,
    )
    batches.complete(
        second_claim,
        consolidated_analysis_id=second_analysis_id,
    )

    retry_claim = batches.claim_next(
        worker_id="worker-c",
        lease_seconds=60,
        batch_id=first.id,
    )
    assert retry_claim is not None
    assert retry_claim.item_id == first_claim.item_id
    assert retry_claim.attempt_count == 2
    first_analysis_id = _consolidated(
        analyses,
        run_id=retry_claim.run_id,
        context_reference=reference,
    )
    completed = batches.complete(
        retry_claim,
        consolidated_analysis_id=first_analysis_id,
    )

    assert completed.state is AnalysisJobState.SUCCEEDED
    assert completed.succeeded_items == 2
    assert completed.failed_items == 0
    items = batches.list_items(first.id)
    assert all(item.state is AnalysisJobState.SUCCEEDED for item in items)
    assert {item.attempt_count for item in items} == {1, 2}


def test_postgres_expired_lease_is_recovered_and_stale_worker_is_rejected() -> None:
    batches, contexts, _ = _repositories()
    reference = _context(contexts)
    batch = batches.create_batch(
        idempotency_key=f"analysis-lease-{uuid4()}",
        run_ids=[RUN_1],
        context_reference=reference,
        analysis_profile=AnalysisPipelineProfile(),
        resolved_profile_sha256=PROFILE_SHA,
        max_attempts=2,
    )
    stale = batches.claim_next(
        worker_id="worker-stale",
        lease_seconds=60,
        batch_id=batch.id,
    )
    assert stale is not None

    with psycopg.connect(_database_url()) as connection:
        connection.execute(
            """
            UPDATE analysis.analysis_batch_items
            SET lease_expires_at = clock_timestamp() - interval '1 second'
            WHERE id = %s
            """,
            (stale.item_id,),
        )

    recovered = batches.claim_next(
        worker_id="worker-recovery",
        lease_seconds=60,
        batch_id=batch.id,
    )
    assert recovered is not None
    assert recovered.item_id == stale.item_id
    assert recovered.lease_token != stale.lease_token
    assert recovered.attempt_count == 2
    with pytest.raises(AnalysisLeaseLostError):
        batches.heartbeat(stale, lease_seconds=60)

    terminal = batches.fail(
        recovered,
        error_code="ANALYSIS_CONTRACT_ERROR",
        error_summary="invalid deterministic result",
        retryable=False,
    )
    assert terminal.id == batch.id
    assert terminal.state is AnalysisJobState.FAILED
    assert terminal.failed_items == 1


class _ProfilePipeline:
    def profile_sha256(self, profile: AnalysisPipelineProfile) -> str:
        return PROFILE_SHA


def test_postgres_command_api_is_idempotent_and_retry_preserves_source() -> None:
    batches, _, _ = _repositories()
    external_execution_id = f"analysis-api-{uuid4()}"
    retry_execution_id = f"analysis-api-retry-{uuid4()}"
    token = "postgres-command-token"
    service = AnalysisBatchService(batches, _ProfilePipeline())  # type: ignore[arg-type]
    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=_database_url(),
        ANALYSIS_INTERNAL_TOKEN=token,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=2,
    )
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(
        create_app(
            settings=settings,
            analysis_batch_commands=service,
        )
    ) as client:
        context_payload = {
            "schema_version": "analysis-context/1.0",
            "language": "pt-BR",
            "entities": [
                {
                    "entity_id": str(uuid4()),
                    "canonical_name": "HubSpot",
                    "aliases": ["HubSpot CRM"],
                    "domains": ["hubspot.com"],
                }
            ],
        }
        context = client.post(
            "/internal/v1/analysis/contexts",
            json=context_payload,
            headers=headers,
        )
        repeated_context = client.post(
            "/internal/v1/analysis/contexts",
            json=context_payload,
            headers=headers,
        )
        payload = {
            "external_execution_id": external_execution_id,
            "analysis_context_id": context.json()["context_id"],
            "analysis_context_sha256": context.json()["context_sha256"],
            "run_ids": [str(RUN_1)],
            "analysis_profile": AnalysisPipelineProfile().model_dump(mode="json"),
            "max_attempts": 1,
        }
        first = client.post(
            "/internal/v1/analysis/batches",
            json=payload,
            headers=headers,
        )
        repeated = client.post(
            "/internal/v1/analysis/batches",
            json=payload,
            headers=headers,
        )
        batch_id = UUID(first.json()["analysis_batch_id"])
        claim = batches.claim_next(
            worker_id="command-api-test",
            lease_seconds=60,
            batch_id=batch_id,
        )
        assert claim is not None
        batches.fail(
            claim,
            error_code="ANALYSIS_CONTRACT_ERROR",
            error_summary="deterministic test failure",
            retryable=False,
        )
        failed_detail = client.get(
            f"/internal/v1/analysis/batches/{batch_id}",
            headers=headers,
        )
        retry = client.post(
            f"/internal/v1/analysis/batches/{batch_id}/retry",
            json={"external_execution_id": retry_execution_id},
            headers=headers,
        )
        repeated_retry = client.post(
            f"/internal/v1/analysis/batches/{batch_id}/retry",
            json={"external_execution_id": retry_execution_id},
            headers=headers,
        )

    assert context.status_code == 201
    assert repeated_context.status_code == 201
    assert repeated_context.json() == context.json()
    assert first.status_code == 202
    assert repeated.status_code == 202
    assert repeated.json()["analysis_batch_id"] == first.json()["analysis_batch_id"]
    assert failed_detail.status_code == 200
    assert failed_detail.json()["status"] == "FAILED"
    assert failed_detail.json()["items"][0]["last_error_code"] == (
        "ANALYSIS_CONTRACT_ERROR"
    )
    assert retry.status_code == 202
    assert repeated_retry.status_code == 202
    assert repeated_retry.json()["analysis_batch_id"] == retry.json()[
        "analysis_batch_id"
    ]
    assert retry.json()["analysis_batch_id"] != str(batch_id)
    source = batches.find_batch(batch_id)
    assert source is not None
    assert source.state is AnalysisJobState.FAILED
