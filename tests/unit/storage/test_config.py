"""StorageConfig.from_yaml + validation tests (INN-EXEC-A3).

Per ``docs/m2/storage_layer_contract.md`` §9.1 + §10.3 acceptance:

- The new PG-shape config loads successfully and resolves ``!env`` tags.
- The legacy ``type: sqlite`` shape fails fast with an actionable error
  (no silent fallback).
- Missing both ``password`` and ``database_url`` fails the after-validator.
- ``extra="forbid"`` rejects unknown fields with a clear error.
- ``database_url`` (when set) takes precedence over the host/port/db
  assembly path.
"""

from __future__ import annotations

import os
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from pydantic import SecretStr, ValidationError

from ict_trader.storage.config import StorageConfig

CANONICAL_PG_YAML = textwrap.dedent(
    """\
    system:
      storage:
        type: postgresql
        host: localhost
        port: 5432
        database: ict_trader
        user: ict_trader
        password: !env POSTGRES_PASSWORD
        database_url: !env DATABASE_URL
        pool:
          pool_size: 5
          max_overflow: 10
          pool_timeout: 30
          pool_recycle: 1800
        alembic:
          head_revision_required: true
    """
)

LEGACY_SQLITE_YAML = textwrap.dedent(
    """\
    system:
      storage:
        type: sqlite
        path: ./data/trades.db
    """
)


@pytest.fixture
def env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Drop env vars that would leak into BaseSettings during the test."""

    for var in (
        "POSTGRES_PASSWORD",
        "DATABASE_URL",
        "ICT_STORAGE_PASSWORD",
        "ICT_STORAGE_DATABASE_URL",
        "ICT_STORAGE_HOST",
        "ICT_STORAGE_PORT",
        "ICT_STORAGE_DATABASE",
        "ICT_STORAGE_USER",
        "ICT_STORAGE_POOL_SIZE",
        "ICT_STORAGE_MAX_OVERFLOW",
        "ICT_STORAGE_POOL_TIMEOUT",
        "ICT_STORAGE_POOL_RECYCLE",
        "ICT_STORAGE_HEAD_REVISION_REQUIRED",
    ):
        monkeypatch.delenv(var, raising=False)
    yield


def _write_yaml(tmp_path: Path, contents: str) -> Path:
    target = tmp_path / "system.yaml"
    target.write_text(contents, encoding="utf-8")
    return target


def test_pg_shape_loads_with_password_env(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "super-secret")
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))

    assert cfg.type == "postgresql"
    assert cfg.host == "localhost"
    assert cfg.port == 5432
    assert cfg.database == "ict_trader"
    assert cfg.user == "ict_trader"
    assert cfg.password is not None
    assert cfg.password.get_secret_value() == "super-secret"
    assert cfg.database_url is None
    assert cfg.pool_size == 5
    assert cfg.max_overflow == 10
    assert cfg.pool_timeout == 30
    assert cfg.pool_recycle == 1800
    assert cfg.head_revision_required is True


def test_pg_shape_resolves_database_url_env_when_set(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "ignored-when-url-set")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://cloud:cloud-pwd@cloud-host:5432/cloud_db",
    )
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))

    assert cfg.database_url is not None
    assert (
        cfg.resolved_database_url()
        == "postgresql+asyncpg://cloud:cloud-pwd@cloud-host:5432/cloud_db"
    )


def test_pg_shape_assembles_url_from_host_when_database_url_unset(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd1")
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))
    assert (
        cfg.resolved_database_url()
        == "postgresql+asyncpg://ict_trader:pwd1@localhost:5432/ict_trader"
    )
    assert (
        cfg.sync_database_url()
        == "postgresql://ict_trader:pwd1@localhost:5432/ict_trader"
    )


def test_legacy_sqlite_shape_fails_with_actionable_error(
    env_isolation: None, tmp_path: Path
) -> None:
    yaml_path = _write_yaml(tmp_path, LEGACY_SQLITE_YAML)
    with pytest.raises(ValueError) as exc_info:
        StorageConfig.from_yaml(yaml_path)

    msg = str(exc_info.value)
    assert "sqlite" in msg
    assert "postgresql" in msg
    assert "storage_layer_contract.md" in msg


def test_unknown_storage_type_fails_with_clear_error(
    env_isolation: None, tmp_path: Path
) -> None:
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            system:
              storage:
                type: cassandra
                host: localhost
            """
        ),
    )
    with pytest.raises(ValueError) as exc_info:
        StorageConfig.from_yaml(yaml_path)
    assert "postgresql" in str(exc_info.value)


