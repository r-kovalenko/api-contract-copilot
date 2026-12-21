from unittest.mock import patch

import pytest

from check_environment import invalid_settings, main

STAGING = {
    "TARGET_ENVIRONMENT": "staging",
    "APP_ENV": "staging",
    "DATABASE_URL": "postgresql+psycopg://demo:synthetic%40value@db.example.com:5432/demo",
    "COPILOT_PUBLIC_ORIGIN": "https://test.example.com",
    "COPILOT_DB_CA_FILE": "/run/certs/ca.pem",
}
LIVE = {
    **STAGING,
    "LLM_PROVIDER": "openai",
    "LLM_ENABLE_LIVE": "1",
    "OPENAI_MODEL": "synthetic-model",
    "OPENAI_API_KEY": "synthetic-private-key",
}


def test_postgresql_explicit_tls_without_port():
    value = "postgresql://demo:synthetic@db.example.com/demo?sslmode=verify-full"
    assert invalid_settings(dict(STAGING, DATABASE_URL=value)) == []


@pytest.mark.parametrize(
    "value",
    [
        "synthetic-private-db",
        "postgresql://demo@db.example.com/demo",
        "postgresql://demo:%20@db.example.com/demo",
        "postgresql://demo:synthetic@/demo",
        "postgresql://demo:synthetic@db.example.com:65536/demo",
        "postgresql://demo:synthetic@db.example.com/",
        "postgresql://demo:synthetic@db.example.com/demo#fragment",
        STAGING["DATABASE_URL"] + "?sslmode=require",
        STAGING["DATABASE_URL"] + "?sslmode=verify-full&sslmode=verify-full",
        STAGING["DATABASE_URL"] + "?%68ost=other",
        STAGING["DATABASE_URL"] + "?service=other",
        STAGING["DATABASE_URL"] + "?password=private",
    ],
)
def test_invalid_url_never_printed(capsys, value):
    with patch.dict("os.environ", dict(STAGING, DATABASE_URL=value), clear=True):
        assert main() == 1
    captured = capsys.readouterr()
    assert captured.out.strip() == "Missing or invalid settings: DATABASE_URL"
    assert not captured.err


@pytest.mark.parametrize("target", ["staging", "production"])
def test_offline_requires_no_model_credentials(target):
    assert invalid_settings(dict(STAGING, TARGET_ENVIRONMENT=target, APP_ENV=target)) == []


@pytest.mark.parametrize(
    "name,value",
    [
        ("APP_ENV", "production"),
        ("APP_ENV", ""),
        ("DATABASE_URL", " "),
        ("COPILOT_PUBLIC_ORIGIN", "http://test.example.com"),
        ("COPILOT_PUBLIC_ORIGIN", "https://test.example.com/"),
        ("COPILOT_DB_CA_FILE", "relative"),
        ("COPILOT_DB_CA_FILE", "/run/../ca.pem"),
        ("LLM_PROVIDER", "anthropic"),
        ("LLM_ENABLE_LIVE", "0"),
        ("OPENAI_MODEL", "invalid model"),
        ("OPENAI_API_KEY", " "),
    ],
)
def test_invalid_setting(name, value):
    assert invalid_settings({**LIVE, name: value}) == [name]


def test_unknown_target_and_conflicting_live_flag():
    assert invalid_settings(dict(STAGING, APP_ENV="local", TARGET_ENVIRONMENT="local")) == [
        "APP_ENV"
    ]
    assert invalid_settings(dict(STAGING, LLM_ENABLE_LIVE="1")) == ["LLM_ENABLE_LIVE"]


@pytest.mark.parametrize("invalid", [True, False])
def test_output_never_includes_values(capsys, invalid):
    settings = dict(LIVE)
    if invalid:
        settings["OPENAI_MODEL"] = "synthetic-private bad"
    with patch.dict("os.environ", settings, clear=True):
        assert main() == int(invalid)
    captured = capsys.readouterr()
    assert "synthetic" not in captured.out + captured.err
    assert ("OPENAI_MODEL" in captured.out) == invalid
