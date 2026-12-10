"""Regression tests for interpreter paths that are symlinks inside a venv."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import dcc_mcp_illustrator.install_discovery as install_discovery
from dcc_mcp_illustrator.install_discovery import (
    PreflightError,
    _path_uses_link,
    _path_uses_link_above_leaf,
    _python_metadata,
    _venv_safe_python_path,
    resolve_install,
)
from dcc_mcp_illustrator.install_models import InstallRequest


def test_venv_python_symlink_stays_inside_venv(tmp_path: Path) -> None:
    bin_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    bin_dir.mkdir(parents=True)
    link = bin_dir / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable on this host: {exc}")

    normalized = _venv_safe_python_path(link)
    assert normalized == link
    assert normalized == _venv_safe_python_path(str(link))
    assert normalized != link.resolve()


def test_leaf_python_symlink_is_allowed_but_intermediate_links_are_not(tmp_path: Path) -> None:
    bin_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    bin_dir.mkdir(parents=True)
    link = bin_dir / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable on this host: {exc}")

    # The leaf is a venv Python symlink: allowed for interpreter checks only.
    assert _path_uses_link_above_leaf(link) is False
    assert _path_uses_link(link) is True

    # A link in a parent directory is still rejected by both helpers.
    linked_parent = tmp_path / "linked-venv"
    try:
        os.symlink(bin_dir, linked_parent)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are unavailable on this host")
    nested = linked_parent / link.name
    assert _path_uses_link_above_leaf(nested) is True
    assert _path_uses_link(nested) is True


def test_dotdot_cannot_hide_a_linked_parent_from_the_guard(tmp_path: Path) -> None:
    """Normalizing before the guard would collapse ``alias/..`` and hide the link."""
    real_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    real_dir.mkdir(parents=True)
    alias = tmp_path / "alias"
    try:
        os.symlink(real_dir, alias)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlinks are unavailable on this host: {exc}")

    raw = alias / ".." / "python"
    # The raw path still contains the linked parent, so the guard sees it.
    assert _path_uses_link_above_leaf(raw) is True
    # Normalizing first erases the link: resolve_install must check the raw path
    # before calling _venv_safe_python_path.
    assert _path_uses_link_above_leaf(_venv_safe_python_path(raw)) is False


def test_resolve_install_rejects_dotdot_hidden_linked_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Preflight must reject ``alias/../python`` when ``alias`` is a dir link.

    Without the pre-normalization check, the selected interpreter silently
    becomes ``<parent>/python`` -- a different file from the one requested --
    and inspection runs against the wrong Python.
    """
    real_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    real_dir.mkdir(parents=True)
    alias = tmp_path / "alias"
    try:
        os.symlink(real_dir, alias)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlinks are unavailable on this host: {exc}")

    # Stub host resolution so preflight reaches the Python safety check.
    monkeypatch.setattr(
        install_discovery,
        "_resolve_host",
        lambda *_args, **_kwargs: (tmp_path / "Illustrator.exe", "24.0"),
    )
    monkeypatch.setattr(
        install_discovery,
        "trusted_host_attestation",
        lambda *_args, **_kwargs: {"version": "24.0"},
    )
    called = []
    monkeypatch.setattr(
        install_discovery,
        "_python_metadata",
        lambda path: called.append(path) or {},
    )

    crafted = alias / ".." / "python"
    with pytest.raises(PreflightError, match="link|reparse"):
        resolve_install(
            InstallRequest(
                "install", dcc_path=str(tmp_path / "Illustrator.exe"), python=str(crafted)
            ),
            environ={},
        )
    assert called == []


def test_python_metadata_guard_rejects_linked_parent_but_allows_leaf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The inspection boundary rejects linked parents, not the venv leaf link.

    Both calls are stopped before Python is executed (the guard raises first),
    so the test needs no real interpreter metadata. A linked parent must be
    rejected; a leaf-only venv ``python`` symlink must pass the guard and reach
    the execution step.
    """
    bin_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    bin_dir.mkdir(parents=True)
    leaf = bin_dir / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, leaf)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable on this host: {exc}")

    executed = []

    def fake_run(command, **_kwargs):
        executed.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({}), stderr="")

    monkeypatch.setattr(install_discovery.subprocess, "run", fake_run)

    # Linked parent -> rejected before execution.
    alias = tmp_path / "alias"
    try:
        os.symlink(bin_dir, alias)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are unavailable on this host")
    with pytest.raises(PreflightError, match="crosses a link"):
        _python_metadata(alias / leaf.name)
    assert executed == []

    # Leaf-only venv symlink -> passes the guard and reaches execution.
    _python_metadata(leaf)
    assert executed