def test_missing_password_and_database_url_fails(
    env_isolation: None, tmp_path: Path
) -> None:
    # Neither POSTGRES_PASSWORD nor DATABASE_URL is set; !env tags resolve
    # to None and the after-validator must reject the result.
    yaml_path = _write_yaml(tmp_path, CANONICAL_PG_YAML)
    with pytest.raises(ValidationError) as exc_info:
        StorageConfig.from_yaml(yaml_path)
    assert "database_url" in str(exc_info.value) or "password" in str(
        exc_info.value
    )


def test_unknown_storage_field_is_rejected(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd")
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            system:
              storage:
                type: postgresql
                host: localhost
                port: 5432
                database: ict_trader
                user: ict_trader
                password: !env POSTGRES_PASSWORD
                rogue_field: oops
            """
        ),
    )
    with pytest.raises(ValueError) as exc_info:
        StorageConfig.from_yaml(yaml_path)
    assert "rogue_field" in str(exc_info.value)


def test_missing_storage_block_fails_with_helpful_error(
    env_isolation: None, tmp_path: Path
) -> None:
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            system:
              timezone: America/New_York
            """
        ),
    )
    with pytest.raises(ValueError) as exc_info:
        StorageConfig.from_yaml(yaml_path)
    assert "storage" in str(exc_info.value)


