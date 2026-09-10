from __future__ import annotations

import json
import os
from urllib.request import urlopen


def main() -> None:
    port = int(os.environ.get("ALLEAD_ENGINE_API_PORT", "8090"))
    with urlopen(
        f"http://127.0.0.1:{port}/internal/v1/analysis/health/ready",
        timeout=3,
    ) as response:
        payload = json.load(response)
        if response.status != 200 or payload != {"status": "ok"}:
            raise RuntimeError("Analysis API readiness check failed")


if __name__ == "__main__":  # pragma: no cover - container command
    main()
