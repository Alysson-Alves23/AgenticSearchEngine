from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from agent_visibility_analysis.metrics.model import (
    EntityVisibilityMetrics,
    MetricCoverage,
)
from agent_visibility_analysis.probe_analysis.model import (
    AnalysisComponentReference,
)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class MetricSnapshotListItem(BaseModel):
    id: UUID
    created_at: datetime
    metric_set: str
    schema_version: str
    calculator: str
    calculator_version: str
    scope_sha256: str
    document_sha256: str
    coverage: MetricCoverage


class MetricSnapshotHistoryResponse(BaseModel):
    items: list[MetricSnapshotListItem]
    next_cursor: str | None = None


class MetricSnapshotDetailResponse(MetricSnapshotListItem):
    consolidated_analyses: list[AnalysisComponentReference]
    entities: list[EntityVisibilityMetrics]
