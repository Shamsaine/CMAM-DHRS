import pytest
from pydantic import ValidationError

from cmam_dhrs.core.config import Settings
from cmam_dhrs.core.security import generate_secret_key
from cmam_dhrs.main import create_app


def test_environment_loading(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "APP_ENV=test\nAPP_NAME=from-file\nDATABASE_URL=postgresql+asyncpg://u:p@localhost/test_db\n"
        "REDIS_URL=redis://localhost:6379/0\nSECRET_KEY=test-key\n"
        'CORS_ORIGINS=["http://localhost:5173"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_NAME", "from-environment")
    settings = Settings(_env_file=env)
    assert settings.app_name == "from-environment"
    assert settings.app_env == "test"
    assert settings.cors_origins == ["http://localhost:5173"]
    assert "test-key" not in repr(settings)
    assert "u:p@" not in repr(settings)


@pytest.mark.parametrize(
    "values",
    [
        {"app_env": "unknown"},
        {"database_url": "sqlite:///db"},
        {"redis_url": "http://localhost"},
        {"cors_origins": ["*"]},
        {"cors_origins": ["https://example.com/path"]},
        {"api_v1_prefix": "api/v1"},
        {"api_v1_prefix": "/api/v1/"},
        {"secret_key": ""},
        {"infrastructure_timeout_seconds": 0},
    ],
)
def test_invalid_settings(settings, values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(settings.model_dump() | values))


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize(
    "values",
    [
        {"secret_key": "development-only-change-this-secret-key"},
        {"debug": True},
        {"redis_required": False},
        {"cors_origins": ["http://example.com"]},
        {"database_url": "postgresql+asyncpg://cmam:cmam_dev_password@localhost/db"},
    ],
)
def test_production_rejects_insecure_defaults(settings, environment, values):
    config = (
        settings.model_dump()
        | {
            "app_env": environment,
            "secret_key": generate_secret_key(),
            "cors_origins": [],
            "database_url": "postgresql+asyncpg://service:unique-deployment-password@localhost/db",
        }
        | values
    )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **config)


def test_application_factory_and_production_docs(settings):
    app = create_app(settings)
    assert app.title == settings.app_name
    assert app.version == settings.app_version
    assert app.debug is False
    production = Settings(
        _env_file=None,
        **(
            settings.model_dump()
            | {
                "app_env": "production",
                "secret_key": generate_secret_key(),
                "cors_origins": [],
                "database_url": "postgresql+asyncpg://service:unique-deployment-password@localhost/db",
            }
        ),
    )
    app = create_app(production)
    assert app.docs_url is None and app.openapi_url is None and app.redoc_url is None
