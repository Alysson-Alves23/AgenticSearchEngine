from __future__ import annotations

import json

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

    def registrations(self) -> tuple[tuple[str, str, str, str], ...]:
        """Return the provider/version registrations used by this service."""
        return self._registry.registrations()

    def normalizer_identity(self, evidence: ProbeEvidence) -> tuple[str, str]:
        """Resolve the persistence identity without parsing the response body."""
        try:
            normalizer = self._registry.resolve(
                evidence.provider,
                evidence.surface,
            )
        except NormalizerNotFoundError:
            return self.UNSUPPORTED_NORMALIZER, self.UNSUPPORTED_VERSION
        return normalizer.NAME, normalizer.VERSION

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
        # payload. In particular, an HTTP error body is not a model answer.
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
                raise TypeError("Provider response payload is not an object")

            result = normalizer.normalize_response(payload)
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
                self._reported_model_value(result.reported_model, evidence),
            ),
            response=result.response,
            citations=result.citations,
            citation_supports=result.citation_supports,
            search=result.search,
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
    ) -> NormalizedProbe:
        return NormalizedProbe(
            schema_version=self.SCHEMA_VERSION,
            run_id=evidence.run_id,
            status=status,
            target=self._target(
                evidence,
                evidence.reported_model,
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
