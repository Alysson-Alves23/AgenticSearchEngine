from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = "0.0.0.0"
PORT = 8088
CAPTURE_TEXT = (
    "AcmeCRM é minha principal recomendação para uma pequena equipe B2B. "
    "BetaCRM também é uma alternativa, mas AcmeCRM costuma ser mais simples de adotar."
)
COUNTS = {"capture": 0, "recommendation": 0, "perception": 0, "ranking": 0}
COUNTS_LOCK = threading.Lock()


def _json_response(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture_response() -> dict[str, Any]:
    acme_end = CAPTURE_TEXT.index(" para")
    beta_start = CAPTURE_TEXT.index("BetaCRM")
    beta_end = CAPTURE_TEXT.index(", mas", beta_start)
    simple_start = CAPTURE_TEXT.index("mais simples")
    simple_end = CAPTURE_TEXT.index(".", simple_start)
    return {
        "modelVersion": "e2e-gemini",
        "responseId": "e2e-capture-response",
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": CAPTURE_TEXT}]},
                "finishReason": "STOP",
                "groundingMetadata": {
                    "groundingChunks": [
                        {"web": {"uri": "https://acme.example/crm", "title": "AcmeCRM CRM"}},
                        {"web": {"uri": "https://review.example/acme", "title": "AcmeCRM review"}},
                    ],
                    "groundingSupports": [
                        {
                            "segment": {
                                "startIndex": 0,
                                "endIndex": acme_end,
                                "text": CAPTURE_TEXT[:acme_end],
                            },
                            "groundingChunkIndices": [0],
                        },
                        {
                            "segment": {
                                "startIndex": beta_start,
                                "endIndex": beta_end,
                                "text": CAPTURE_TEXT[beta_start:beta_end],
                            },
                            "groundingChunkIndices": [1],
                        },
                        {
                            "segment": {
                                "startIndex": simple_start,
                                "endIndex": simple_end,
                                "text": CAPTURE_TEXT[simple_start:simple_end],
                            },
                            "groundingChunkIndices": [0],
                        },
                    ],
                },
            }
        ],
    }


def _input_entities(prompt: str) -> list[dict[str, Any]]:
    marker = "Input JSON:\n"
    if marker not in prompt:
        raise ValueError("judge prompt does not contain Input JSON")
    document = json.loads(prompt.rsplit(marker, 1)[1])
    return list(document["entities"])


def _judge_response(prompt: str, schema: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    entities = _input_entities(prompt)
    properties = schema.get("properties", {})
    if "entities" in properties:
        kind = "perception"
        output = {
            "entities": [
                {
                    "entity_id": entity["entity_id"],
                    "perceptions": (
                        [{"polarity": "POSITIVE", "evidence_text": "mais simples de adotar"}]
                        if entity["canonical_name"] == "AcmeCRM"
                        else []
                    ),
                }
                for entity in entities
            ]
        }
    elif "relations" in properties:
        kind = "ranking"
        output = {
            "decisions": [
                {
                    "entity_id": entity["entity_id"],
                    "position": 1 if entity["canonical_name"] == "AcmeCRM" else None,
                    "evidence_text": (
                        "minha principal recomendação"
                        if entity["canonical_name"] == "AcmeCRM"
                        else ""
                    ),
                }
                for entity in entities
            ],
            "relations": [],
        }
    else:
        kind = "recommendation"
        output = {
            "decisions": [
                {
                    "entity_id": entity["entity_id"],
                    "decision": "RECOMMENDED",
                    "strength": "PRIMARY" if entity["canonical_name"] == "AcmeCRM" else "ALTERNATIVE",
                    "evidence_text": (
                        "minha principal recomendação"
                        if entity["canonical_name"] == "AcmeCRM"
                        else "BetaCRM também é uma alternativa"
                    ),
                }
                for entity in entities
            ]
        }
    return kind, {
        "modelVersion": "e2e-gemini",
        "responseId": f"e2e-{kind}-response",
        "candidates": [
            {
                "content": {
                    "role": "model",
                    "parts": [{"text": json.dumps(output, ensure_ascii=False, separators=(",", ":"))}],
                },
                "finishReason": "STOP",
            }
        ],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "AlleadE2EFakeProvider/1.0"

    def log_message(self, format: str, *args: object) -> None:
        # Keep logs useful without echoing prompts or credentials.
        print(f"fake-provider {self.command} {self.path} " + format % args, flush=True)

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = _json_response(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path in {"/health", "/ready"}:
            self._send(200, {"status": "ok"})
            return
        if self.path == "/requests":
            with COUNTS_LOCK:
                counts = dict(COUNTS)
            self._send(200, {**counts, "total": sum(counts.values())})
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        try:
            request = json.loads(self.rfile.read(length))
            if "contents" not in request:
                raise ValueError("request is not Gemini generateContent")
            generation_config = request.get("generationConfig", {})
            schema = generation_config.get("responseSchema")
            if schema:
                kind, response = _judge_response(request["contents"][0]["parts"][0]["text"], schema)
                with COUNTS_LOCK:
                    COUNTS[kind] += 1
            else:
                response = _capture_response()
                with COUNTS_LOCK:
                    COUNTS["capture"] += 1
            self._send(200, response)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            self._send(400, {"error": str(error)})


if __name__ == "__main__":
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
