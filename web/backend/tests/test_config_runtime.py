"""Runtime/config path resolution keeps legacy data working while isolating new data."""

from __future__ import annotations

import pathlib

from app import config


def test_legacy_or_runtime_resolution(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    runtime = tmp_path / "runtime"
    repo.mkdir()
    runtime.mkdir()
    monkeypatch.setattr(config, "PROJECT_ROOT", repo)
    monkeypatch.setattr(config, "RUNTIME_DIR", runtime)
    monkeypatch.setattr(config, "RUNTIME_ENABLED", True)

    # New install: nothing exists yet -> runtime directory wins.
    assert config._legacy_or_runtime("state/state.json") == runtime / "state/state.json"

    # Runtime data already exists -> runtime wins.
    runtime_state = runtime / "state/state.json"
    runtime_state.parent.mkdir(parents=True)
    runtime_state.write_text("{}", encoding="utf-8")
    assert config._legacy_or_runtime("state/state.json") == runtime_state

    # Legacy repository data exists and no runtime copy -> legacy is kept.
    legacy_log = repo / "logs/manager.log"
    legacy_log.parent.mkdir(parents=True)
    legacy_log.write_text("old", encoding="utf-8")
    assert config._legacy_or_runtime("logs/manager.log") == legacy_log


def test_resolve_manager_path_absolute_and_relative(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path / "repo")
    monkeypatch.setattr(config, "RUNTIME_DIR", tmp_path / "runtime")
    monkeypatch.setattr(config, "RUNTIME_ENABLED", True)
    absolute = tmp_path / "elsewhere" / "backups"
    assert config.resolve_manager_path(str(absolute)) == absolute

    relative = config.resolve_manager_path("backups")
    assert relative == tmp_path / "runtime" / "backups"


def test_resolve_manager_path_without_runtime_uses_repo(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    monkeypatch.setattr(config, "PROJECT_ROOT", repo)
    monkeypatch.setattr(config, "RUNTIME_ENABLED", False)
    assert config.resolve_manager_path("state/state.json") == repo / "state/state.json"


def test_restore_prefix_default_is_runtime_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path / "repo")
    monkeypatch.setenv("HM_WEB_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(config.os, "name", "nt")
    assert config._default_restore_prefix() == tmp_path / "runtime" / "restore-root"
    assert config._default_restore_prefix().is_absolute()


def test_runtime_defaults_are_not_hardcoded_to_old_server(tmp_path):
    root = pathlib.Path(config.PROJECT_ROOT)
    assert root.is_absolute()
    assert str(config.WEB_DIR).endswith(str(pathlib.Path("web")))
