# Reopen saved evidence in Paraver

## CLI

Open every view of an evidence using its saved CFG and external trace reference:

```sh
./build/pedri --vault /path/to/vault open EVIDENCE_ID
```

Open just one of its views:

```sh
./build/pedri --vault /path/to/vault open EVIDENCE_ID --view VIEW_ID
```

The usual active-analysis scope applies; `--analysis ANALYSIS_ID` selects an
explicit scope without switching the active analysis. The selected view must
belong to that evidence. Notes-only evidence has no configuration to open.

Views sharing a trace are grouped so Paraver loads that trace once, followed by
its CFGs. Different traces retain their own configurations. This opens related
windows; it does not assert a shared physical time origin or create a new
cross-experiment synchronization relationship.

## Website

The evidence inspector offers **Open in Paraver**, and each view offers a
single-view action. Launching uses saved trace/CFG files, not unsaved browser
annotations; it must not discard the current editor contents. The result is a
launch notification, not an evidence-edit response.

Paraver opens on the **machine and graphical session running the web server**.
This loopback application is not a mechanism to launch a program on a different
browser client's computer.

The browser calls a session/Origin-protected POST endpoint. Requests can select
an evidence, optional view, and analysis, but cannot supply an executable,
arbitrary file paths, or shell arguments.

## Choose the executable

The CLI accepts an executable path or command name, not a shell command string:

```sh
./build/pedri open EVIDENCE_ID --paraver /path/to/paraver-launcher
```

Executable selection uses an explicit `--paraver`, then `PEDRI_PARAVER` (falling back to legacy `PA_VAULT_PARAVER`), then
the project's custom launcher when its matching GUI is available, otherwise
`wxparaver` on `PATH`. The project launcher is
`scripts/paraver-evidence.sh`; the original installed Paraver is not replaced.

A web server can pin its own launcher:

```sh
./build/pedri-web --vault /path/to/vault --cli "$PWD/build/pedri" \
  --paraver "$PWD/scripts/paraver-evidence.sh" --port 8765
```

The server and CLI need access to the desired graphical session. A headless
server does not make a desktop appear on the browser client. Existing Paraver
single-instance preferences may forward the request to an already running
instance; this is not proof that a new GUI process will remain running.

## Integrity and process behavior

Every selected trace reference and managed CFG is checked before any GUI launch.
Missing/changed traces fail with guidance to relink explicitly; corrupt or unsafe
CFG paths fail rather than substituting another file. Other views are not
silently opened when a selected view cannot be validated.

Launch uses an argv array, not a shell-interpolated command. The GUI is detached
from the short-lived CLI/HTTP request, with its output redirected to a launch log.
The JSON response identifies the requested views, process, arguments, and log.
It acknowledges dispatch; later trace-loading/rendering errors belong to Paraver
and should be inspected in its UI or launch log.

Verified CFG bytes are copied into a per-launch directory under `launches/` with
`.cfg` filenames, because Paraver's command-line loader uses that suffix. The
large traces are not copied, and their `.pcf`/`.row` sidecars remain beside the
originals. Launch copies/logs persist so asynchronous loading does not race
cleanup. Old launch directories may be removed when no longer needed; doing so
also invalidates any recent-file links to those temporary CFG copies.

Opening does not modify evidence records, revisions, active analysis selection,
or original managed CFG/artifact bytes. Changes made later inside Paraver are
not automatically written back as new evidence.

## Verification

CLI tests use explicitly authored process probes to verify literal arguments,
detachment, diagnostics, validation, and unchanged vault state. Web tests cover
request scoping, launch controls, security boundaries, and retained editor state.
These probes do not count as proof that a GUI opened.

`python3 tests/verify_open_paraver_gui.py` separately exercises the actual matching
custom GUI on a private Xvfb display and HOME. It checks window titles and trace
associations for CLI single-view, HTTP whole-evidence, and HTTP single-view
launches, including interleaved views from different traces and a histogram.
Only test-owned processes are stopped; the analyst's GUI/profile and original
research inputs are untouched. Reports are saved under
`build-custom/open-paraver-verification/`.
