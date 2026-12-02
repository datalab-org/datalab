from pathlib import Path

import pytest
from pydantic import ValidationError

from pydatalab.config import ToolsSettings


def test_tools_settings_use_native_collections_and_reject_duplicate_order():
    settings = ToolsSettings.model_validate(
        {"order": ["first-tool", "second-tool"], "disabled": ["second-tool"]}
    )

    assert settings.ORDER == ["first-tool", "second-tool"]
    assert settings.DISABLED == {"second-tool"}
    assert settings.ALLOW_INSECURE_HTTP is False

    with pytest.raises(ValidationError, match="must not contain duplicate"):
        ToolsSettings.model_validate({"order": ["first-tool", "first-tool"]})


def test_tools_settings_allow_insecure_http_can_be_enabled(monkeypatch):
    from pydatalab.config import ServerConfig

    assert ToolsSettings(ALLOW_INSECURE_HTTP=True).ALLOW_INSECURE_HTTP is True

    monkeypatch.setenv("PYDATALAB_TOOLS__ALLOW_INSECURE_HTTP", "true")
    assert ServerConfig().TOOLS.ALLOW_INSECURE_HTTP is True


def test_default_settings():
    from pydatalab.config import ServerConfig

    config = ServerConfig()
    assert config.MONGO_URI == "mongodb://localhost:27017/datalabvue"
    assert config.SECRET_KEY
    assert Path(config.FILE_DIRECTORY).name == "files"


def test_block_type_allow_list_settings():
    from pydatalab.config import ServerConfig

    assert ServerConfig().BLOCK_TYPE_ALLOW_LIST is None
    assert ServerConfig(BLOCK_TYPE_ALLOW_LIST=[]).BLOCK_TYPE_ALLOW_LIST == []
    assert ServerConfig(BLOCK_TYPE_ALLOW_LIST=["comment", "xrd"]).BLOCK_TYPE_ALLOW_LIST == [
        "comment",
        "xrd",
    ]


def test_item_type_allow_list_settings(monkeypatch):
    from pydatalab.config import ItemTypeAllowListEntry, ServerConfig

    assert ServerConfig().ITEM_TYPE_ALLOW_LIST is None
    assert ServerConfig(ITEM_TYPE_ALLOW_LIST=[]).ITEM_TYPE_ALLOW_LIST == []

    config = ServerConfig(
        ITEM_TYPE_ALLOW_LIST=[
            "samples",
            {"type": "cells", "block_type_allow_list": ["comment", "cycle"]},
            {"type": "equipment", "block_type_allow_list": []},
            {"type": "starting_materials", "block_type_allow_list": None},
        ]
    )
    assert config.ITEM_TYPE_ALLOW_LIST == [
        ItemTypeAllowListEntry(type="samples", block_type_allow_list=None),
        ItemTypeAllowListEntry(type="cells", block_type_allow_list=["comment", "cycle"]),
        ItemTypeAllowListEntry(type="equipment", block_type_allow_list=[]),
        ItemTypeAllowListEntry(type="starting_materials", block_type_allow_list=None),
    ]

    monkeypatch.setenv(
        "PYDATALAB_ITEM_TYPE_ALLOW_LIST",
        '["samples", {"type": "cells", "block_type_allow_list": ["comment"]}]',
    )
    assert ServerConfig().ITEM_TYPE_ALLOW_LIST == [
        ItemTypeAllowListEntry(type="samples", block_type_allow_list=None),
        ItemTypeAllowListEntry(type="cells", block_type_allow_list=["comment"]),
    ]

    with pytest.raises(ValueError, match="Field required"):
        ServerConfig(ITEM_TYPE_ALLOW_LIST=[{"type": "samples"}])


def test_item_type_allow_list_rejects_duplicate_types():
    from pydatalab.config import ServerConfig

    with pytest.raises(ValueError, match="duplicate item types: samples"):
        ServerConfig(
            ITEM_TYPE_ALLOW_LIST=[
                "samples",
                {"type": "samples", "block_type_allow_list": []},
            ]
        )


def test_update_settings():
    from pydatalab.config import ServerConfig

    config = ServerConfig()
    new_settings = {
        "mongo_uri": "mongodb://test",
        "new_key": "some new data",
    }
    config.update(new_settings)

    assert new_settings["mongo_uri"] == config.MONGO_URI
    assert new_settings["new_key"] == config.NEW_KEY
    assert config.SECRET_KEY
    assert Path(config.FILE_DIRECTORY).name == "files"


def test_config_override():
    from pydatalab.main import create_app

    app = create_app(
        config_override={"REMOTE_FILESYSTEMS": [{"hostname": None, "path": "/", "name": "local"}]}
    )
    assert app.config["REMOTE_FILESYSTEMS"][0]["hostname"] is None
    assert app.config["REMOTE_FILESYSTEMS"][0]["path"] == Path("/")

    from pydatalab.config import CONFIG

    assert CONFIG.REMOTE_FILESYSTEMS[0].hostname is None
    assert CONFIG.REMOTE_FILESYSTEMS[0].path == Path("/")


