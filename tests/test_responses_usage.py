"""Token counts from OpenAI's Responses endpoint, which names them differently from chat completions."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from providers.openai import OpenAIModelProvider


@pytest.mark.no_mock_provider
@patch("providers.openai_compatible.OpenAI")
def test_usage_is_read(mock_openai):
    client = MagicMock()
    mock_openai.return_value = client
    client.responses.create.return_value = SimpleNamespace(
        output_text="done",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=34, total_tokens=1234),
        model="gpt-6.2-sol",
        id="r1",
        created_at=0,
    )
    response = OpenAIModelProvider("test-key").generate_content(prompt="hi", model_name="gpt-6.2-sol")
    assert (response.usage["input_tokens"], response.usage["output_tokens"]) == (1200, 34)
