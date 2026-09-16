from __future__ import annotations

import logging
import threading
from contextlib import nullcontext

import pytest

from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.jobs.runner import run_worker
from agent_visibility_analysis.jobs.runtime import (
    AnalysisRuntimeConfigurationError,
    build_analysis_runtime,
)
from agent_visibility_analysis.jobs.worker import (
    AnalysisWorkerResult,
    AnalysisWorkerStatus,
)
from agent_visibility_analysis.probe_analysis.pipeline import AnalysisPipelineProfile


class _Database:
    def connection(self):
        return nullcontext(None)

    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def check(self) -> None:
        return None


def test_runtime_requires_explicit_model_and_gemini_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANALYSIS_JUDGE_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    database = _Database()
    with pytest.raises(
        AnalysisRuntimeConfigurationError,
        match="ANALYSIS_JUDGE_MODEL",
    ):
        build_analysis_runtime(
            ApiSettings(ANALYSIS_DATABASE_URL="postgresql://configured"),
            database,  # type: ignore[arg-type]
        )

    with pytest.raises(
        AnalysisRuntimeConfigurationError,
        match="GEMINI_API_KEY",
    ):
        build_analysis_runtime(
            ApiSettings(
                ANALYSIS_DATABASE_URL="postgresql://configured",
                ANALYSIS_JUDGE_MODEL="gemini-model",
            ),
            database,  # type: ignore[arg-type]
        )


def test_ollama_runtime_resolves_one_shared_model_profile_without_credentials() -> None:
    runtime = build_analysis_runtime(
        ApiSettings(
            ANALYSIS_DATABASE_URL="postgresql://configured",
            ANALYSIS_JUDGE_PROVIDER="ollama",
            ANALYSIS_JUDGE_MODEL="qwen2.5:1.5b",
            ANALYSIS_WORKER_LEASE_SECONDS=10,
            ANALYSIS_WORKER_HEARTBEAT_SECONDS=2,
        ),
        _Database(),  # type: ignore[arg-type]
    )

    profile_hash = runtime.pipeline.profile_sha256(
        AnalysisPipelineProfile()
    )
    assert len(profile_hash) == 64


class _Worker:
    def __init__(self, stop_event: threading.Event) -> None:
        self.stop_event = stop_event
        self.calls = 0

    def process_one(self) -> AnalysisWorkerResult:
        self.calls += 1
        if self.calls == 1:
            return AnalysisWorkerResult(status=AnalysisWorkerStatus.SUCCEEDED)
        self.stop_event.set()
        return AnalysisWorkerResult(status=AnalysisWorkerStatus.IDLE)


def test_worker_loop_drains_work_and_stops_cooperatively(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stop_event = threading.Event()
    worker = _Worker(stop_event)
    logger = logging.getLogger("analysis-worker-test")

    with caplog.at_level(logging.INFO, logger=logger.name):
        run_worker(
            worker,  # type: ignore[arg-type]
            poll_seconds=0.01,
            stop_event=stop_event,
            logger=logger,
        )

    assert worker.calls == 2
    assert "analysis_item_processed" in caplog.text
