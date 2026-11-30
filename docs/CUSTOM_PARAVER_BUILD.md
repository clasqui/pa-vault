# Custom Paraver build

The patched GUI, kernel/API, numerical renderer, standard trace tools, and bundled
CFGs are installed together at `build-custom/install/`. They do not replace
`/home/mclasca/Apps/paraver/4.12.0-devel`.

## Launch

From the project root:

```sh
./scripts/paraver-evidence.sh
```

The launcher sets the private runtime library paths, `PARAVER_HOME`, the vault CLI
on `PATH`, and the custom `PARAMEDIR` (unless already explicitly configured).
Optionally set `PEDRI_HOME` to an initialized vault before launching; otherwise
the capture dialogue asks for the vault directory.

**Close any old Paraver instance first**, or disable Paraver's single-instance
preference. The stock single-instance mechanism can otherwise forward the launch
to the old, unpatched process. The build deliberately leaves an existing GUI alone.

In the patched GUI, right-click the timeline or histogram and select
**Run → Save evidence to PEDRI…**. For numerical windows, select the required categorical
table, interval histogram, or single-value interpretation. The initial placeholder
is not a default interpretation and does not save evidence if left unchanged.

To append views, choose **Run → Add views to existing PEDRI evidence…**, confirm the
analysis, and select the existing evidence by title/ID and placement. Its title
and hierarchy are retained. The same numerical interpretation step applies.
See [append capture](EVIDENCE_APPEND.md).

## Incremental rebuild

```sh
./scripts/build-custom-paraver.sh
```

This command was actually exercised successfully after the initial build. It uses
the cached private SDK and installs into the same local prefix. `JOBS` may be `1`
or `2` for the kernel; the GUI is built serially to limit memory consumption.
Configuration, compilation, and installation logs are retained in each component's
`build-custom/` directory. Both kernel and GUI `make installcheck` passed.

The SDK was obtained with `apt-get download` and extracted with `dpkg-deb -x` into
`.deps/paraver/root/`, without system package installation. It includes Boost 1.90,
wxWidgets 3.2.9, and SDL2 runtime dependencies. Exact package versions and SHA-256
hashes are recorded in `build-custom/dependencies.json`. On a clean checkout,
restore/extract that SDK before invoking the rebuild script; the script does not
silently install packages or download libraries.

The rebuild script supplies explicit source includes for upstream out-of-tree
rules, private Boost/kernel rpaths, and local `docs`/`sort/src` resource symlinks.
The GUI configuration uses `--with-wx-prefix` for the relocated SDK and
`--without-boost-system` because Boost.System is header-only in this SDK. The
upstream tutorial downloader was updated from removed Asio `io_service` and
resolver-iterator APIs to `io_context` and resolver results.

## What was verified

- Installed binaries report `wxparaver 4.12.0 Build 20261108` and
  `paraver-kernel 1.0 Build 20261108`.
- The GUI loads the rebuilt API/kernel from this prefix, not the old installation.
  Use the project launcher: its library path is necessary for transitive private
  wx/SDL dependencies even though the main binary also contains rpaths.
- An actual GUI session in an isolated Xvfb display opened the authored transfer
  fixture and displayed Device-to-host `4096` and Host-to-device `2048`.
- The real **Run → Save evidence to PEDRI…** dialogue saved a CFG, a valid PNG, and raw
  numerical CSV into a disposable vault, preserving those labels/values and the
  explicit categorical-table interpretation. This is not merely an object build
  or scripted stand-in dialogue test.
- `tests/verify_custom_paraver_capture.py` read that evidence back, validated the
  PNG and CFG, regenerated it with the custom renderer with `LD_LIBRARY_PATH`
  removed, and checked identical values, unchanged CFG/snapshot, and vault integrity.
- The final release regression run passed **69 tests across seven suites**, with
  optional native wx tests, timeline smoke, real renderer, and original LaceLitho
  input tests enabled; no tests skipped. Real input tests verify their CFGs/traces
  were not modified.

Local verification artifacts:

- `build-custom/verification/capture-result.png`: actual GUI success dialogue.
- `build-custom/verification/capture-verification.json`: read-back/regeneration checks.
- `build-custom/verification/ctest-final.log`: final regression output.
- `build-custom/verification/vault/`: disposable GUI capture, not a user analysis vault.

The test profile disabled single-instance forwarding and used a private `HOME`;
the analyst's running original Paraver was not terminated. The isolated test GUI
and Xvfb server were stopped after testing. The GTK runtime emitted upstream size
request warnings during startup; these did not prevent display or capture.

Numerical regeneration is verified. Automated regeneration of saved PNG snapshots
is still outside the implemented regeneration contract. This GUI smoke test covers
one categorical histogram capture, not every possible synchronized/derived view.
