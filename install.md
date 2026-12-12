# Install DCC Buddy for Illustrator

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dcc-buddy-illustrator-icon-dark.svg">
  <img align="right" src="docs/assets/dcc-buddy-illustrator-icon.svg" width="32" height="32" alt="">
</picture>

This is the canonical installation contract for the Illustrator adapter. The
installer plans first, writes only an adapter-owned CEP extension and receipt,
and reports success only after a real typed Illustrator readiness call.

## Requirements

### Internal prebuilt bridge link

For an Internal workstation image with an approved prebuilt CEP bridge, the
shared CLI can create an idempotent link in the Adobe CEP extension root:

```powershell
$bridgeRoot = 'C:\Path\To\Approved\CepBridge'
dccmcp install --dcc-type illustrator `
  --plugin-source "$bridgeRoot" `
  --adobe-debug-root "$env:APPDATA\Adobe\CEP\extensions" `
  --execute
```

Replace the example path with the approved bridge root; a quoted variable avoids
PowerShell parsing issues with unquoted placeholders. The source must be the
bridge root and contain its manifest. An approved catalog or Internal descriptor
supplies the product, extension type, plugin ID,
and source mapping; the public adapter package does not claim to package a
static `illustrator_cep` source tree. Set `DCC_MCP_PLUGIN_SOURCE` and
`DCC_MCP_ADOBE_DEBUG_ROOT` in stable profiles. A filesystem link is not proof
of a loaded bridge, so restart Illustrator if needed and run
`dccmcp wait-ready --dcc-type illustrator` plus the adapter verification.
The adapter-owned lifecycle below remains canonical for generated bridges,
receipts, upgrades, and uninstall.

- The standalone `dccmcp` CLI, installed from the
  [official CLI release](https://github.com/dcc-mcp/dcc-mcp-cli#install). The
  CLI is a separate product and is not installed by the adapter wheel; its
  installer places `dccmcp` on `PATH`. The adapter ships its own skills and is
  not a marketplace extension, so `marketplace install` does not apply here.
- Python 3.9 or newer for the adapter process.
- `dcc-mcp-core` 0.22.2 or newer. The adapter validates every lifecycle result
  against the canonical Draft 2020-12 Install SOP v1 schema shipped by Core.
- Illustrator 23.0 / CC 2019 or newer.
- The `adobepy` 0.12.0 Windows x64 runtime bundle, accepted only through this
  adapter's audited checksum and package-owned release map. The bundle contains
  the broker executable and built Illustrator CEP bridge. The
  Python wheel alone does not contain that runtime. Other platforms currently
  fail closed until an equally attestable release artifact exists.
- A private `ADOBEPY_TOKEN` set in the environment used by the broker,
  installer, and adapter. Credentials are environment-only and are never
  accepted as a lifecycle CLI argument.

Install the Python package in the exact interpreter that will run the adapter:

```bash
python -m pip install --upgrade dcc-mcp-illustrator
```

## Supported versions and platforms

| Platform | Host integration |
| --- | --- |
| Windows | Supported. Illustrator is discovered under Adobe's Program Files layout; the CEP extension is installed below `%APPDATA%\Adobe\CEP\extensions`. The published `adobepy` install guide currently documents a Windows x64 runtime bundle. |
| macOS | The signed Illustrator application can be discovered in `/Applications`, but lifecycle execution currently fails closed because no checksum-pinned compatible `adobepy` CLI artifact is published for this adapter. |
| Linux | The Python package can be inspected and tested, but Adobe Illustrator and live CEP integration are unavailable. Install and verify fail closed. |

The bridge manifest supports Illustrator host ID `ILST` from version 23.0.
Local unsigned CEP development extensions may require Adobe's user-scoped
`PlayerDebugMode` setting for the matching CSXS runtime. The installer does not
silently weaken that host-wide policy; when the CEP session is absent it emits
one exact machine-executable next step and continues to report
`directly_usable: false`.

## Agent quick path

Set the runtime executable and one private token in the current environment.
Examples:

```powershell
$env:ADOBEPY_CLI = 'C:\Tools\adobepy-0.12.0-windows-x64\bin\adobepy.exe'
$env:ADOBEPY_TOKEN = Read-Host 'Local broker token'
$hostPath = 'C:\Program Files\Adobe\Adobe Illustrator 2025\Support Files\Contents\Windows\Illustrator.exe'
dcc-mcp-illustrator install --json --dry-run --dcc-path $hostPath --python (Get-Command python).Source
dcc-mcp-illustrator install --json --yes --dcc-path $hostPath --python (Get-Command python).Source
```

On macOS, this adapter has no checksum-pinned compatible runtime. When earlier
preflight checks pass but no allowlisted `adobepy` runtime is selected,
`install`, `upgrade`, and `verify` return an acquire failure (exit 20), even
with `--dry-run`. The failure report contains limited plan fields, not an
executable installation plan. An operator-provided path alone does not make a
runtime acceptable.

Planning and `--dry-run` never create the CEP target, staging directory, or
receipt. Applying repeats all safety-sensitive preflight checks. If the bridge
is staged but Illustrator is not connected, the command exits 40 and provides
one `next_steps[]` entry; file copying alone is not reported as installation
success.

## Manual path

The supported manual path still uses the canonical lifecycle so staging,
rollback, secret redaction, and receipts cannot be bypassed:

1. Install the Python wheel into the selected adapter interpreter.
2. Obtain the `adobepy` 0.12.0 Windows x64 release bundle. The executable
   and `package-manifest.json` must match the adapter-owned size and SHA-256
   allowlist; an independently audited source build is not accepted unless it
   matches those exact bytes. Do not scrape an unpinned latest binary.
3. Set `ADOBEPY_CLI`, `ADOBEPY_TOKEN`, and optionally
   `ADOBEPY_BROKER_URL` in the environment.
4. Run the dry-run command and inspect `plan.host`, `plan.python`,
   `plan.bridge`, and `installation_state`.
5. Re-run with `--yes`.
6. Execute the single returned host-enablement step if present, then restart or
   activate Illustrator so the manifest's CEP `StartOn` event can connect.
7. Run `dcc-mcp-illustrator verify --json`.

The installer writes a receipt under its user-scoped adapter state directory
(`%LOCALAPPDATA%\dcc-mcp\illustrator` on Windows and
`~/Library/Application Support/dcc-mcp/illustrator` on macOS). It records exact
typed file, directory, and link ownership; paths; versions; process/runtime
identity; and non-sensitive digests. The secret-bearing `adobepy.config.js` is
hashed but its contents are never copied into JSON, logs, or the receipt.

## Verify

```bash
dcc-mcp-illustrator status --json
dcc-mcp-illustrator verify --json
```

Verification is ordered and fail-closed:

1. validate the receipt, expected CEP path, files, and digests;
2. import this adapter and `adobe.illustrator.Illustrator` in the receipted
   Python interpreter;
3. query the `adobepy` broker health endpoint;
4. require a connected Illustrator CEP session;
5. call the existing typed Illustrator readiness probe, including the real host
   version RPC.

Only all five passing produces `directly_usable: true`. The adapter consumes the
validated `RuntimeIdentityAttestation` returned by adobepy 0.12.0 and preserves
independent host/broker PID, canonical start token, path, version, profile, and
CEP-origin checks. The official CEP layout uses `CSXS/manifest.xml`.

adobepy 0.12.0 supplies the Illustrator CEP bootstrap API, but this adapter's
install transaction does not yet invoke its launch-receipt bootstrap flow.
Installing the bridge alone therefore does not establish verified live readiness;
a missing trusted attestation remains fail-closed. CI exercises the published
SDK against synthetic broker responses and process observations, not a
licensed live Illustrator host. Integrating and validating the bootstrap transaction is
still required before claiming automatic install-to-ready support.

## Upgrade

```bash
python -m pip install --upgrade dcc-mcp-illustrator
dcc-mcp-illustrator upgrade --json --dry-run
dcc-mcp-illustrator upgrade --json --yes
```

Upgrade consumes the existing receipt, stages a complete new CEP tree, and
atomically swaps it. A failed commit restores the previous tree and preserves
the prior receipt. A damaged but valid receipted install is reported as
`repair`; an unreceipted CEP directory is `partial` and is never overwritten.

## Uninstall

```bash
dcc-mcp-illustrator uninstall --json --dry-run
dcc-mcp-illustrator uninstall --json --yes
python -m pip uninstall dcc-mcp-illustrator
```

Uninstall removes only the exact CEP directory bound by a valid receipt. It is
idempotent when that state is already absent. Ambiguous, unreceipted files are
left untouched. A proven Windows file lock returns exit 50 and requires an
Illustrator restart before retrying.

## Troubleshooting

### Exit 10: host, interpreter, policy, or partial state

Inspect the JSON `verify.failure_stage`. Supply the exact Illustrator executable
with `--dcc-path`, the adapter interpreter with `--python`, and repair only a
valid receipted state. Move an unowned CEP directory aside yourself after
confirming its ownership; the installer will not delete it.

### Exit 20: `adobepy` runtime unavailable

The PyPI SDK wheel does not ship the broker/bridge CLI. Point `ADOBEPY_CLI` to an
executable in the accepted release bundle. The executable and its package
manifest must match the adapter-owned allowlist. macOS execution remains
unsupported until an accepted, checksum-pinned runtime is available; supplying
a different executable does not bypass this check.

### Exit 40: broker, CEP session, or typed RPC unavailable

Install a compatible adobepy release covered by the adapter's audited checksum
and package-owned release map that implements the bounded
Illustrator bootstrap and exact runtime identity contract, then execute the
returned bootstrap action and exact verify continuation. A reachable port or a
manually opened UI is insufficient: the exact CEP session, process identity,
module origins, and typed Illustrator RPC must all pass.

### Exit 50: locked files

Close Illustrator and retry the same command. Exit 50 is reserved for a proven
loaded or locked artifact; an ordinary closed host or failed readiness probe
returns exit 40.

### Bootstrap failure

Read `~/.dcc-mcp/illustrator/bootstrap-errors.json`. The rolling diagnostic is
bounded and redacts configured tokens and URL user information. Resolve the
reported stage, then rerun status and verify.

For the underlying runtime bundle and CEP source workflow, see the
[`adobepy` installation guide](https://github.com/dcc-mcp/adobepy/blob/main/install.md).
