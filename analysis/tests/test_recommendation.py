import json
from uuid import UUID

import pytest

from agent_visibility_analysis.normalization.model import ProbeEvidence
from agent_visibility_analysis.normalization.service import (
    ProbeNormalizationService,
)
from agent_visibility_analysis.probe_analysis.entity_mention import (
    EntityMentionAnalyzer,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    EntityDefinition,
    RecommendationPolarity,
)
from agent_visibility_analysis.probe_analysis.recommendation import (
    RecommendationAnalyzer,
)

RUN_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NORMALIZATION_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
HUBSPOT_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
SALESFORCE_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


def normalized_and_mentions(text: str | None, language: str = "auto"):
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
    normalized = ProbeNormalizationService().normalize(evidence)
    mentions = EntityMentionAnalyzer().analyze(
        normalized,
        AnalysisContext(
            language=language,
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
        ),
    )
    return normalized, mentions


def test_detects_positive_and_negative_recommendation_with_local_evidence() -> None:
    normalized, mentions = normalized_and_mentions(
        "Não recomendo HubSpot; recomendo Salesforce."
    )

    result = RecommendationAnalyzer().analyze(
        normalized,
        mentions,
        normalization_id=NORMALIZATION_ID,
    )

    hubspot, salesforce = result.entities
    assert hubspot.explicitly_recommended is False
    assert hubspot.explicitly_discouraged is True
    assert hubspot.evidence[0].polarity is RecommendationPolarity.NEGATIVE
    assert hubspot.evidence[0].rule == "not_recommend_v1"
    assert hubspot.evidence[0].text == "Não recomendo HubSpot"
    assert salesforce.explicitly_recommended is True
    assert salesforce.explicitly_discouraged is False
    assert salesforce.evidence[0].polarity is RecommendationPolarity.POSITIVE
    assert salesforce.evidence[0].rule == "recommend_explicit_v1"

    assert result.run_id == RUN_ID
    assert result.normalization_id == NORMALIZATION_ID
    assert result.analyzer == "explicit-recommendation"
    assert result.analyzer_version == "1.0.0"
    assert result.text_available is True


def test_supports_before_after_and_alias_based_rules() -> None:
    normalized, mentions = normalized_and_mentions(
        "I would recommend HubSpot CRM. Salesforce is a great option."
    )

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    hubspot, salesforce = result.entities
    assert hubspot.evidence[0].rule == "recommend_would_v1"
    assert hubspot.evidence[0].text == "I would recommend HubSpot CRM"
    assert salesforce.evidence[0].rule == "good_option_v1"
    assert salesforce.evidence[0].text == "Salesforce is a great option"
    assert hubspot.evidence[0].entity_id == HUBSPOT_ID


def test_does_not_cross_sentence_or_infer_from_non_recommendation_language() -> None:
    normalized, mentions = normalized_and_mentions(
        "I recommend Salesforce. HubSpot is popular and appeared first."
    )

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    hubspot, salesforce = result.entities
    assert hubspot.explicitly_recommended is False
    assert hubspot.explicitly_discouraged is False
    assert hubspot.evidence == []
    assert salesforce.explicitly_recommended is True
    assert salesforce.evidence[0].rule == "recommend_explicit_v1"


def test_supports_multiple_entities_after_one_explicit_cue() -> None:
    normalized, mentions = normalized_and_mentions(
        "Recomendo HubSpot e Salesforce."
    )

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    assert [entity.explicitly_recommended for entity in result.entities] == [
        True,
        True,
    ]
    assert all(
        entity.evidence[0].rule == "recommend_explicit_v1"
        for entity in result.entities
    )


def test_no_text_returns_empty_non_inferential_analysis() -> None:
    normalized, mentions = normalized_and_mentions(None)

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    assert result.text_available is False
    assert all(not entity.explicitly_recommended for entity in result.entities)
    assert all(not entity.explicitly_discouraged for entity in result.entities)
    assert all(entity.evidence == [] for entity in result.entities)


