"""A fake model provider and sample documents for the stage review tests."""

import json
import time
from types import SimpleNamespace

import pytest

import config
from providers.registry import ModelProviderRegistry
from providers.shared import ProviderType
from resilience import registry as resilience_registry

SPEC = """# Feature Specification: Parcel Tracking

**Input**: User description: "Let customers follow their parcels"

## Requirements

- **FR-001**: Customers MUST be able to see where a parcel is
- **FR-002**: Parcel locations MUST NOT be shown to customers
- **SC-001**: Tracking feels fast
"""


def finding(severity="high", focus_area="consistency", **extra):
    return {
        "severity": severity,
        "focus_area": focus_area,
        "location": "Requirements",
        "quote": "Parcel locations MUST NOT be shown to customers",
        "requirement_ids": ["FR-001", "FR-002"],
        "problem": "FR-001 and FR-002 contradict each other",
        "consequence": "Customers either see no location, or see one they must not",
        "remedy": "Decide which one holds",
        **extra,
    }


def answer(*findings, **extra):
    return json.dumps({"findings": list(findings), **extra})


class FakeModels:
    """Stands in for every provider. Give each model a list of replies, used in order.

    A reply is answer text, an exception to raise, or a number of seconds to hang.
    """

    PROVIDERS = {"gpt": ProviderType.OPENAI, "gemini": ProviderType.GOOGLE, "claude": ProviderType.OPENROUTER}

    def __init__(self, context_window=1_000_000):
        self.replies = {}
        self.requests = []  # (model, system prompt, prompt)
        self.windows = {}
        self.context_window = context_window
        self.usage = {"input_tokens": 100, "output_tokens": 10}

    def add(self, model, *replies):
        self.replies[model] = list(replies)
        return self

    def get_provider_for_model(self, model):
        if model not in self.replies:
            return None
        kind = next((p for name, p in self.PROVIDERS.items() if name in model), ProviderType.CUSTOM)
        return SimpleNamespace(
            get_provider_type=lambda: kind,
            get_capabilities=lambda name: SimpleNamespace(
                model_name=name,
                context_window=self.windows.get(name, self.context_window),
                get_effective_temperature=lambda requested: requested,
            ),
            generate_content=self.generate_content,
        )

    def generate_content(self, prompt, model_name, system_prompt=None, **kwargs):
        self.requests.append((model_name, system_prompt, prompt))
        reply = self.replies[model_name].pop(0)
        if isinstance(reply, (int, float)):
            time.sleep(reply)
            reply = answer()
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply, usage=self.usage)

    @property
    def models_called(self):
        return [model for model, _, _ in self.requests]


@pytest.fixture
def models(monkeypatch, tmp_path):
    """Replace every provider with FakeModels, and log to a temporary folder."""
    fake = FakeModels()
    monkeypatch.setattr(ModelProviderRegistry, "get_provider_for_model", fake.get_provider_for_model)
    monkeypatch.setattr(config, "STAGE_REVIEW_MODELS", ["gpt-6.2-sol", "gemini-4-neon"])
    monkeypatch.setattr(config, "EVALUATION_LOG_DIR", str(tmp_path / "evaluation-logs"))
    resilience_registry.reset()
    yield fake
    resilience_registry.reset()


@pytest.fixture
def spec_file(tmp_path):
    path = tmp_path / "project" / "spec.md"
    path.parent.mkdir()
    path.write_text(SPEC)
    return path


def read_log(tmp_path):
    path = tmp_path / "evaluation-logs" / "evaluation.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
