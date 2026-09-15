from __future__ import annotations

from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel

from agent_visibility_analysis.api.snapshot_query_service import (
    ReadModelIntegrityError,
    SnapshotQueryService,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)


def normalize_hostname(hostname: str) -> str | None:
    try:
        value = hostname.rstrip(".").lower().encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if not value or len(value) > 253:
        return None
    labels = value.split(".")
    if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
           or any(not (character.isascii() and (character.isalnum() or character == "-")) for character in label)
           for label in labels):
        return None
    return value


def citation_hostname(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http", "https"} or parsed.hostname is None:
            return None
        return normalize_hostname(parsed.hostname)
    except ValueError:
        return None


def owns_hostname(hostname: str, configured_domain: str) -> bool:
    domain = normalize_hostname(configured_domain)
    return domain is not None and (hostname == domain or hostname.endswith("." + domain))


class SourceObservation(BaseModel):
    run_id: UUID
    consolidated_analysis_id: UUID
    source_index: int
    url: str
    owned_entity_ids: list[UUID]
    ownership_available: bool


class DomainObservation(BaseModel):
    hostname: str
    observation_count: int
    run_ids: list[UUID]
    citation_urls: list[str]
    configured_entity_owners: list[UUID]
    owned_domain_observation_count: int
    observations: list[SourceObservation]


class SourcesResponse(BaseModel):
    snapshot_id: UUID
    observation_definition: str = "one consolidated citation source entry"
    domains: list[DomainObservation]
    unparseable_url_count: int


class SourceQueryService:
    def __init__(self, snapshots: SnapshotQueryService, contexts: AnalysisContextRepository) -> None:
        self._snapshots = snapshots
        self._contexts = contexts

    def sources(self, snapshot_id: UUID) -> SourcesResponse:
        scope = self._snapshots.get_scope(snapshot_id)
        contexts = {}
        domains: dict[str, list[SourceObservation]] = {}
        unparseable = 0
        for source in scope.consolidated:
            document = source.document
            context = None
            if document.context_id is not None:
                if document.context_id not in contexts:
                    contexts[document.context_id] = self._contexts.find(document.context_id)
                persisted = contexts[document.context_id]
                if (persisted is None or persisted.document_sha256 != document.context_sha256
                        or AnalysisContextRepository.document_sha256(persisted.document) != persisted.document_sha256):
                    raise ReadModelIntegrityError("Source observation context integrity failure")
                context = persisted.as_analysis_context()
            for citation in document.citations:
                hostname = citation_hostname(citation.url)
                if hostname is None:
                    unparseable += 1
                    continue
                owners = [] if context is None else sorted({entity.entity_id
                    for entity in context.entities
                    if any(owns_hostname(hostname, domain) for domain in entity.domains)}, key=str)
                domains.setdefault(hostname, []).append(SourceObservation(
                    run_id=document.run_id, consolidated_analysis_id=source.persisted.id,
                    source_index=citation.source_index, url=citation.url,
                    owned_entity_ids=owners, ownership_available=context is not None))
        return SourcesResponse(snapshot_id=snapshot_id, unparseable_url_count=unparseable,
            domains=[DomainObservation(hostname=hostname, observation_count=len(observations),
                run_ids=sorted({item.run_id for item in observations}, key=str),
                citation_urls=sorted({item.url for item in observations}),
                configured_entity_owners=sorted({entity for item in observations for entity in item.owned_entity_ids}, key=str),
                owned_domain_observation_count=sum(bool(item.owned_entity_ids) for item in observations),
                observations=observations) for hostname, observations in sorted(domains.items())])
