"""Real SDK clients against a local HTTP server: checks what we send and how we fail."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from biopaper import llm
from biopaper.constants import API_KEY_URLS, GROQ_STRICT_MODELS, MODELS
from biopaper.models import PubMedQuery

ANSWER = '{"in_scope": true, "query": "nipt"}'
ANTHROPIC = {
    "id": "m", "type": "message", "role": "assistant", "model": "x", "stop_sequence": None,
    "stop_reason": "end_turn", "content": [{"type": "text", "text": ANSWER}],
    "usage": {"input_tokens": 1, "output_tokens": 1},
}  # fmt: skip
OPENAI = {
    "id": "r", "object": "response", "created_at": 1, "model": "x", "status": "completed",
    "output": [{"type": "message", "id": "o", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": ANSWER, "annotations": []}]}],
    "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
}  # fmt: skip
GROQ = {
    "id": "c", "object": "chat.completion", "created": 1, "model": "x",
    "choices": [{"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": ANSWER}}],
}  # fmt: skip


@pytest.fixture
def server(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.seen.append(json.loads(body))
            self.send_response(self.server.status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(self.server.reply).encode())

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.seen, http.status = [], 200
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"
    for name in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "GROQ_BASE_URL"):
        monkeypatch.setenv(name, url)
    yield http
    http.shutdown()
    http.server_close()


def ask(provider, model=None):
    model = model or MODELS[provider][0]
    return llm.generate(provider, model, "key", "SYSTEM", "USER", PubMedQuery)


@pytest.mark.parametrize(
    ("provider", "reply"), [("Anthropic", ANTHROPIC), ("OpenAI", OPENAI), ("Groq", GROQ)]
)
def test_each_provider_round_trip(server, provider, reply):
    server.reply = reply
    assert ask(provider).query == "nipt"
    sent = json.dumps(server.seen[0])
    assert "json_schema" in sent and "SYSTEM" in sent and "USER" in sent


def test_constants_cover_every_provider_and_match_readme():
    assert set(MODELS) == set(API_KEY_URLS) == set(llm.PROVIDERS)
    assert MODELS["Groq"][0] in GROQ_STRICT_MODELS
    readme = (Path(__file__).parent.parent / "README.md").read_text()
    for name in MODELS:
        assert f"| {name} | `{MODELS[name][0]}` | <{API_KEY_URLS[name]}> |" in readme


def test_provider_specific_fields(server):
    server.reply = ANTHROPIC
    ask("Anthropic")
    assert server.seen[-1]["fallbacks"] == "default"
    server.reply = OPENAI
    ask("OpenAI")
    assert server.seen[-1]["store"] is False
    server.reply = GROQ
    ask("Groq", "llama-3.3-70b-versatile")
    assert server.seen[-1]["response_format"] == {"type": "json_object"}
    assert "additionalProperties" in server.seen[-1]["messages"][0]["content"]


def test_refusal_is_not_retried(server):
    server.reply = ANTHROPIC | {"stop_reason": "refusal", "content": []}
    with pytest.raises(llm.LLMError, match="declined"):
        ask("Anthropic")
    assert len(server.seen) == 1


@pytest.mark.parametrize("provider", ["Anthropic", "OpenAI", "Groq"])
@pytest.mark.parametrize(
    ("status", "message", "expected"),
    [
        (401, "bad key sk-secret", "rejected the API key"),
        (404, "no model", "does not offer"),
        (400, "prompt is too long", "too long"),
    ],
)
def test_api_errors_are_readable(server, provider, status, message, expected):
    server.status, server.reply = status, {"error": {"message": message, "type": "x"}}
    with pytest.raises(llm.LLMError, match=expected) as caught:
        ask(provider)
    assert "sk-secret" not in str(caught.value)
