from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from dcc_mcp_illustrator.install_contract import (
    EXIT_INSTALL,
    EXIT_OK,
    EXIT_PREFLIGHT,
)
from dcc_mcp_illustrator.install_discovery import default_extension_path
from dcc_mcp_illustrator.install_models import InstallRequest, ResolvedInstall
from dcc_mcp_illustrator.install_service import LifecycleDependencies, run_lifecycle
from dcc_mcp_illustrator.runtime import IllustratorStatus


class BridgeRunner:
    def __init__(self, *, leak: str | None = None):
        self.calls = []
        self.leak = leak

    def __call__(self, command, **kwargs):
        command = list(command)
        self.calls.append((command, kwargs))
        destination = Path(command[command.index("--dest") + 1])
        destination.mkdir(parents=True, exist_ok=True)
        # Keep the root file as generic rollback-test payload; CEP uses CSXS below.
        (destination / "manifest.xml").write_text("<ExtensionManifest />", encoding="utf-8")
        (destination / "CSXS").mkdir(exist_ok=True)
        (destination / "CSXS" / "manifest.xml").write_text(
            "<ExtensionManifest />", encoding="utf-8"
        )
        (destination / "adobepy.config.js").write_text(
            f"globalThis.__ADOBEPY_TOKEN='{kwargs['env']['ADOBEPY_TOKEN']}';",
            encoding="utf-8",
        )
        stdout = json.dumps(
            {
                "success": True,
                "host": "illustrator",
                "kind": "cep",
                "destination": str(destination),
                "config": str(destination / "adobepy.config.js"),
                "token_configured": True,
            }
        )
        if self.leak is not None:
            stdout += self.leak
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")


def resolved_install(tmp_path: Path, secret: str = "bridge-token-secret") -> ResolvedInstall:
    host = tmp_path / "Adobe Illustrator 2024" / "Support Files" / "Illustrator.exe"
    host.parent.mkdir(parents=True)
    host.write_bytes(b"host")
    bridge_bundle = tmp_path / "adobepy-0.12.0-windows-x64"
    bridge_cli = bridge_bundle / "bin" / "adobepy.exe"
    bridge_cli.parent.mkdir(parents=True)
    bridge_cli.write_bytes(b"cli")
    bridge_manifest = bridge_bundle / "package-manifest.json"
    bridge_manifest.write_text(
        json.dumps(
            {
                "name": "adobepy",
                "version": "0.12.0",
                "runtime": "windows-x64",
                "includes": ["bin/adobepy.exe"],
            }
        ),
        encoding="utf-8",
    )
    cli_bytes = bridge_cli.read_bytes()
    manifest_bytes = bridge_manifest.read_bytes()
    return ResolvedInstall(
        host_path=host,
        host_version="24.6",
        python_path=Path(sys.executable),
        python_version="3.12.10",
        core_version=importlib.metadata.version("dcc-mcp-core"),
        extension_path=tmp_path / "CEP" / "extensions" / "com.adobepy.bridge.illustrator",
        receipt_path=tmp_path / "state" / "receipts" / "illustrator.json",
        bootstrap_error_path=tmp_path / "state" / "bootstrap-errors.json",
        adobepy_cli=bridge_cli,
        token=secret,
        broker_url="http://127.0.0.1:47391",
        target="default",
        bridge_identity={
            "executable": str(bridge_cli.resolve()),
            "version": "0.12.0",
            "runtime": "windows-x64",
            "bytes": len(cli_bytes),
            "sha256": hashlib.sha256(cli_bytes).hexdigest(),
            "manifest_path": str(bridge_manifest.resolve()),
            "manifest_bytes": len(manifest_bytes),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "provenance": "official_checksum_release",
        },
    )


