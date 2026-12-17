"""Files that hold secrets are never sent to a reviewer."""

import random
import string
import time

import pytest

from tools.project_lookup.access import contains_secret, is_secret_name


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        ".env.local",
        ".env.bak-20260101",
        "prod.env",
        ".envrc",
        ".ENV",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
        "server.pem",
        "tls.KEY",
        "cert.p12",
        "site.crt",
        "push.p8",
        "store.jks",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.yaml",
        "terraform.tfvars",
        "terraform.tfstate",
        "home/.ssh/config",
        "home/.aws/config",
    ],
)
def test_secret_names(name):
    assert is_secret_name(f"project/{name}")


@pytest.mark.parametrize(
    "name",
    [".env.example", ".env.sample", "environment.py", "env.py", "keyboard.py", "id_rsa.pub", "secrets.py", "tokens.md"],
)
def test_ordinary_names(name):
    assert not is_secret_name(f"project/{name}")


def _random(length, alphabet=string.ascii_letters + string.digits):
    body = "".join(random.Random(7).choice(alphabet) for _ in range(length - 3))
    return body + "aB3"


# Built when the test runs, so that nothing in the repository looks like a real key
@pytest.mark.parametrize(
    "make",
    [
        lambda: "sk-" + _random(48),
        lambda: "sk-proj-" + _random(60),
        lambda: "sk-ant-" + "api03-" + _random(80),
        lambda: "sk-or-" + "v1-" + _random(64, "0123456789abcdef").lower(),
        lambda: "sk-" + _random(32, "0123456789abcdef").lower(),
        lambda: "AI" + "za" + _random(35),
        lambda: "AK" + "IA" + "ABCDEFGH23456789",
        lambda: "gh" + "p_" + _random(36),
        lambda: "github" + "_pat_" + _random(60),
        lambda: "xo" + "xb-" + "123456789012-" + _random(24),
        lambda: "-----BEGIN " + "RSA PRIVATE KEY-----",
        lambda: "-----BEGIN " + "PRIVATE KEY-----",
    ],
)
def test_keys_in_text(make):
    assert contains_secret(f'x = 1\ntoken = "{make()}"\n')


@pytest.mark.parametrize(
    "text",
    [
        'api_key = os.environ["OPENAI_API_KEY"]',
        "Set your api_key before running. Keys start with sk- and are long.",
        'os.environ["OPENAI_API_KEY"] = "sk-test-key-server-chat-test-not-real"',
        "-----BEGIN PUBLIC KEY-----",
        "risk-assessment-and-mitigation-strategies-for-2026-Q4",
    ],
)
def test_ordinary_text(text):
    assert not contains_secret(text)


@pytest.mark.parametrize("name", ["home/.docker/config.json", "home/.kube/config"])
def test_more_credential_folders(name):
    assert is_secret_name(name)


def test_a_crafted_file_does_not_take_forever():
    started = time.monotonic()
    assert not contains_secret("sk-" * 1_500_000)
    assert time.monotonic() - started < 5
