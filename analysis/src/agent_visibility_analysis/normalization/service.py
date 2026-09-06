from __future__ import annotations

import json
from typing import Any

from agent_visibility_analysis.normalization.model import (
    NormalizationProvenance,
    NormalizationStatus,
    NormalizedProbe,
    NormalizedSearch,
    NormalizedTarget,
    ProbeEvidence,
)
from agent_visibility_analysis.normalization.registry import (
    NormalizerNotFoundError,
    NormalizerRegistry,
)


class ProbeNormalizationService:
    SCHEMA_VERSION = "1.0"
    UNSUPPORTED_NORMALIZER = "unsupported"
    UNSUPPORTED_VERSION = "0"

    def __init__(self, registry: NormalizerRegistry | None = None) -> None:
        self._registry = registry or NormalizerRegistry()

    def normalize(self, evidence: ProbeEvidence) -> NormalizedProbe:
        try:
            normalizer = self._registry.resolve(
                evidence.provider,
                evidence.surface,
            )
        except NormalizerNotFoundError:
            return self._empty_probe(
                evidence,
                NormalizationStatus.UNSUPPORTED,
                self.UNSUPPORTED_NORMALIZER,
                self.UNSUPPORTED_VERSION,
            )

        if evidence.response_body is None:
            return self._empty_probe(
                evidence,
                NormalizationStatus.NO_RESPONSE,
                normalizer.NAME,
                normalizer.VERSION,
            )

        # Only a completed HTTP response can be interpreted as a provider
        # payload. In particular, an HTTP error body is not a Gemini answer.
        if evidence.outcome != "RESPONSE":
            return self._empty_probe(
                evidence,
                NormalizationStatus.PARSE_ERROR,
                normalizer.NAME,
                normalizer.VERSION,
            )

        try:
            payload = json.loads(evidence.response_body)
            if not isinstance(payload, dict):
                raise TypeError("Gemini response payload is not an object")

            if self._is_blocked_prompt(payload):
                return self._empty_probe(
                    evidence,
                    NormalizationStatus.NORMALIZED,
                    normalizer.NAME,
                    normalizer.VERSION,
                    reported_model=self._reported_model(
                        payload,
                        evidence,
                    ),
                )

            (
                response,
                citations,
                citation_supports,
                search,
                reported_model,
            ) = normalizer.normalize_response(payload)
        except (TypeError, ValueError):
            return self._empty_probe(
                evidence,
                NormalizationStatus.PARSE_ERROR,
                normalizer.NAME,
                normalizer.VERSION,
            )

        return NormalizedProbe(
            schema_version=self.SCHEMA_VERSION,
            run_id=evidence.run_id,
            status=NormalizationStatus.NORMALIZED,
            target=self._target(
                evidence,
                self._reported_model_value(reported_model, evidence),
            ),
            response=response,
            citations=citations,
            citation_supports=citation_supports,
            search=search,
            provenance=self._provenance(
                evidence,
                normalizer.NAME,
                normalizer.VERSION,
            ),
        )

    def _empty_probe(
        self,
        evidence: ProbeEvidence,
        status: NormalizationStatus,
        normalizer: str,
        normalizer_version: str,
        reported_model: str | None = None,
    ) -> NormalizedProbe:
        return NormalizedProbe(
            schema_version=self.SCHEMA_VERSION,
            run_id=evidence.run_id,
            status=status,
            target=self._target(
                evidence,
                self._reported_model_value(reported_model, evidence),
            ),
            response=None,
            citations=[],
            citation_supports=[],
            search=NormalizedSearch(observed=False),
            provenance=self._provenance(
                evidence,
                normalizer,
                normalizer_version,
            ),
        )

    @staticmethod
    def _is_blocked_prompt(payload: dict[str, Any]) -> bool:
        candidates = payload.get("candidates")
        feedback = payload.get("promptFeedback")
        return (
            isinstance(candidates, list)
            and not candidates
            and isinstance(feedback, dict)
            and isinstance(feedback.get("blockReason"), str)
            and bool(feedback["blockReason"].strip())
        )

    @staticmethod
    def _reported_model(
        payload: dict[str, Any],
        evidence: ProbeEvidence,
    ) -> str | None:
        value = payload.get("modelVersion")
        return value if isinstance(value, str) and value.strip() else evidence.reported_model

    @staticmethod
    def _reported_model_value(
        reported_model: str | None,
        evidence: ProbeEvidence,
    ) -> str | None:
        return reported_model if reported_model is not None else evidence.reported_model

    @staticmethod
    def _target(
        evidence: ProbeEvidence,
        reported_model: str | None,
    ) -> NormalizedTarget:
        return NormalizedTarget(
            provider=evidence.provider,
            surface=evidence.surface,
            requested_model=evidence.requested_model,
            reported_model=reported_model,
        )

    @staticmethod
    def _provenance(
        evidence: ProbeEvidence,
        normalizer: str,
        normalizer_version: str,
    ) -> NormalizationProvenance:
        return NormalizationProvenance(
            response_artifact_id=evidence.response_artifact_id,
            response_sha256=evidence.response_sha256,
            normalizer=normalizer,
            normalizer_version=normalizer_version,
        )
