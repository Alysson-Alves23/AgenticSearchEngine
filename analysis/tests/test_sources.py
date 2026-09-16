from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from test_metrics import HUBSPOT_ID, _document

from agent_visibility_analysis.api.source_service import (
    SourceQueryService,
    citation_hostname,
    owns_hostname,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
    PersistedAnalysisContext,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisContext,
    CitationSourceObservation,
    EntityDefinition,
)


@pytest.mark.parametrize("url,hostname", [
    ("https://WWW.HubSpot.Com./a?q=1", "www.hubspot.com"),
    ("https://bücher.de/a", "xn--bcher-kva.de"),
    ("javascript:alert(1)", None), ("not a url", None),
    ("https://[invalid", None), ("https://bad host.test", None),
])
def test_deterministic_hostname(url, hostname):
    assert citation_hostname(url) == hostname


def test_ownership_matches_only_label_boundary():
    assert owns_hostname("hubspot.com", "hubspot.com")
    assert owns_hostname("www.hubspot.com", "HUBSPOT.COM.")
    assert not owns_hostname("evilhubspot.com", "hubspot.com")
    assert not owns_hostname("hubspot.com.evil.test", "hubspot.com")


def test_observations_keep_urls_and_exact_frozen_owners():
    context_id, snapshot_id, consolidated_id = uuid4(), uuid4(), uuid4()
    context = AnalysisContext(entities=[EntityDefinition(entity_id=HUBSPOT_ID,
        canonical_name="HubSpot", domains=["hubspot.com"])])
    context_document = AnalysisContextRepository.document(context)
    context_hash = AnalysisContextRepository.document_sha256(context_document)
    persisted = PersistedAnalysisContext(context_id, context.schema_version, context_document, context_hash, datetime.now(UTC))
    document = _document(1, [HUBSPOT_ID]).model_copy(update={
        "context_id": context_id, "context_sha256": context_hash,
        "citations": [CitationSourceObservation(source_index=0, url="https://www.hubspot.com/path?q=1", title="Owned"),
                      CitationSourceObservation(source_index=1, url="https://evilhubspot.com/", title="Other")]})
    snapshots = Mock()
    snapshots.get_scope.return_value = SimpleNamespace(consolidated=[SimpleNamespace(document=document, persisted=SimpleNamespace(id=consolidated_id))])
    contexts = Mock()
    contexts.find.return_value = persisted
    result = SourceQueryService(snapshots, contexts).sources(snapshot_id)
    owned = next(domain for domain in result.domains if domain.hostname == "www.hubspot.com")
    other = next(domain for domain in result.domains if domain.hostname == "evilhubspot.com")
    assert owned.observation_count == 1
    assert owned.citation_urls == ["https://www.hubspot.com/path?q=1"]
    assert owned.configured_entity_owners == [HUBSPOT_ID]
    assert owned.observations[0].consolidated_analysis_id == consolidated_id
    assert other.configured_entity_owners == []
    assert other.owned_domain_observation_count == 0
    contexts.find.assert_called_once_with(context_id)
