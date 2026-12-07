from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_root_install_guide_documents_canonical_lifecycle_and_platform_truth():
    text = (ROOT / "install.md").read_text(encoding="utf-8")

    for heading in (
        "## Requirements",
        "## Supported versions and platforms",
        "## Agent quick path",
        "## Manual path",
        "## Verify",
        "## Upgrade",
        "## Uninstall",
        "## Troubleshooting",
    ):
        assert heading in text
    for verb in ("install", "status", "verify", "upgrade", "uninstall"):
        assert f"dcc-mcp-illustrator {verb}" in text
    assert "Windows" in text
    assert "macOS" in text
    assert "Linux" in text
    assert "ADOBEPY_TOKEN" in text
    assert "dcc-mcp-core` 0.22.2" in text
    assert "launch-receipt bootstrap" in text
    assert "RuntimeIdentityAttestation" in text
    assert "licensed live Illustrator" in text
    assert "--token" not in text
    assert "directly_usable" in text
    assert "CEP" in text
    assert "audited checksum and package-owned release map" in text
    assert "signed adobepy" not in text.lower()
    assert "https://github.com/dcc-mcp/dcc-mcp-cli#install" in text
    assert "not a marketplace extension" in text


def test_readme_routes_installation_to_the_canonical_guide_without_token_argv():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "install.md" in text
    assert "https://github.com/dcc-mcp/dcc-mcp-cli#install" in text
    assert "python -m pip install --upgrade dcc-mcp-illustrator" in text
    assert "dcc-mcp-illustrator install --json --dry-run" in text
    assert "not a marketplace extension" in text
    assert "dccmcp wait-ready --dcc-type illustrator" in text
    assert "dccmcp load-skill illustrator-document --dcc-type illustrator" in text
    assert "marketplace install dcc-mcp-illustrator" not in text
    assert "pip install --upgrade dccmcp" not in text
    assert "--token" not in text
    assert "studio\\artifacts" not in text


def test_readme_enable_flow_keeps_adapter_in_foreground_second_terminal():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Terminal 1" in text
    assert "Terminal 2" in text
    assert "Keep this process running" in text
    assert "second\nterminal" in text
    assert "Do not stop the adapter" in text
    assert "```bash\ndcc-mcp-illustrator\n```" in text
    assert "dccmcp list\ndccmcp wait-ready --dcc-type illustrator\n" in text
    assert "<cep-bridge-root>" not in text


def test_readme_documents_host_enablement_and_identity_prerequisites():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "[install receipt](install.md#manual-path)" in text
    host_pos = text.index("host-enablement")
    identity_pos = text.index("launch-receipt bootstrap")
    start_pos = text.index("Terminal 1")
    wait_pos = text.index("dccmcp wait-ready --dcc-type illustrator")
    assert host_pos < identity_pos < start_pos < wait_pos


def test_readme_loads_skill_only_after_install_and_wait_ready():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    install_pos = text.index("dcc-mcp-illustrator install --json --dry-run")
    assert "```bash\ndcc-mcp-illustrator\n```" in text
    start_pos = text.index("start the adapter")
    list_pos = text.index("dccmcp list\n")
    wait_pos = text.index("dccmcp wait-ready --dcc-type illustrator")
    load_pos = text.index("dccmcp load-skill illustrator-document --dcc-type illustrator")
    assert install_pos < start_pos < list_pos < wait_pos < load_pos


def test_install_guide_uses_quoted_bridge_root_variable():
    text = (ROOT / "install.md").read_text(encoding="utf-8")
    assert "$bridgeRoot = 'C:\\Path\\To\\Approved\\CepBridge'" in text
    assert '--plugin-source "$bridgeRoot"' in text
    assert "<cep-bridge-root>" not in text


def test_wheel_configuration_includes_the_install_guide():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.hatch.build.targets.wheel.force-include]" in text
    assert '"install.md" = "dcc_mcp_illustrator/install.md"' in text
