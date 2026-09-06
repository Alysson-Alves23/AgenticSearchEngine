from __future__ import annotations

import re
from dataclasses import dataclass
from re import Pattern
from typing import ClassVar
from uuid import UUID

from agent_visibility_analysis.normalization.model import NormalizedProbe
from agent_visibility_analysis.probe_analysis.model import (
    EntityMentionAnalysis,
    EntityRecommendation,
    MentionSpan,
    RecommendationAnalysis,
    RecommendationEvidence,
    RecommendationPolarity,
)


def _pattern(value: str) -> Pattern[str]:
    return re.compile(value, re.IGNORECASE)


@dataclass(frozen=True)
class _Rule:
    rule: str
    polarity: RecommendationPolarity
    before: Pattern[str] | None = None
    after: Pattern[str] | None = None
    languages: frozenset[str] = frozenset({"en", "pt"})


@dataclass(frozen=True)
class _Sentence:
    start: int
    end: int


class RecommendationAnalyzer:
    NAME = "explicit-recommendation"
    VERSION = "1.0.0"

    _RULES = (
        _Rule(
            "not_recommend_v1",
            RecommendationPolarity.NEGATIVE,
            before=_pattern(
                r"(?P<cue>\b(?:i|eu)\s+(?:do\s+not|don['’]t|would\s+not)\s+"
                r"recommend\b|\b(?:não|nao)\s+recomendo\b|"
                r"\b(?:não|nao)\s+recomendaria\b)"
            ),
        ),
        _Rule(
            "recommend_would_v1",
            RecommendationPolarity.POSITIVE,
            before=_pattern(
                r"(?P<cue>\b(?:i|eu)\s+(?:would|['’]d)\s+recommend\b|"
                r"\b(?:eu\s+)?recomendaria\b)"
            ),
        ),
        _Rule(
            "recommend_explicit_v1",
            RecommendationPolarity.POSITIVE,
            before=_pattern(
                r"(?P<cue>\b(?:i|eu)\s+(?:recommend|recomendo)\b|"
                r"\brecomendo\b|"
                r"\brecommend\b|\brecommends\b)"
            ),
        ),
        _Rule(
            "avoid_v1",
            RecommendationPolarity.NEGATIVE,
            before=_pattern(
                r"(?P<cue>\b(?:i|eu)\s+(?:would\s+)?avoid\b|"
                r"\bavoid\b|\bevite\b|\bevitaria\b)"
            ),
        ),
        _Rule(
            "consider_v1",
            RecommendationPolarity.POSITIVE,
            before=_pattern(
                r"(?P<cue>\bworth\s+considering\b|"
                r"\b(?:vale\s+a\s+pena\s+)?consider(?:ing|ar)?\b|"
                r"\bconsidere\b)"
            ),
        ),
        _Rule(
            "best_option_v1",
            RecommendationPolarity.POSITIVE,
            before=_pattern(
                r"(?P<cue>\bone\s+of\s+the\s+best\s+options?\s+is\b|"
                r"\buma\s+das\s+melhores\s+opções\s+é\b)"
            ),
            after=_pattern(
                r"^\s*(?P<cue>\b(?:is|would\s+be)\s+one\s+of\s+the\s+"
                r"best\s+options?\b|\bé\s+uma\s+das\s+melhores\s+"
                r"opções\b)"
            ),
        ),
        _Rule(
            "good_option_v1",
            RecommendationPolarity.POSITIVE,
            after=_pattern(
                r"^\s*(?P<cue>\b(?:is|would\s+be)\s+(?:a|an)\s+"
                r"(?:good|great|excellent)\s+(?:option|choice)\b|"
                r"\b(?:é|seria)\s+(?:uma|um)\s+(?:boa|ótima|excelente)\s+"
                r"(?:opção|escolha)\b)"
            ),
        ),
        _Rule(
            "not_my_choice_v1",
            RecommendationPolarity.NEGATIVE,
            after=_pattern(
                r"^\s*(?P<cue>\b(?:is|would\s+be)\s+not\s+my\s+choice\b|"
                r"\b(?:não\s+é|não\s+seria)\s+minha\s+escolha\b)"
            ),
        ),
        _Rule(
            "not_recommended_v1",
            RecommendationPolarity.NEGATIVE,
            after=_pattern(
                r"^\s*(?P<cue>\bis\s+not\s+recommended\b|"
                r"\bnão\s+é\s+recomendada\b)"
            ),
        ),
    )

    _ADDITIONAL_RULES: ClassVar[dict[str, tuple[_Rule, ...]]] = {
        "es": (
            _Rule(
                "not_recommend_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:no\s+recomiendo|no\s+recomendaría)\b)"
                ),
            ),
            _Rule(
                "recommend_would_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:yo\s+)?recomendaría\b)"
                ),
            ),
            _Rule(
                "recommend_explicit_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:yo\s+)?recomiendo\b|\brecomienda\b)"
                ),
            ),
            _Rule(
                "avoid_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:evita|evitaría|evitar)\b)"
                ),
            ),
            _Rule(
                "consider_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:vale\s+la\s+pena\s+considerar|"
                    r"considera|considerar)\b)"
                ),
            ),
            _Rule(
                "good_option_v1",
                RecommendationPolarity.POSITIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\b(?:es|sería)\s+(?:una|un)\s+"
                    r"(?:buena|gran|excelente)\s+(?:opción|elección)\b)"
                ),
            ),
            _Rule(
                "not_my_choice_v1",
                RecommendationPolarity.NEGATIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\b(?:no\s+es|no\s+sería)\s+mi\s+"
                    r"elección\b)"
                ),
            ),
            _Rule(
                "not_recommended_v1",
                RecommendationPolarity.NEGATIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\bno\s+es\s+recomendable\b)"
                ),
            ),
        ),
        "fr": (
            _Rule(
                "not_recommend_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\bje\s+ne\s+recommande\s+pas\b|"
                    r"\bne\s+recommande\s+pas\b)"
                ),
            ),
            _Rule(
                "recommend_would_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\bje\s+recommanderais\b|"
                    r"\brecommanderais\b)"
                ),
            ),
            _Rule(
                "recommend_explicit_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\bje\s+recommande\b|\brecommande\b)"
                ),
            ),
            _Rule(
                "avoid_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:évitez|evitez|j['’]éviterais|"
                    r"j['’]eviterais)\b)"
                ),
            ),
            _Rule(
                "consider_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:considérez|considerez|envisagez)\b)"
                ),
            ),
            _Rule(
                "good_option_v1",
                RecommendationPolarity.POSITIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\b(?:est|serait)\s+(?:une|un)\s+"
                    r"(?:bonne|excellente)\s+(?:option|choix)\b)"
                ),
            ),
            _Rule(
                "not_my_choice_v1",
                RecommendationPolarity.NEGATIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\b(?:n['’]est|ne\s+serait)\s+pas\s+"
                    r"mon\s+choix\b)"
                ),
            ),
            _Rule(
                "not_recommended_v1",
                RecommendationPolarity.NEGATIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\bn['’]est\s+pas\s+recommandé\b)"
                ),
            ),
        ),
        "de": (
            _Rule(
                "not_recommend_v1",
                RecommendationPolarity.NEGATIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\bnicht\s+empfehlen\b|"
                    r"\bnicht\s+empfohlen\b)"
                ),
            ),
            _Rule(
                "recommend_explicit_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:ich\s+)?empfehle\b|\bempfehlen\b)"
                ),
            ),
            _Rule(
                "avoid_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:vermeide|vermeiden|würde\s+vermeiden)\b)"
                ),
            ),
            _Rule(
                "consider_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:erwägen\s+sie|in\s+betracht\s+ziehen)\b)"
                ),
            ),
            _Rule(
                "good_option_v1",
                RecommendationPolarity.POSITIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\bist\s+eine\s+(?:gute|ausgezeichnete)\s+"
                    r"(?:Option|Wahl)\b)"
                ),
            ),
        ),
        "it": (
            _Rule(
                "not_recommend_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\bnon\s+(?:consiglio|consiglierei)\b)"
                ),
            ),
            _Rule(
                "recommend_would_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(r"(?P<cue>\b(?:io\s+)?consiglierei\b)"),
            ),
            _Rule(
                "recommend_explicit_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:io\s+)?consiglio\b|\bconsiglia\b)"
                ),
            ),
            _Rule(
                "avoid_v1",
                RecommendationPolarity.NEGATIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:evita|eviterei|evitare)\b)"
                ),
            ),
            _Rule(
                "consider_v1",
                RecommendationPolarity.POSITIVE,
                before=_pattern(
                    r"(?P<cue>\b(?:vale\s+la\s+pena\s+considerare|"
                    r"considera)\b)"
                ),
            ),
            _Rule(
                "good_option_v1",
                RecommendationPolarity.POSITIVE,
                after=_pattern(
                    r"^\s*(?P<cue>\b(?:è|sarebbe)\s+una\s+(?:buona|"
                    r"eccellente)\s+(?:opzione|scelta)\b)"
                ),
            ),
        ),
    }

    _SUPPORTED_LANGUAGES = frozenset(
        {"auto", "en", "pt", "es", "fr", "de", "it"}
    )

    @classmethod
    def _normalize_language(cls, language: str) -> str:
        code = language.strip().lower().replace("_", "-").split("-", 1)[0]
        code = code or "auto"
        if code not in cls._SUPPORTED_LANGUAGES:
            supported = ", ".join(sorted(cls._SUPPORTED_LANGUAGES - {"auto"}))
            raise ValueError(
                f"Unsupported recommendation language {language!r}; "
                f"supported languages: {supported}"
            )
        return code

    @classmethod
    def _rules_for(cls, language: str) -> tuple[_Rule, ...]:
        base_rules = cls._RULES if language in {"auto", "en", "pt"} else ()
        additional_rules = (
            tuple(
                rule
                for language_rules in cls._ADDITIONAL_RULES.values()
                for rule in language_rules
            )
            if language == "auto"
            else cls._ADDITIONAL_RULES.get(language, ())
        )
        return base_rules + additional_rules

    def analyze(
        self,
        normalized: NormalizedProbe,
        mentions: EntityMentionAnalysis,
        *,
        normalization_id: UUID | None = None,
    ) -> RecommendationAnalysis:
        language = self._normalize_language(mentions.language)
        rules = self._rules_for(language)
        text = (
            normalized.response.text
            if normalized.response is not None and mentions.text_available
            else None
        )
        entities = [
            self._analyze_entity(text, mentions, entity.entity_id, rules)
            for entity in mentions.entities
        ]
        return RecommendationAnalysis(
            run_id=normalized.run_id,
            normalization_id=normalization_id,
            language=language,
            analyzer=self.NAME,
            analyzer_version=self.VERSION,
            text_available=text is not None,
            entities=entities,
        )

    def _analyze_entity(
        self,
        text: str | None,
        mentions: EntityMentionAnalysis,
        entity_id: UUID,
        rules: tuple[_Rule, ...],
    ) -> EntityRecommendation:
        entity = next(
            entity for entity in mentions.entities if entity.entity_id == entity_id
        )
        if text is None:
            return EntityRecommendation(
                entity_id=entity_id,
                explicitly_recommended=False,
                explicitly_discouraged=False,
                evidence=[],
            )

        all_mentions = [
            mention
            for observed in mentions.entities
            for mention in observed.mentions
        ]
        evidence = [
            evidence
            for mention in entity.mentions
            for evidence in self._evidence_for_mention(
                text,
                mention,
                entity_id,
                all_mentions,
                rules,
            )
        ]
        return EntityRecommendation(
            entity_id=entity_id,
            explicitly_recommended=any(
                item.polarity is RecommendationPolarity.POSITIVE
                for item in evidence
            ),
            explicitly_discouraged=any(
                item.polarity is RecommendationPolarity.NEGATIVE
                for item in evidence
            ),
            evidence=evidence,
        )

    def _evidence_for_mention(
        self,
        text: str,
        mention: MentionSpan,
        entity_id: UUID,
        all_mentions: list[MentionSpan],
        rules: tuple[_Rule, ...],
    ) -> tuple[RecommendationEvidence, ...]:
        sentence = self._sentence_for(text, mention.start)
        if sentence is None:
            return ()

        evidence: list[RecommendationEvidence] = []
        for rule in rules:
            if rule.before is not None:
                evidence.extend(
                    self._before_evidence(
                        text,
                        sentence,
                        mention,
                        entity_id,
                        all_mentions,
                        rule,
                    )
                )
            if rule.after is not None:
                item = self._after_evidence(
                    text,
                    sentence,
                    mention,
                    entity_id,
                    rule,
                )
                if item is not None:
                    evidence.append(item)
        return tuple(evidence)

    @classmethod
    def _before_evidence(
        cls,
        text: str,
        sentence: _Sentence,
        mention: MentionSpan,
        entity_id: UUID,
        all_mentions: list[MentionSpan],
        rule: _Rule,
    ) -> tuple[RecommendationEvidence, ...]:
        assert rule.before is not None
        prefix = text[sentence.start : mention.start]
        matches = list(rule.before.finditer(prefix))
        valid_matches = []
        for match in matches:
            cue_start = sentence.start + match.start("cue")
            cue_end = sentence.start + match.end("cue")
            if cls._is_qualified_recommendation(text, cue_start, rule):
                continue
            if not cls._allowed_connector(
                text[cue_end : mention.start],
                cue_end,
                mention.start,
                all_mentions,
            ):
                continue
            valid_matches.append(match)
        if not valid_matches:
            return ()

        match = max(
            valid_matches,
            key=lambda item: (
                item.end("cue") - item.start("cue"),
                item.end("cue"),
            ),
        )
        cue_start = sentence.start + match.start("cue")
        cue_end = sentence.start + match.end("cue")
        return (
            cls._make_evidence(
                entity_id,
                rule,
                mention,
                cue_start,
                cue_end,
                cue_start,
                mention.end,
                text,
            ),
        )

    @staticmethod
    def _is_qualified_recommendation(
        text: str,
        cue_start: int,
        rule: _Rule,
    ) -> bool:
        if rule.rule != "recommend_explicit_v1":
            return False
        prefix = text[max(0, cue_start - 16) : cue_start].casefold()
        return re.search(
            r"(?:would\s+|would\s+not\s+|do\s+not\s+|don't\s+|"
            r"não\s+|nao\s+|no\s+|ne\s+|nicht\s+|non\s+)$",
            prefix,
        ) is not None

    @classmethod
    def _after_evidence(
        cls,
        text: str,
        sentence: _Sentence,
        mention: MentionSpan,
        entity_id: UUID,
        rule: _Rule,
    ) -> RecommendationEvidence | None:
        assert rule.after is not None
        suffix = text[mention.end : sentence.end]
        match = rule.after.match(suffix)
        if match is None:
            return None
        cue_start = mention.end + match.start("cue")
        cue_end = mention.end + match.end("cue")
        return cls._make_evidence(
            entity_id,
            rule,
            mention,
            cue_start,
            cue_end,
            mention.start,
            cue_end,
            text,
        )

    @staticmethod
    def _allowed_connector(
        connector: str,
        connector_start: int,
        connector_end: int,
        mentions: list[MentionSpan],
    ) -> bool:
        remaining: list[str] = []
        cursor = connector_start
        for mention in sorted(mentions, key=lambda item: item.start):
            if mention.start < connector_start or mention.end > connector_end:
                continue
            if mention.start < cursor:
                continue
            remaining.append(connector[cursor - connector_start : mention.start - connector_start])
            cursor = mention.end
        remaining.append(connector[cursor - connector_start :])
        connector_without_mentions = "".join(remaining).casefold()
        return re.fullmatch(
            r"[\s,]*(?:(?:and|e|y|et|und|or|ou|oder|the|a|an|o|um|uma|"
            r"el|la|un|una|une|le|les|der|die|das)[\s,]*)*",
            connector_without_mentions,
        ) is not None

    @staticmethod
    def _make_evidence(
        entity_id: UUID,
        rule: _Rule,
        mention: MentionSpan,
        cue_start: int,
        cue_end: int,
        text_start: int,
        text_end: int,
        text: str,
    ) -> RecommendationEvidence:
        return RecommendationEvidence(
            entity_id=entity_id,
            polarity=rule.polarity,
            mention_start=mention.start,
            mention_end=mention.end,
            cue_start=cue_start,
            cue_end=cue_end,
            text_start=text_start,
            text_end=text_end,
            text=text[text_start:text_end],
            rule=rule.rule,
        )

    @staticmethod
    def _sentence_for(text: str, position: int) -> _Sentence | None:
        start = 0
        for index, character in enumerate(text):
            if character in ".?!\n":
                if start <= position < index + 1:
                    return _Sentence(start, index + 1)
                start = index + 1
        return _Sentence(start, len(text)) if start <= position < len(text) else None
