from __future__ import annotations

import os
from uuid import UUID

import psycopg
import pytest

from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizationStatus,
    NormalizedProbe,
    NormalizedResponse,
    NormalizedSearch,
    NormalizedTarget,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
)
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
ENTITY_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")


def context(alias: str = "Allead Engine") -> AnalysisContext:
    return AnalysisContext(
        language="pt-BR",
        entities=[
            EntityDefinition(
                entity_id=ENTITY_ID,
                canonical_name="ALLEAD",
                aliases=[alias],
                domains=["allead.com.br"],
            )
        ],
    )


def normalized() -> NormalizedProbe:
    return NormalizedProbe(
        schema_version="1.0",
        run_id=RUN_ID,
        status=NormalizationStatus.NORMALIZED,
        target=NormalizedTarget(
            provider="gemini",
            surface="generate-content",
            requested_model="test-model",
        ),
        response=NormalizedResponse(text="Eu escolheria Allead Engine."),
        citations=[],
        citation_supports=[],
        search=NormalizedSearch(observed=False),
        provenance=NormalizationProvenance(
            response_artifact_id=None,
            response_sha256=None,
            normalizer="test-normalizer",
            normalizer_version="1.0.0",
        ),
    )


def test_context_hash_is_deterministic_and_excludes_storage_identity() -> None:
    value = context()
    document = AnalysisContextRepository.document(value)
    first_hash = AnalysisContextRepository.document_sha256(document)
    hydrated = value.model_copy(
        update={"context_id": ENTITY_ID, "context_sha256": first_hash}
    )

    assert document == {
        "schema_version": "analysis-context/1.0",
        "language": "pt-BR",
        "entities": [
            {
                "entity_id": str(ENTITY_ID),
                "canonical_name": "ALLEAD",
                "aliases": ["Allead Engine"],
                "domains": ["allead.com.br"],
            }
        ],
    }
    assert (
        AnalysisContextRepository.document_sha256(
            AnalysisContextRepository.document(hydrated)
        )
        == first_hash
    )


def test_persisted_context_is_idempotent_and_propagates_to_analysis() -> None:
    database_url = os.environ.get("ANALYSIS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("ANALYSIS_TEST_DATABASE_URL is not configured")

    def connect() -> psycopg.Connection:
        return psycopg.connect(database_url)

    contexts = AnalysisContextRepository(connect)
    analyses = ProbeAnalysisRepository(connect)
    first = contexts.save(context())
    replay = contexts.save(context())
    changed = contexts.save(context("ALLEAD Platform"))

    assert replay.id == first.id
    assert changed.id != first.id
    persisted_context = first.as_analysis_context()
    mention = EntityMentionAnalyzer().analyze(
        normalized(),
        persisted_context,
        normalization_id=NORMALIZATION_ID,
    )
    analysis_id = analyses.save("entity_mention", mention)
    persisted_analysis = analyses.find(analysis_id)

    assert mention.context_id == first.id
    assert mention.context_sha256 == first.document_sha256
    assert persisted_analysis is not None
    assert persisted_analysis.context_id == first.id
    assert persisted_analysis.context_sha256 == first.document_sha256
    assert persisted_analysis.document["context_id"] == str(first.id)


def test_context_sha_changes_analysis_execution_identity() -> None:
    first = EntityMentionAnalyzer().analyze(normalized(), context())
    second = first.model_copy(update={"context_sha256": "a" * 64})
    third = first.model_copy(update={"context_sha256": "b" * 64})

    first_key = ProbeAnalysisRepository._execution_key(
        analysis_type="entity_mention",
        analysis=second,
    )
    second_key = ProbeAnalysisRepository._execution_key(
        analysis_type="entity_mention",
        analysis=third,
    )

    assert first_key != second_key
