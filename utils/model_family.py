"""
Which company built a model.

A reviewer must come from a different company than the model that wrote the work, so an unknown
model is reported as unknown, never guessed.
"""

import re
from typing import Optional

# Names a company's models start with, at the beginning of a word
_NAMES = {
    "anthropic": r"claude|opus|sonnet|haiku|fable",
    "openai": r"gpt|chatgpt|codex|o[134](?![a-z0-9])",
    "google": r"gemini|gemma",
    "xai": r"grok",
    "minimax": r"minimax|abab",
    "deepseek": r"deepseek",
    "meta": r"llama",
    "mistral": r"mistral|mixtral|codestral|devstral",
    "qwen": r"qwen|qwq",
    "z-ai": r"glm",
    "moonshot": r"kimi|moonshot",
}
_NAME_PATTERNS = {family: re.compile(rf"(?<![a-z0-9])(?:{names})") for family, names in _NAMES.items()}

# OpenRouter vendor prefixes, for models whose name says nothing
_VENDORS = {
    "anthropic": "anthropic",
    "openai": "openai",
    "google": "google",
    "x-ai": "xai",
    "minimax": "minimax",
    "deepseek": "deepseek",
    "meta-llama": "meta",
    "mistralai": "mistral",
    "qwen": "qwen",
    "z-ai": "z-ai",
    "moonshotai": "moonshot",
}


def get_model_family(model_id: str) -> Optional[str]:
    """Return the company behind a model, or None if it is not known.

    The model's own name wins over the vendor prefix, because a vendor may host someone else's model.
    """
    vendor, _, name = (model_id or "").strip().lower().rpartition("/")

    matches = [(match.start(), family) for family, p in _NAME_PATTERNS.items() if (match := p.search(name))]
    if matches:
        return min(matches)[1]
    return _VENDORS.get(vendor)


def normalize_family(value: str) -> Optional[str]:
    """Turn a company or model name, as a caller might write it, into a family."""
    key = (value or "").strip().lower()
    if key in _NAMES:
        return key
    return _VENDORS.get(key) or get_model_family(key)
