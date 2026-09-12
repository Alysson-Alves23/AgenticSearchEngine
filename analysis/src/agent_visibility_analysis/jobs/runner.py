from __future__ import annotations

import logging
import signal
import threading

from agent_visibility_analysis.api.config import ApiSettings
from agent_visibility_analysis.api.database import build_database
from agent_visibility_analysis.api.logging import configure_logging
from agent_visibility_analysis.jobs.runtime import (
    AnalysisRuntimeConfigurationError,
    build_analysis_runtime,
)
from agent_visibility_analysis.jobs.worker import (
    AnalysisBatchWorker,
    AnalysisWorkerStatus,
)


def run_worker(
    worker: AnalysisBatchWorker,
    *,
    poll_seconds: float,
    stop_event: threading.Event,
    logger: logging.Logger,
) -> None:
    if poll_seconds <= 0:
        raise ValueError("poll_seconds must be positive")
    while not stop_event.is_set():
        result = worker.process_one()
        if result.status is not AnalysisWorkerStatus.IDLE:
            logger.info(
                "analysis_item_processed",
                extra={
                    "job_status": result.status.value,
                    "batch_id": str(result.batch_id) if result.batch_id else None,
                    "item_id": str(result.item_id) if result.item_id else None,
                    "run_id": str(result.run_id) if result.run_id else None,
                    "error_code": result.error_code,
                },
            )
        if result.status is AnalysisWorkerStatus.IDLE:
            stop_event.wait(poll_seconds)


def main() -> None:
    settings = ApiSettings()
    logger = configure_logging()
    database = build_database(settings)
    try:
        runtime = build_analysis_runtime(settings, database)
    except AnalysisRuntimeConfigurationError as error:
        raise SystemExit(f"Analysis worker configuration is invalid: {error}") from error

    stop_event = threading.Event()

    def request_stop(signum: int, frame: object) -> None:
        del signum, frame
        stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    database.open()
    try:
        run_worker(
            runtime.worker,
            poll_seconds=settings.analysis_worker_poll_seconds,
            stop_event=stop_event,
            logger=logger,
        )
    finally:
        database.close()


__all__ = ["main", "run_worker"]


if __name__ == "__main__":  # pragma: no cover - process entry point
    main()