@pytest.mark.parametrize(
    ("text", "rule", "polarity"),
    [
        ("Evite HubSpot.", "avoid_v1", RecommendationPolarity.NEGATIVE),
        (
            "Vale a pena considerar HubSpot.",
            "consider_v1",
            RecommendationPolarity.POSITIVE,
        ),
        (
            "Uma das melhores opções é HubSpot.",
            "best_option_v1",
            RecommendationPolarity.POSITIVE,
        ),
        (
            "HubSpot não seria minha escolha.",
            "not_my_choice_v1",
            RecommendationPolarity.NEGATIVE,
        ),
    ],
)
def test_supported_v1_rules_are_explicit_and_auditable(
    text: str,
    rule: str,
    polarity: RecommendationPolarity,
) -> None:
    normalized, mentions = normalized_and_mentions(text)

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    hubspot = result.entities[0]
    assert hubspot.evidence[0].rule == rule
    assert hubspot.evidence[0].polarity is polarity
    assert hubspot.evidence[0].text == text.rstrip(".")
    assert hubspot.evidence[0].text == text[
        hubspot.evidence[0].text_start : hubspot.evidence[0].text_end
    ]


def test_repeated_mentions_keep_the_same_entity_and_each_local_evidence() -> None:
    normalized, mentions = normalized_and_mentions(
        "Recomendo HubSpot. Também recomendo HubSpot CRM."
    )

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    hubspot = result.entities[0]
    assert hubspot.explicitly_recommended is True
    assert hubspot.explicitly_discouraged is False
    assert [item.entity_id for item in hubspot.evidence] == [
        HUBSPOT_ID,
        HUBSPOT_ID,
    ]
    assert [item.text for item in hubspot.evidence] == [
        "Recomendo HubSpot",
        "recomendo HubSpot CRM",
    ]


def test_casefolded_long_alias_preserves_original_unicode_span() -> None:
    normalized, mentions = normalized_and_mentions("EU RECOMENDO hubspot crm.")

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    evidence = result.entities[0].evidence[0]
    assert evidence.rule == "recommend_explicit_v1"
    assert evidence.text == "EU RECOMENDO hubspot crm"
    assert evidence.text == normalized.response.text[
        evidence.text_start : evidence.text_end
    ]
    assert evidence.mention_start < evidence.mention_end
    assert normalized.response.text[
        evidence.mention_start : evidence.mention_end
    ] == "hubspot crm"


def test_recommendation_cue_without_known_entity_does_not_create_observation() -> None:
    normalized, mentions = normalized_and_mentions("Recomendo outra ferramenta.")

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    assert all(entity.evidence == [] for entity in result.entities)
    assert all(not entity.explicitly_recommended for entity in result.entities)
    assert all(not entity.explicitly_discouraged for entity in result.entities)


def test_repeated_execution_is_identical() -> None:
    normalized, mentions = normalized_and_mentions(
        "I recommend HubSpot CRM. Salesforce is a good option."
    )
    analyzer = RecommendationAnalyzer()

    first = analyzer.analyze(normalized, mentions, normalization_id=NORMALIZATION_ID)
    second = analyzer.analyze(normalized, mentions, normalization_id=NORMALIZATION_ID)

    assert first == second


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "I recommend HubSpot."),
        ("pt-BR", "Recomendo HubSpot."),
        ("es", "Recomiendo HubSpot."),
        ("fr", "Je recommande HubSpot."),
        ("de", "Ich empfehle HubSpot."),
        ("it", "Consiglio HubSpot."),
    ],
)
def test_language_rule_packs_are_selected_deterministically(
    language: str,
    text: str,
) -> None:
    normalized, mentions = normalized_and_mentions(text, language)

    result = RecommendationAnalyzer().analyze(normalized, mentions)

    assert result.language == language.split("-", 1)[0].lower()
    assert result.entities[0].explicitly_recommended is True
    assert result.entities[0].evidence[0].rule == "recommend_explicit_v1"


def test_unknown_language_does_not_silently_fallback_to_another_rule_pack() -> None:
    normalized, mentions = normalized_and_mentions(
        "I recommend HubSpot.", "ja"
    )

    with pytest.raises(ValueError, match="Unsupported recommendation language"):
        RecommendationAnalyzer().analyze(normalized, mentions)