def healthy_dependencies(runner: BridgeRunner) -> LifecycleDependencies:
    host_pid = 41_001
    broker_pid = 41_002

    def readiness(resolved: ResolvedInstall) -> IllustratorStatus:
        return IllustratorStatus(
            True,
            version=resolved.host_version,
            target=resolved.target,
            identity={
                "host": "illustrator",
                "bridge_kind": "cep",
                "target": resolved.target,
                "host_version": resolved.host_version,
                "bridge_version": "0.12.0",
                "host_pid": host_pid,
                "process_start_identity": "test-host-start:41001",
                "process_executable": str(resolved.host_path),
                "instance_id": "illustrator-test-instance",
                "profile_id": "cep-test-profile",
                "plugin_root": str(resolved.extension_path),
                "plugin_module_origin": str(resolved.extension_path / "manifest.xml"),
                "connected_at_epoch_ms": int(time.time() * 1_000),
                "broker": {
                    "pid": broker_pid,
                    "process_start_identity": "test-broker-start:41002",
                    "executable": str(resolved.adobepy_cli),
                    "version": "0.12.0",
                    "instance_id": "adobepy-test-instance",
                },
            },
        )

    def process_probe(pid: int):
        if pid == host_pid:
            return {
                "ok": True,
                "executable": None,
                "process_start_identity": "test-host-start:41001",
            }
        if pid == broker_pid:
            return {
                "ok": True,
                "executable": None,
                "process_start_identity": "test-broker-start:41002",
            }
        return {"ok": False}

    def bound_process_probe(pid: int, resolved: ResolvedInstall):
        result = process_probe(pid)
        if pid == host_pid:
            result["executable"] = str(resolved.host_path)
        elif pid == broker_pid:
            result["executable"] = str(resolved.adobepy_cli)
        return result

    current: dict[str, ResolvedInstall] = {}

    def bound_readiness(resolved: ResolvedInstall) -> IllustratorStatus:
        current["resolved"] = resolved
        return readiness(resolved)

    return LifecycleDependencies(
        bridge_runner=runner,
        import_probe=lambda _python: (True, "adapter imports passed"),
        readiness_probe=bound_readiness,
        process_probe=lambda pid: bound_process_probe(pid, current["resolved"]),
    )


def test_install_dry_run_is_a_non_mutating_schema_v1_plan(tmp_path):
    resolved = resolved_install(tmp_path)
    runner = BridgeRunner()

    report, exit_code = run_lifecycle(
        InstallRequest("install", as_json=True, dry_run=True),
        resolved=resolved,
        dependencies=healthy_dependencies(runner),
    )

    assert exit_code == EXIT_OK
    assert report["schema_version"] == 1
    assert report["status"] == "planned"
    assert report["dcc_type"] == "illustrator"
    assert report["plan"]["mode"] == "fresh"
    assert report["plan"]["python"] == sys.executable
    assert report["receipt_path"] == str(resolved.receipt_path)
    assert report["verify"]["directly_usable"] is False
    assert runner.calls == []
    assert not resolved.extension_path.exists()
    assert not resolved.receipt_path.exists()


