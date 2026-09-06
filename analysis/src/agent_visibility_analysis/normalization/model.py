from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class NormalizationStatus(str, Enum):
    NORMALIZED = "NORMALIZED"
    NO_RESPONSE = "NO_RESPONSE"
    PARSE_ERROR = "PARSE_ERROR"
    UNSUPPORTED = "UNSUPPORTED"


class ProbeEvidence(BaseModel):
    run_id: UUID
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None
    response_artifact_id: UUID | None
    response_sha256: str | None
    response_body: bytes | None
    outcome: str


class NormalizedTarget(BaseModel):
    provider: str
    surface: str
    requested_model: str
    reported_model: str | None = None


class NormalizedResponse(BaseModel):
    text: str


class NormalizedCitation(BaseModel):
    source_index: int
    url: str
    title: str | None = None


class NormalizedCitationSupport(BaseModel):
    start_index: int | None = None
    end_index: int | None = None
    text: str | None = None
    source_indices: list[int] = Field(default_factory=list)


class NormalizedSearch(BaseModel):
    observed: bool
    queries: list[str] = Field(default_factory=list)


class ProviderNormalizationResult(BaseModel):
    response: NormalizedResponse | None
    citations: list[NormalizedCitation] = Field(default_factory=list)
    citation_supports: list[NormalizedCitationSupport] = Field(
        default_factory=list
    )
    search: NormalizedSearch
    reported_model: str | None


class NormalizationProvenance(BaseModel):
    response_artifact_id: UUID | None
    response_sha256: str | None
    normalizer: str
    normalizer_version: str


class NormalizedProbe(BaseModel):
    schema_version: str
    run_id: UUID
    status: NormalizationStatus
    target: NormalizedTarget
    response: NormalizedResponse | None
    citations: list[NormalizedCitation]
    citation_supports: list[NormalizedCitationSupport]
    search: NormalizedSearch
    provenance: NormalizationProvenance
