from __future__ import annotations

import uvicorn

from agent_visibility_analysis.api.config import ApiSettings


def main() -> None:
    settings = ApiSettings()
    uvicorn.run(
        "agent_visibility_analysis.api.app:app",
        host=settings.host,
        port=settings.port,
        timeout_keep_alive=10,
        timeout_graceful_shutdown=10,
        access_log=False,
    )


if __name__ == "__main__":  # pragma: no cover - exercised by container smoke
    main()
