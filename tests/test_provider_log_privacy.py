"""The OpenAI-style providers must not log what was sent or answered, and must report real usage."""

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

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
