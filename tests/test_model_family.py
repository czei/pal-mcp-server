"""Which company built a model. Reviewers are chosen by this, so a wrong answer breaks independence."""

import pytest

from utils.model_family import get_model_family, normalize_family


@pytest.mark.parametrize(
    "model_id, family",
    [
        ("gpt-6.2-sol", "openai"),
        ("gpt5.4", "openai"),
        ("o3-mini", "openai"),
        ("codex-mini", "openai"),
        ("gemini-4-neon", "google"),
        ("grok-4", "xai"),
        ("MiniMax-Text-01", "minimax"),
        ("abab6.5s-chat", "minimax"),
        ("deepseek-v4-pro", "deepseek"),
        ("llama3.2", "meta"),
        ("opus", "anthropic"),
        ("claude-opus-5-5", "anthropic"),
        ("anthropic.claude-sonnet-4.1-20250805-v1:0", "anthropic"),
        ("anthropic/claude-opus-5.5", "anthropic"),
        ("google/gemini-4-hydrogen", "google"),
        ("minimax/minimax-m4", "minimax"),
        ("openai/o3-pro", "openai"),
        ("z-ai/glm-5.3-flash", "z-ai"),
        ("qwen/qwen3.7-max", "qwen"),
        ("mistralai/mistral-large-2411", "mistral"),
        ("x-ai/some-new-name", "xai"),  # unknown name, known vendor
        ("some-host/claude-opus-5.5", "anthropic"),  # the name wins over whoever hosts it
        ("deepseek-r1-distill-llama-70b", "deepseek"),  # first name wins
    ],
)
def test_known_models(model_id, family):
    assert get_model_family(model_id) == family


@pytest.mark.parametrize("model_id", ["", "sol", "mystery-1", "some-lab/mystery-1", "foo3-large", "solo3"])
def test_unknown_models_are_not_guessed(model_id):
    assert get_model_family(model_id) is None


def test_a_family_can_be_given_by_company_or_model_name():
    assert normalize_family("Anthropic") == "anthropic"
    assert normalize_family("x-ai") == "xai"
    assert normalize_family("claude-fable-5-2") == "anthropic"
    assert normalize_family("nobody") is None