def test_storage_block_at_top_level_is_also_accepted(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec §9.1 nests storage under ``system.storage``; tooling that
    feeds a pre-extracted block should still work."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd")
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            storage:
              type: postgresql
              host: localhost
              port: 5432
              database: ict_trader
              user: ict_trader
              password: !env POSTGRES_PASSWORD
            """
        ),
    )
    cfg = StorageConfig.from_yaml(yaml_path)
    assert cfg.host == "localhost"


def test_empty_env_value_treated_as_none(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An empty .env line (``POSTGRES_PASSWORD=``) must NOT yield an
    empty SecretStr — the validator should treat the secret as missing
    and bubble up a clear error so operators don't ship blank
    credentials."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "")
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValidationError):
        StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))


def test_resolved_database_url_raises_when_database_url_secret_is_empty(
    env_isolation: None,
) -> None:
    """A SecretStr wrapping an explicit empty string should still raise
    on resolution (defense in depth — !env tag already filters this,
    but explicit construction must also trip)."""

    cfg = StorageConfig(database_url=SecretStr(""), password=SecretStr("pwd"))
    cfg_no_pwd = StorageConfig(database_url=SecretStr(""), password=None)
    with pytest.raises(ValueError):
        cfg_no_pwd.resolved_database_url()
    # When password is set, resolution still falls through to URL first
    # and surfaces the empty-URL error rather than silently using password.
    with pytest.raises(ValueError):
        cfg.resolved_database_url()


def test_repository_system_yaml_loads_when_postgres_password_set(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end smoke: the real ``config/system.yaml`` shipped in the
    repo loads when ``POSTGRES_PASSWORD`` is provided. Guards against
    drift between the spec, the yaml file, and the loader."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "test-pwd")
    repo_root = Path(__file__).resolve().parents[3]
    real_yaml = repo_root / "config" / "system.yaml"
    if not real_yaml.exists():
        pytest.skip(f"config/system.yaml not present at {real_yaml}")

    cfg = StorageConfig.from_yaml(real_yaml)
    assert cfg.type == "postgresql"
    assert cfg.password is not None
    assert cfg.password.get_secret_value() == "test-pwd"


def test_yaml_env_loader_respects_existing_environment(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Sanity: !env reads the live os.environ snapshot, not a file."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "from-env-direct")
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))
    assert cfg.password is not None
    assert cfg.password.get_secret_value() == "from-env-direct"


def test_yaml_env_loader_does_not_leak_secrets_into_repr(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SecretStr fields must mask in repr — defense against accidental
    structlog / traceback exposure."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "highly-secret-token")
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))
    assert "highly-secret-token" not in repr(cfg)


def test_alembic_block_optional(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """When the alembic sub-block is absent the default
    head_revision_required=True still applies."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd")
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            system:
              storage:
                type: postgresql
                host: localhost
                port: 5432
                database: ict_trader
                user: ict_trader
                password: !env POSTGRES_PASSWORD
                pool:
                  pool_size: 7
            """
        ),
    )
    cfg = StorageConfig.from_yaml(yaml_path)
    assert cfg.pool_size == 7
    assert cfg.head_revision_required is True


def test_yaml_loader_rejects_non_mapping_top_level(
    env_isolation: None, tmp_path: Path
) -> None:
    yaml_path = tmp_path / "system.yaml"
    yaml_path.write_text("- 1\n- 2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        StorageConfig.from_yaml(yaml_path)


def test_yaml_loader_rejects_non_mapping_pool(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pwd")
    yaml_path = _write_yaml(
        tmp_path,
        textwrap.dedent(
            """\
            system:
              storage:
                type: postgresql
                host: localhost
                port: 5432
                database: ict_trader
                user: ict_trader
                password: !env POSTGRES_PASSWORD
                pool: "not a mapping"
            """
        ),
    )
    with pytest.raises(ValueError):
        StorageConfig.from_yaml(yaml_path)


def test_from_yaml_path_must_exist(env_isolation: None, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        StorageConfig.from_yaml(tmp_path / "does-not-exist.yaml")


def test_yaml_safe_loader_used_does_not_execute_arbitrary_python(
    env_isolation: None, tmp_path: Path
) -> None:
    """Defense in depth: ensure the loader rejects unsafe yaml tags
    (e.g. !!python/object) — would only fire if someone swapped
    SafeLoader for FullLoader."""

    yaml_path = tmp_path / "system.yaml"
    yaml_path.write_text(
        "system:\n  storage:\n    type: !!python/object:os.system 'rm -rf /'\n",
        encoding="utf-8",
    )
    with pytest.raises((ValueError, yaml.YAMLError)):
        StorageConfig.from_yaml(yaml_path)


def test_from_yaml_does_not_emit_password_via_basesettings_env_leak(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Edge: an attacker-controlled ``ICT_STORAGE_PASSWORD`` env var
    must not silently override the yaml password (which we treat as the
    declared source of truth). BaseSettings does prefer explicit kwargs,
    so this is a regression guard."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "yaml-derived")
    monkeypatch.setenv("ICT_STORAGE_PASSWORD", "rogue")
    cfg = StorageConfig.from_yaml(_write_yaml(tmp_path, CANONICAL_PG_YAML))
    assert cfg.password is not None
    assert cfg.password.get_secret_value() == "yaml-derived"


def test_concurrent_independent_loads_do_not_cross_contaminate(
    env_isolation: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Two distinct yaml files loaded back-to-back must yield distinct
    StorageConfig instances. Guard against a hidden classmethod cache."""

    monkeypatch.setenv("POSTGRES_PASSWORD", "shared-pwd")
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    a_dir.mkdir()
    b_dir.mkdir()
    yaml_a = _write_yaml(
        a_dir,
        CANONICAL_PG_YAML.replace("host: localhost", "host: a.example"),
    )
    yaml_b = _write_yaml(
        b_dir,
        CANONICAL_PG_YAML.replace("host: localhost", "host: b.example"),
    )
    cfg_a = StorageConfig.from_yaml(yaml_a)
    cfg_b = StorageConfig.from_yaml(yaml_b)
    assert cfg_a.host == "a.example"
    assert cfg_b.host == "b.example"


def test_yaml_loader_module_level_constructor_does_not_pollute_safe_loader(
    env_isolation: None,
) -> None:
    """The ``!env`` constructor lives on a private subclass; the global
    ``yaml.SafeLoader`` must remain unaffected so other safe_load callers
    don't unexpectedly start resolving env vars."""

    sentinel = "TEST_SENTINEL_VALUE"
    os.environ["NON_EXISTENT_VAR_TEST"] = sentinel
    try:
        with pytest.raises(yaml.YAMLError):
            yaml.safe_load("password: !env NON_EXISTENT_VAR_TEST")
    finally:
        del os.environ["NON_EXISTENT_VAR_TEST"]
