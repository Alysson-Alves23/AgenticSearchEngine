import json
from uuid import UUID

from agent_visibility_analysis.normalization.model import (
    NormalizationStatus,
    ProbeEvidence,
)
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


def normalized_probe(text: str | None):
    body = (
        json.dumps(
            {
                "modelVersion": "gemini-reported-model",
                "candidates": [
                    {"content": {"parts": [{"text": text or ""}]}}
                ],
            }
        ).encode()
        if text is not None
        else None
    )
    evidence = ProbeEvidence(
        run_id=RUN_ID,
        provider="gemini",
        surface="generate-content",
        requested_model="gemini-3-flash-preview",
        reported_model=None,
        response_artifact_id=None,
        response_sha256=None,
        response_body=body,
        outcome="RESPONSE" if body is not None else "TIMEOUT",
    )
    return ProbeNormalizationService().normalize(evidence)


def context() -> AnalysisContext:
    return AnalysisContext(
        entities=[
            EntityDefinition(
                entity_id=HUBSPOT_ID,
                canonical_name="HubSpot",
                aliases=["HubSpot CRM"],
            ),
            EntityDefinition(
                entity_id=SALESFORCE_ID,
                canonical_name="Salesforce",
                aliases=["SFDC"],
            ),
        ]
    )


def test_entity_mention_is_deterministic_and_preserves_auditable_spans() -> None:
    normalized = normalized_probe(
        "Compare hubspot CRM with SFDC. HubSpotter is not HubSpot."
    )

    result = EntityMentionAnalyzer().analyze(
        normalized,
        context(),
        normalization_id=NORMALIZATION_ID,
    )

    hubspot = result.entities[0]
    salesforce = result.entities[1]
    assert result.schema_version == "1.0"
    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert result.normalization_status is NormalizationStatus.NORMALIZED
    assert result.text_available is True
    assert result.analyzer == "entity-mention"
    assert result.analyzer_version == "1.0.0"
    assert hubspot.mentioned is True
    assert [mention.text for mention in hubspot.mentions] == [
        "hubspot CRM",
        "HubSpot",
    ]
    assert [mention.text for mention in salesforce.mentions] == ["SFDC"]
    assert normalized.response is not None
    assert [
        normalized.response.text[mention.start : mention.end]
        for mention in hubspot.mentions
    ] == [mention.text for mention in hubspot.mentions]


def test_longest_alias_wins_when_canonical_name_is_nested() -> None:
    normalized = normalized_probe("HubSpot CRM helps teams.")
    result = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(
            entities=[
                EntityDefinition(
                    entity_id=HUBSPOT_ID,
                    canonical_name="HubSpot",
                    aliases=["HubSpot CRM"],
                )
            ]
        ),
    )

    assert [mention.text for mention in result.entities[0].mentions] == [
        "HubSpot CRM"
    ]


def test_no_text_produces_non_inferential_empty_observations() -> None:
    result = EntityMentionAnalyzer().analyze(normalized_probe(None), context())

    assert result.normalization_status is NormalizationStatus.NO_RESPONSE
    assert result.text_available is False
    assert all(not entity.mentioned for entity in result.entities)
    assert all(entity.mentions == [] for entity in result.entities)