def test_env_var_flask_config_override(secret_key, tmp_path):
    """Temporarily set an environment variable and check that it gets
    passed to the flask config correctly. Also make sure that the datalab
    secret key is preferred over the env var.
    """
    with pytest.MonkeyPatch.context() as m:
        from pydatalab.main import create_app

        m.setenv("FLASK_MAIL_PASSWORD_MOCK", "env_password")
        m.setenv("FLASK_SECRET_KEY", "too-short")
        m.setenv("MAIL_PASSWORD", "runtime_password")
        m.setenv("DATALAB_UNRELATED_CONFIG", "not_app_config")
        env_file = tmp_path / ".env"
        env_file.write_text("MAIL_PASSWORD=dotenv_password\n")
        app = create_app(env_file=env_file)
        assert app.config["MAIL_PASSWORD_MOCK"] == "env_password"  # noqa: S105
        assert app.config["SECRET_KEY"] == secret_key  # noqa: S105
        assert app.config["MAIL_PASSWORD"] == "runtime_password"  # noqa: S105
        assert "DATALAB_UNRELATED_CONFIG" not in app.config


def test_runtime_env_vars_enable_integrations_without_env_file(monkeypatch, tmp_path):
    """Integration secrets given only as process environment variables (as in Docker,
    where `pydatalab/.env` is injected at runtime rather than baked into the image)
    should reach the Flask config and enable the corresponding feature flags.
    """
    from pydatalab.feature_flags import (
        FEATURE_FLAGS,
        RUNTIME_CONFIG_ENV_VARS,
        AIIntegrations,
        AuthMechanisms,
    )
    from pydatalab.main import create_app

    # FEATURE_FLAGS is a global singleton, so start from clean flags and restore after
    monkeypatch.setattr(FEATURE_FLAGS, "auth_mechanisms", AuthMechanisms())
    monkeypatch.setattr(FEATURE_FLAGS, "ai_integrations", AIIntegrations())

    for key in RUNTIME_CONFIG_ENV_VARS:
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_ID", "runtime-github-id")
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_SECRET", "runtime-github-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "runtime-anthropic-key")

    empty_env_file = tmp_path / ".env"
    empty_env_file.write_text("")
    app = create_app(env_file=empty_env_file)

    assert app.config["GITHUB_OAUTH_CLIENT_ID"] == "runtime-github-id"
    assert app.config["GITHUB_OAUTH_CLIENT_SECRET"] == "runtime-github-secret"  # noqa: S105
    assert app.config["ANTHROPIC_API_KEY"] == "runtime-anthropic-key"
    assert FEATURE_FLAGS.auth_mechanisms.github is True
    assert FEATURE_FLAGS.ai_integrations.anthropic is True

    # Integrations with only some (or none) of their variables set stay disabled
    assert FEATURE_FLAGS.auth_mechanisms.orcid is False
    assert FEATURE_FLAGS.ai_integrations.openai is False


def test_validators():
    from pydatalab.config import ServerConfig

    # check bad prefix
    with pytest.raises(
        RuntimeError, match="Identifier prefix must be less than 12 characters long,"
    ):
        _ = ServerConfig(IDENTIFIER_PREFIX="this prefix is way way too long", TESTING=False)


def test_mail_settings_combinations(tmpdir):
    """Tests that the config file mail settings get passed
    correctly to the flask settings, and that additional
    overrides can be provided as environment variables.
    """

    from pydatalab.config import CONFIG, SMTPSettings
    from pydatalab.main import create_app

    CONFIG.update(
        {
            "EMAIL_AUTH_SMTP_SETTINGS": SMTPSettings(
                MAIL_SERVER="example.com",
                MAIL_DEFAULT_SENDER="test@example.com",
                MAIL_PORT=587,
                MAIL_USE_TLS=True,
                MAIL_USERNAME="user",
            )
        }
    )

    app = create_app()
    assert app.config["MAIL_SERVER"] == "example.com"
    assert app.config["MAIL_DEFAULT_SENDER"] == "test@example.com"
    assert app.config["MAIL_PORT"] == 587
    assert app.config["MAIL_USE_TLS"] is True
    assert app.config["MAIL_USERNAME"] == "user"

    # write temporary .env file and check that it overrides the config
    env_file = Path(tmpdir.join(".env"))
    env_file.write_text("MAIL_PASSWORD=password\nMAIL_DEFAULT_SENDER=test2@example.com")

    app = create_app(env_file=env_file)
    assert app.config["MAIL_PASSWORD"] == "password"  # noqa: S105
    assert app.config["MAIL_DEFAULT_SENDER"] == "test2@example.com"


def test_key_strength_checker():
    from pydatalab.feature_flags import _check_key_strength
    from pydatalab.main import create_app

    with pytest.raises(RuntimeError, match="Shannon entropy"):
        create_app({"SECRET_KEY": "short"})

    with pytest.raises(RuntimeError, match="Shannon entropy"):
        assert _check_key_strength("a" * 32)

    with pytest.raises(RuntimeError, match="Shannon entropy"):
        assert _check_key_strength("ab" * 16)

    assert _check_key_strength("abcdefghijklmnopqrstuvwxyz") is None


def test_bad_export_dir_fails_startup(tmp_path, monkeypatch, secret_key):
    """App startup should fail if the `.eln` export directory cannot be created."""
    from pydatalab.main import create_app
    from pydatalab.routes.v0_1 import export

    # A path nested under a regular file can never be created as a directory
    not_a_dir = tmp_path / "not-a-dir"
    not_a_dir.write_text("")
    monkeypatch.setattr(export, "_export_dir", lambda: not_a_dir / "eln-exports")

    # Reset the secret key, as previous tests may have left a weak one in the global config
    with pytest.raises(RuntimeError, match="export directory"):
        create_app({"SECRET_KEY": secret_key})
