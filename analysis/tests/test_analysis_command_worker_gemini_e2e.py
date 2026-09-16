from __future__ import annotations

import json
import os
from typing import cast
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from agent_visibility_analysis.api.app import create_app
from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.jobs.runtime import AnalysisRuntime
from agent_visibility_analysis.jobs.worker import AnalysisWorkerStatus
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    ConsolidatedProbeAnalysis,
    EntityDefinition,
    RecommendationAnalysis,
    RecommendationDecision,
    RecommendationStrength,
)
from agent_visibility_analysis.probe_analysis.pipeline import AnalysisPipelineProfile
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)

RUN_ID = UUID("10000000-0000-0000-0000-000000000061")
HUBSPOT_ID = UUID("70000000-0000-0000-0000-000000000071")
SALESFORCE_ID = UUID("70000000-0000-0000-0000-000000000072")
RESPONSE_TEXT = "HubSpot é popular, mas para este cenário eu escolheria Salesforce."


def test_real_gemini_command_worker_pipeline_is_opt_in() -> None:
    database_url = os.getenv("ANALYSIS_TEST_DATABASE_URL")
    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_ANALYSIS_E2E_MODEL") or os.getenv(
        "ANALYSIS_JUDGE_MODEL"
    )
    if not database_url or not api_key or not model:
        pytest.skip(
            "Set ANALYSIS_TEST_DATABASE_URL, GEMINI_API_KEY and "
            "GEMINI_ANALYSIS_E2E_MODEL/ANALYSIS_JUDGE_MODEL"
        )

    token = "real-gemini-e2e-token"
    settings = ApiSettings(
        ANALYSIS_DATABASE_URL=database_url,
        ANALYSIS_INTERNAL_TOKEN=token,
        ANALYSIS_JUDGE_PROVIDER="gemini",
        ANALYSIS_JUDGE_MODEL=model,
        GEMINI_API_KEY=api_key,
        ANALYSIS_DATABASE_POOL_MIN_SIZE=0,
        ANALYSIS_DATABASE_POOL_MAX_SIZE=5,
        ANALYSIS_JUDGE_TIMEOUT_SECONDS=60,
        ANALYSIS_WORKER_LEASE_SECONDS=180,
        ANALYSIS_WORKER_HEARTBEAT_SECONDS=30,
    )
    application = create_app(settings=settings)
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(application) as client:
        contexts = AnalysisContextRepository(application.state.database.connection)
        persisted_context = contexts.save(
            AnalysisContext(
                language="pt-BR",
                entities=[
                    EntityDefinition(
                        entity_id=HUBSPOT_ID,
                        canonical_name="HubSpot",
                        domains=["hubspot.com"],
                    ),
                    EntityDefinition(
                        entity_id=SALESFORCE_ID,
                        canonical_name="Salesforce",
                        domains=["salesforce.com"],
                    ),
                ],
            )
        )
        command = client.post(
            "/internal/v1/analysis/batches",
            headers=headers,
            json={
                "external_execution_id": "real-gemini-command-worker-e2e-v1",
                "analysis_context_id": str(persisted_context.id),
                "analysis_context_sha256": persisted_context.document_sha256,
                "run_ids": [str(RUN_ID)],
                "analysis_profile": AnalysisPipelineProfile().model_dump(
                    mode="json"
                ),
                "max_attempts": 1,
            },
        )
        assert command.status_code == 202

        runtime = cast(AnalysisRuntime, application.state.analysis_runtime)
        worker_result = runtime.worker.process_one()
        batch_id = command.json()["analysis_batch_id"]
        detail = client.get(
            f"/internal/v1/analysis/batches/{batch_id}",
            headers=headers,
        )
        if worker_result.status is not AnalysisWorkerStatus.SUCCEEDED:
            pytest.fail(
                "Real Gemini worker did not succeed: "
                + json.dumps(detail.json(), ensure_ascii=False)
            )
        assert worker_result.consolidated_analysis_id is not None
        assert detail.status_code == 200
        assert detail.json()["status"] == "SUCCEEDED"

        analyses = ProbeAnalysisRepository(application.state.database.connection)
        consolidated_row = analyses.find(worker_result.consolidated_analysis_id)
        assert consolidated_row is not None
        consolidated = ConsolidatedProbeAnalysis.model_validate(
            consolidated_row.document
        )
        recommendation_row = analyses.find(
            consolidated.sources.recommendation.analysis_id
        )
        assert recommendation_row is not None
        recommendation = RecommendationAnalysis.model_validate(
            recommendation_row.document
        )

    by_entity = {entity.entity_id: entity for entity in recommendation.entities}
    assert by_entity[HUBSPOT_ID].decision is RecommendationDecision.NEUTRAL
    assert by_entity[HUBSPOT_ID].strength is RecommendationStrength.NONE
    assert by_entity[SALESFORCE_ID].decision is RecommendationDecision.RECOMMENDED
    assert by_entity[SALESFORCE_ID].strength is RecommendationStrength.PRIMARY
    for entity in recommendation.entities:
        for evidence in entity.evidence:
            assert RESPONSE_TEXT[evidence.start : evidence.end] == evidence.text

    print(
        json.dumps(
            {
                "batch": detail.json(),
                "worker": worker_result.model_dump(mode="json"),
                "recommendation": recommendation.model_dump(mode="json"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
