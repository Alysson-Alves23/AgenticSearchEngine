from __future__ import annotations

from enum import Enum


class EvidenceType(str, Enum):
    RECOMMENDATION = "recommendation"
    PERCEPTION = "perception"
    RANKING = "ranking"
    RANKING_RELATION = "ranking_relation"
    CITATION = "citation"


__all__ = ["EvidenceType"]
