from __future__ import annotations

import os
import socket
from dataclasses import dataclass

from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.database import Database
from agent_visibility_analysis.jobs.repository import AnalysisBatchRepository
from agent_visibility_analysis.jobs.worker import (
    AnalysisBatchService,
    AnalysisBatchWorker,
)
from agent_visibility_analysis.normalization.capture_repository import (
    CaptureEvidenceRepository,
)
from agent_visibility_analysis.normalization.repository import (
    NormalizationRepository,
)
from agent_visibility_analysis.probe_analysis.base import (
    PerceptionJudge,
    RankingJudge,
    RecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.context_repository import (
    AnalysisContextRepository,
)
from agent_visibility_analysis.probe_analysis.gemini_perception import (
    GeminiPerceptionJudge,
)
from agent_visibility_analysis.probe_analysis.gemini_ranking import (
    GeminiRankingJudge,
)
from agent_visibility_analysis.probe_analysis.gemini_recommendation import (
    GeminiRecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.ollama_perception import (
    OllamaPerceptionJudge,
)
from agent_visibility_analysis.probe_analysis.ollama_ranking import (
    OllamaRankingJudge,
)
from agent_visibility_analysis.probe_analysis.ollama_recommendation import (
    OllamaRecommendationJudge,
)
from agent_visibility_analysis.probe_analysis.pipeline import AnalysisPipeline
from agent_visibility_analysis.probe_analysis.repository import (
    ProbeAnalysisRepository,
)


class AnalysisRuntimeConfigurationError(RuntimeError):
    """The worker/command runtime is missing required process configuration."""


@dataclass(frozen=True)
class AnalysisRuntime:
    pipeline: AnalysisPipeline
    batches: AnalysisBatchRepository
    batch_service: AnalysisBatchService
    worker: AnalysisBatchWorker


def build_analysis_runtime(
    settings: ApiSettings,
    database: Database,
) -> AnalysisRuntime:
    if settings.database_url_value() is None:
        raise AnalysisRuntimeConfigurationError(
            "ANALYSIS_DATABASE_URL is not configured"
        )

    model = (settings.analysis_judge_model or "").strip()
    if not model:
        raise AnalysisRuntimeConfigurationError(
            "ANALYSIS_JUDGE_MODEL is not configured"
        )
    try:
        recommendation, perception, ranking = _judges(settings, model)
    except ValueError as error:
        raise AnalysisRuntimeConfigurationError(
            f"Judge configuration is invalid: {error}"
        ) from error

    capture = CaptureEvidenceRepository(database.connection)
    normalizations = NormalizationRepository(database.connection)
    contexts = AnalysisContextRepository(database.connection)
    analyses = ProbeAnalysisRepository(database.connection)
    batches = AnalysisBatchRepository(database.connection)
    pipeline = AnalysisPipeline(
        capture=capture,
        normalizations=normalizations,
        contexts=contexts,
        analyses=analyses,
        recommendation_judge=recommendation,
        perception_judge=perception,
        ranking_judge=ranking,
    )
    worker_id = (settings.analysis_worker_id or "").strip() or (
        f"{socket.gethostname()}:{os.getpid()}"
    )
    if settings.analysis_worker_heartbeat_seconds >= (
        settings.analysis_worker_lease_seconds
    ):
        raise AnalysisRuntimeConfigurationError(
            "ANALYSIS_WORKER_HEARTBEAT_SECONDS must be below the lease"
        )
    worker = AnalysisBatchWorker(
        batches,
        pipeline,
        worker_id=worker_id,
        lease_seconds=settings.analysis_worker_lease_seconds,
        heartbeat_seconds=settings.analysis_worker_heartbeat_seconds,
    )
    return AnalysisRuntime(
        pipeline=pipeline,
        batches=batches,
        batch_service=AnalysisBatchService(batches, pipeline),
        worker=worker,
    )


def _judges(
    settings: ApiSettings,
    model: str,
) -> tuple[RecommendationJudge, PerceptionJudge, RankingJudge]:
    timeout = settings.analysis_judge_timeout_seconds
    if settings.analysis_judge_provider == "gemini":
        api_key = settings.gemini_api_key_value()
        if api_key is None:
            raise AnalysisRuntimeConfigurationError("GEMINI_API_KEY is not configured")
        return (
            GeminiRecommendationJudge(
                api_key=api_key,
                model=model,
                endpoint=settings.analysis_gemini_endpoint,
                timeout_seconds=timeout,
            ),
            GeminiPerceptionJudge(
                api_key=api_key,
                model=model,
                endpoint=settings.analysis_gemini_endpoint,
                timeout_seconds=timeout,
            ),
            GeminiRankingJudge(
                api_key=api_key,
                model=model,
                endpoint=settings.analysis_gemini_endpoint,
                timeout_seconds=timeout,
            ),
        )

    return (
        OllamaRecommendationJudge(
            model=model,
            endpoint=settings.analysis_ollama_endpoint,
            timeout_seconds=timeout,
        ),
        OllamaPerceptionJudge(
            model=model,
            endpoint=settings.analysis_ollama_endpoint,
            timeout_seconds=timeout,
        ),
        OllamaRankingJudge(
            model=model,
            endpoint=settings.analysis_ollama_endpoint,
            timeout_seconds=timeout,
        ),
    )


__all__ = [
    "AnalysisRuntime",
    "AnalysisRuntimeConfigurationError",
    "build_analysis_runtime",
]
