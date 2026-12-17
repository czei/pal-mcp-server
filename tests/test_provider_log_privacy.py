"""The OpenAI-style providers must not log what was sent or answered, and must report real usage."""

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

import server  # noqa: F401  Sets up logging. Imported here because it replaces pytest's log capture
from providers.openai import OpenAIModelProvider

PROMPT, ANSWER = "PRIVATE-DOCUMENT-TEXT", "PRIVATE-FINDING-TEXT"


@pytest.mark.no_mock_provider
@patch("providers.openai_compatible.OpenAI")
def test_responses_endpoint(mock_openai, caplog):
    client = MagicMock()
    mock_openai.return_value = client
    client.responses.create.return_value = SimpleNamespace(
        output_text=ANSWER,
        usage=SimpleNamespace(input_tokens=1200, output_tokens=34, total_tokens=1234),
        model="gpt-6.2-sol",
        id="r1",
        created_at=0,
    )

    with caplog.at_level(logging.DEBUG):
        response = OpenAIModelProvider("test-key").generate_content(prompt=PROMPT, model_name="gpt-6.2-sol")

    assert response.content == ANSWER
    assert (response.usage["input_tokens"], response.usage["output_tokens"]) == (1200, 34)
    assert PROMPT not in caplog.text
    assert ANSWER not in caplog.text
    # The log still says how much was sent
    assert f"{len(PROMPT)} characters" in caplog.text


@pytest.mark.no_mock_provider
def test_the_client_library_does_not_log_the_request(monkeypatch, caplog):
    """At debug level the OpenAI library logs whole requests, unless the server stops it."""
    sent = []

    def send(self, request, **kwargs):
        sent.append(request.content.decode())
        body = {
            "id": "r1",
            "object": "response",
            "created_at": 0,
            "model": "gpt-6.2-sol",
            "output": [
                {
                    "type": "message",
                    "id": "m1",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": ANSWER, "annotations": []}],
                }
            ],
            "parallel_tool_calls": False,
            "tool_choice": "auto",
            "tools": [],
            "usage": {
                "input_tokens": 5,
                "output_tokens": 6,
                "total_tokens": 11,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 0},
            },
        }
        return httpx.Response(200, json=body, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    with caplog.at_level(logging.DEBUG):
        response = OpenAIModelProvider("test-key").generate_content(prompt=PROMPT, model_name="gpt-6.2-sol")

    assert PROMPT in sent[0] and response.content == ANSWER
    assert response.usage["input_tokens"] == 5
    assert f"{len(PROMPT)} characters" in caplog.text  # Logging was being captured
    assert PROMPT not in caplog.text and ANSWER not in caplog.text


def test_tool_arguments_are_not_logged_by_the_protocol_library():
    assert not logging.getLogger("mcp.server.lowlevel.server").isEnabledFor(logging.DEBUG)