def test_install_round_trip_uses_env_token_and_reaches_typed_readiness(tmp_path):
    secret = "never-put-this-token-in-argv"
    resolved = resolved_install(tmp_path, secret)
    runner = BridgeRunner()
    dependencies = healthy_dependencies(runner)

    install_report, install_exit = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    receipt = json.loads(resolved.receipt_path.read_text(encoding="utf-8"))
    status_report, status_exit = run_lifecycle(
        InstallRequest("status", as_json=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    verify_report, verify_exit = run_lifecycle(
        InstallRequest("verify", as_json=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    uninstall_report, uninstall_exit = run_lifecycle(
        InstallRequest("uninstall", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )

    assert (install_exit, status_exit, verify_exit, uninstall_exit) == (0, 0, 0, 0)
    assert install_report["verify"]["directly_usable"] is True
    assert [step["id"] for step in install_report["steps"]] == [
        "preflight",
        "stage-bridge",
        "commit-extension",
        "write-receipt",
        "verify",
        "receipt",
        "host-attestation",
        "target-import",
        "typed-readiness",
    ]
    assert status_report["installation_state"] == "installed"
    assert verify_report["verify"]["directly_usable"] is True
    assert uninstall_report["status"] == "ok"
    assert not resolved.extension_path.exists()
    assert not resolved.receipt_path.exists()
    assert not list(
        resolved.extension_path.parent.glob(f".{resolved.extension_path.name}.recovery-*")
    )

    command, kwargs = runner.calls[0]
    assert "--token" not in command
    assert secret not in " ".join(command)
    assert kwargs["env"]["ADOBEPY_TOKEN"] == secret
    config_entry = next(item for item in receipt["files"] if item["path"] == "adobepy.config.js")
    assert config_entry["type"] == "file"
    assert config_entry["sensitive"] is True
    assert len(config_entry["sha256"]) == 64
    assert secret not in json.dumps(receipt)
    for report in (install_report, status_report, verify_report, uninstall_report):
        assert secret not in json.dumps(report)


def test_external_installer_output_that_leaks_the_token_fails_closed(tmp_path):
    secret = "leaked-token-must-be-redacted"
    resolved = resolved_install(tmp_path, secret)
    runner = BridgeRunner(leak=secret)

    report, exit_code = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=healthy_dependencies(runner),
    )

    serialized = json.dumps(report)
    assert exit_code == EXIT_INSTALL
    assert secret not in serialized
    assert report["verify"]["failure_stage"] == "install"
    assert not resolved.extension_path.exists()
    assert not resolved.receipt_path.exists()
    assert secret not in " ".join(runner.calls[0][0])


def test_broker_url_credentials_never_reach_the_external_process(tmp_path):
    credential = "broker-url-secret"
    resolved = replace(
        resolved_install(tmp_path),
        broker_url=f"http://operator:{credential}@127.0.0.1:47391",
    )
    runner = BridgeRunner()

    report, exit_code = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=healthy_dependencies(runner),
    )

    assert exit_code == EXIT_INSTALL
    assert runner.calls == []
    assert credential not in json.dumps(report)


def test_upgrade_rolls_back_when_receipt_commit_fails(tmp_path):
    resolved = resolved_install(tmp_path)
    initial_dependencies = healthy_dependencies(BridgeRunner())
    _, initial_exit = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=initial_dependencies,
    )
    assert initial_exit == EXIT_OK
    old_manifest = (resolved.extension_path / "manifest.xml").read_bytes()
    old_receipt = resolved.receipt_path.read_bytes()
    dependencies = healthy_dependencies(BridgeRunner())
    dependencies.receipt_writer = lambda *_args: (_ for _ in ()).throw(OSError("disk full"))

    report, exit_code = run_lifecycle(
        InstallRequest("upgrade", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )

    assert exit_code == EXIT_INSTALL
    assert report["verify"]["failure_stage"] == "rollback"
    assert (resolved.extension_path / "manifest.xml").read_bytes() == old_manifest
    assert resolved.receipt_path.read_bytes() == old_receipt


def _legacy_python_symlink_pair(tmp_path):
    """Return (lexical symlink path, resolved base path) for a non-venv interpreter."""
    link = tmp_path / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable on this host: {exc}")
    return link, link.resolve()


def test_legacy_resolved_python_receipt_is_treated_as_installed(tmp_path):
    """A legacy receipt holding a non-venv symlink's resolved base path must
    still match the lexical symlink path selected now for the same file."""
    from dcc_mcp_illustrator.install_verification import installation_state

    link, base = _legacy_python_symlink_pair(tmp_path)
    resolved = resolved_install(tmp_path)
    dependencies = healthy_dependencies(BridgeRunner())
    _, install_exit = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    assert install_exit == EXIT_OK

    # Legacy receipt recorded the resolved base path, not the symlink spelling.
    receipt = json.loads(resolved.receipt_path.read_text(encoding="utf-8"))
    receipt["python"] = str(base)
    resolved.receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    # Current selection uses the lexical symlink path; both name the same file.
    resolved_with_link = replace(resolved, python_path=link)
    assert str(resolved_with_link.python_path) != str(base)
    state, _ = installation_state(resolved_with_link)
    assert state == "installed"


def test_legacy_resolved_python_receipt_allows_upgrade(tmp_path):
    """Upgrade must not be blocked by a legacy resolved-path receipt when the
    selected non-venv symlink refers to the same runtime provenance."""
    link, base = _legacy_python_symlink_pair(tmp_path)
    resolved = resolved_install(tmp_path)
    dependencies = healthy_dependencies(BridgeRunner())
    _, install_exit = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    assert install_exit == EXIT_OK

    receipt = json.loads(resolved.receipt_path.read_text(encoding="utf-8"))
    receipt["python"] = str(base)
    resolved.receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    resolved_with_link = replace(resolved, python_path=link)
    upgrade_report, upgrade_exit = run_lifecycle(
        InstallRequest("upgrade", as_json=True, yes=True),
        resolved=resolved_with_link,
        dependencies=healthy_dependencies(BridgeRunner()),
    )

    assert upgrade_exit == EXIT_OK, upgrade_report
    assert upgrade_report["status"] in {"ok", "verified", "installed", "planned"}


def _looping_python_symlink(tmp_path):
    """Create a self-referential symlink.

    Whether ``Path.resolve()`` signals a loop here is Python-version dependent:
    versions before 3.13 raise ``RuntimeError``, while 3.13+ may return the
    path unchanged. Callers must not assume either behaviour, so this helper
    only guarantees that a circular link exists on disk.
    """
    link = tmp_path / ("python-loop.exe" if os.name == "nt" else "python-loop")
    try:
        os.symlink(link, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks are unavailable on this host: {exc}")
    return link


def test_receipt_python_symlink_loop_does_not_raise(tmp_path):
    """A looping legacy receipt path must compare False, not leak a RuntimeError."""
    from dcc_mcp_illustrator.install_verification import _python_path_matches_receipt

    loop = _looping_python_symlink(tmp_path)
    resolved = resolved_install(tmp_path)

    assert _python_path_matches_receipt(str(loop), resolved) is False
    # Exact lexical matches and non-looping paths keep their previous behaviour.
    assert _python_path_matches_receipt(str(resolved.python_path), resolved) is True
    assert _python_path_matches_receipt(str(tmp_path / "missing-python"), resolved) is False


def test_receipt_python_runtime_error_is_handled_on_every_python_version(tmp_path, monkeypatch):
    """The RuntimeError boundary is covered deterministically, not via host-dependent links.

    Python 3.13+ may stop raising for symlink loops, so inject the exception at
    ``Path.resolve()`` to verify the receipt comparison still degrades safely.
    """
    import dcc_mcp_illustrator.install_verification as verification

    real_path = verification.Path
    loop_name = str(tmp_path / "looping-interpreter")
    resolve_calls = []

    # Do not subclass pathlib.Path: on Python <= 3.11 it is an abstract factory
    # without ``_flavour``, so constructing a direct subclass raises
    # AttributeError before ``resolve()`` can inject the loop error. A plain
    # stub keeps this deterministic across every supported Python version.
    class LoopPath:
        def __init__(self, value, *args, **kwargs):
            self.value = value

        def resolve(self, *args, **kwargs):
            resolve_calls.append(self.value)
            raise RuntimeError(f"Symlink loop from {self.value}")

    def path_factory(value, *args, **kwargs):
        if isinstance(value, str) and os.path.normcase(value) == os.path.normcase(loop_name):
            return LoopPath(value, *args, **kwargs)
        return real_path(value, *args, **kwargs)

    monkeypatch.setattr(verification, "Path", path_factory)

    resolved = resolved_install(tmp_path)
    assert verification._python_path_matches_receipt(loop_name, resolved) is False
    # Prove the injected loop error was actually raised: the False result could
    # otherwise come from an unrelated path mismatch and never cover the boundary.
    assert len(resolve_calls) == 1
    # Unaffected spellings keep their previous behaviour.
    assert verification._python_path_matches_receipt(str(resolved.python_path), resolved) is True


def test_status_reports_partial_for_looping_receipt_python(tmp_path):
    """A symlink-loop receipt path follows the partial safe path, not internal_error."""
    loop = _looping_python_symlink(tmp_path)
    resolved = resolved_install(tmp_path)
    dependencies = healthy_dependencies(BridgeRunner())
    _, install_exit = run_lifecycle(
        InstallRequest("install", as_json=True, yes=True),
        resolved=resolved,
        dependencies=dependencies,
    )
    assert install_exit == EXIT_OK

    receipt = json.loads(resolved.receipt_path.read_text(encoding="utf-8"))
    receipt["python"] = str(loop)
    resolved.receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    report, status_exit = run_lifecycle(
        InstallRequest("status", as_json=True, yes=True),
        resolved=resolved,
        dependencies=healthy_dependencies(BridgeRunner()),
    )

    assert status_exit == EXIT_OK, report
    assert report["installation_state"] == "partial"
    assert report["status"] == "partial"


def test_uninstall_without_a_receipt_never_deletes_partial_files(tmp_path):
    resolved = resolved_install(tmp_path)
    resolved.extension_path.mkdir(parents=True)
    marker = resolved.extension_path / "operator-owned.txt"
    marker.write_text("preserve", encoding="utf-8")

    report, exit_code = run_lifecycle(
        InstallRequest("uninstall", as_json=True, yes=True),
        resolved=resolved,
        dependencies=healthy_dependencies(BridgeRunner()),
    )

    assert exit_code == EXIT_PREFLIGHT
    assert report["installation_state"] == "partial"
    assert report["verify"]["failure_stage"] == "receipt"
    assert marker.read_text(encoding="utf-8") == "preserve"


def test_default_cep_paths_are_user_scoped_on_windows_and_macos(tmp_path):
    windows = default_extension_path(
        platform="win32",
        environ={"APPDATA": str(tmp_path / "Roaming")},
        home=tmp_path,
    )
    macos = default_extension_path(platform="darwin", environ={}, home=tmp_path)

    assert windows == (
        tmp_path / "Roaming" / "Adobe" / "CEP" / "extensions" / "com.adobepy.bridge.illustrator"
    )
    assert macos == (
        tmp_path
        / "Library"
        / "Application Support"
        / "Adobe"
        / "CEP"
        / "extensions"
        / "com.adobepy.bridge.illustrator"
    )
