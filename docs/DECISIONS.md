# Decisions

Append-only. Format: `## D<n> — <date> — <title>` / Decision / Reason / Alternatives.

## D1 — 2026-09-23 — Keep legacy untouched
Decision: `legacy/` is read-only reference. Firmware work starts from a verbatim copy in `firmware/src/main.ino`.
Reason: thesis results were produced with this code; need a known-good baseline.

## D2 — 2026-09-23 — PlatformIO replaces Arduino IDE
Decision: build/flash via `pio` CLI (`firmware/platformio.ini`, `upload_protocol = teensy-cli`).
Reason: reproducible, scriptable, pinned library deps, no GUI.
Alternatives: arduino-cli (fine, less dependency pinning).

## D3 — 2026-09-23 — Python package is the API; UI is a client
Decision: all device/gait/experiment logic in `bumpem/`. UI and CLI only call it.
Reason: same code path for UI, headless scripts and tests.

## D4 — 2026-09-23 — UI stack (proposed, not final)
Decision: PySide6 + pyqtgraph.
Reason: real-time force plots at ~100 Hz × 4 channels; native desktop, offline lab PC.
Alternatives: NiceGUI (web, easier layout, weaker real-time plotting).

## D5 — 2026-09-23 — Pin firmware platform and libraries
Decision: `platformio.ini` pins teensy@6.0.0, Adafruit MCP4728@1.0.10, Adafruit BusIO@1.17.4 (versions from the first successful build).
Reason: D2 promised pinned deps; unpinned `lib_deps` would pull whatever is latest.
Note: the versions used for the thesis are unknown (Arduino IDE install on the lab PC). Check there if behavior differs.

## D6 — 2026-09-29 — Firmware v1: generic pulse API, host owns semantics
Decision: new `firmware/src/main.ino` implements protocol v1 (`docs/PROTOCOL.md`): per-channel trapezoid `PULSE` (amplitude relative to baseline, delay/rise/dur/fall), runtime `SET/GET` parameters, `ARM`/`RELEASE`/`ESTOP`/`ABORT`, typed lines, ack per command, firmware force clamp, over-force fault, optional watchdog, non-blocking fixed-rate loop. Angles, gait/PTO, sequences stay on the host.
Reason: one board API usable by any front end; porting to another board only needs the pin/DAC/ADC layer. Terms follow `docs/knowledge/perturbation_definitions.md` (duration = start→end incl. ramps; amplitude relative to baseline).
Defaults reproduce v0 control (gains, kff 7.5, 10 ms, no filter). Deliberate differences from v0: boots DISARMED (send `ARM`); channel D disabled by default; `stop` is recoverable (`ARM`); commands work mid-pulse; one `fastWrite` I²C transaction at 400 kHz instead of four at 100 kHz.
v0 remains buildable from `legacy/` via `firmware/legacy/platformio.ini` (`scripts/flash.sh legacy`) as the reference.
Alternatives: keep v0 letter commands and add parameters (no general API); angle-aware firmware (couples board to geometry).

## D7 — 2026-09-29 — Baseline window and balance recovery
Decision: baseline force/SD = first 3 s of the trial (fixed). Balance recovery is decided by the lab's existing algorithm (gait prediction + whole-body angular momentum), plugged into the host as an external detector; bumpem does not implement its own.
Reason: project lead's choice; the recovery algorithm already exists and is validated in the lab.
Consequence: recovery needs whole-body kinematics (Vicon marker/segment data), not only force plates. `bumpem/vicon.py` must stream markers too. (Deferred by D31: force plates only for now.)
Alternatives: rolling pre-pulse baseline; stride-time placeholder criterion (dropped).

## D8 — 2026-09-29 — Recovery hook and stand-in
Decision: `bumpem/recovery.py` defines `RecoveryDetector` (`start(t)`, `update(t, frame) -> bool`). `Scheduler(recovery=...)` counts foot strikes toward the next perturbation only after `update` returns True; `recovery=None` keeps the MATLAB behavior. Stand-in `FixedWaitRecovery(wait_s)` = fixed time after the perturbation, no default value. Marked `TODO(recovery)` where the lab algorithm goes.
Reason: lets the trial loop and UI be built before the algorithm is integrated (D7).

## D9 — 2026-09-29 — UI is a web page served by a local bumpem server (replaces D4)
Decision: `bumpem serve` runs on the PC the Teensy is plugged into, owns the serial port, and exposes the HTTP/WebSocket API in `docs/API.md`. The UI is a browser page served by it (FastAPI; plain HTML/JS with vendored libraries, no Node build, works offline). Bound to 127.0.0.1 by default.
Reason: same UI on Windows/Linux/macOS; one process owns the port (no v0 port contention); closing the UI does not stop control; MATLAB and future apps use the same API.
Alternatives: PySide6 + pyqtgraph (D4: better real-time plotting, but UI and logic in one process, no API for other apps); NiceGUI (Python-only UI, more version churn).
Open: installer route (`uv` + lockfile proposed), Linux udev rule script, Vicon SDK availability per OS.

## D10 — 2026-09-29 — Server is the product; UI is a separate client in the same repo
Decision: firmware + protocol + `bumpem` package (server) form the product and stay together. The web UI lives in `ui/` and talks to the server only through `docs/API.md`, never by importing `bumpem`. Same repo for now; `ui/` can move to its own repo later without changes.
Reason: firmware, protocol and server change together (CLAUDE.md rule 4); the UI is the replaceable part. Future students can replace the UI or script the server directly. One repo keeps setup simple for a small team.
Alternatives: two repos now (two versions to keep in step, two clones for a new student).

## D11 — 2026-09-29 — Workspace split into BumpemServer and BumpemUI
Decision: the workspace `IBMS_Offenburg/` holds two folders, each shaped as a future repo: `BumpemServer/` (everything that existed: firmware, protocol, `bumpem` package, docs, tests) and `BumpemUI/` (web client). Each has its own README, CLAUDE.md, STATUS.md and DECISIONS.md. The `bumpem/ui/` PySide6 stub, the `ui` extra and the `bumpem-ui` entry point were removed (superseded by D9).
Reason: D10 in folder form; either folder can become its own git repo without moving files.
Contract: `BumpemServer/docs/API.md`. The UI records which API version it targets.

## D12 — 2026-09-29 — Recreate the on-board calibration sketch before flashing
Decision: the unknown load-cell sketch on Teensy 16922250 is recreated from its observed output (pin A1 found by jumper probe; format, 200 ms period and formulas measured) in `firmware/tools/loadcell_check/`, flashable with `scripts/flash.sh loadcell`. The board is flashed only after the project lead accepts the recreation.
Reason: Teensy flash cannot be read back; the project lead wants the sketch kept. A recreation makes flashing v1 reversible.
Alternatives: find the original source (still preferred if it turns up); use a second Teensy for development.

## D13 — 2026-10-01 — Preliminary tests with the drivers' current ESCON configuration
Decision: module C (and other modules) are tested as configured now (module C: Diagnostics passed after the Hall-GND fix). Uploading and comparing each driver's config, and re-running auto-tuning where needed, is deferred to "Before final testing" (`docs/TODO.md`).
Reason: project lead's choice; the configuration is either module-specific tuning or the untuned Stanford reference, both workable for low-force preliminary tests.
Alternatives: check/auto-tune every driver first.

## D14 — 2026-10-02 — Git holds only the code and docs in use
Decision: the repo tracks code (`bumpem/`, `firmware/src`, `firmware/platformio.ini`), tests, `scripts/`, `.md` docs, ESCON `.edc` files and one diagram, `docs/diagrams/cabling-4-modules.png` (4 modules, same cabling per module). Thesis, reference PDFs, photos, `legacy/`, `firmware/legacy/`, `firmware/tools/` and diagram sources/exports stay on disk, listed in `.gitignore`. History squashed to one commit before the first push so the PDFs (≈ 30 MB) never reach the remote.
Reason: project lead's choice: upload only what is used.
Consequence: `legacy/` (MATLAB/v0 reference for rule 5) and the thesis must be shared separately with anyone who needs them.

## D15 — 2026-10-02 — Carrier board: 2-layer PCB, generated from a netlist
Decision: replace the breadboard with `hardware/carrier/`: Teensy 4.1 and MCP4728 on female headers, one 5-way terminal per module (pin order EN, SP+, SP−, GND, F), protection on each force input (1 kΩ series, 1 MΩ pull-down, BAT85 to 3.3 V). 2 layers, through-hole, ordered from a PCB maker; the makerspace helps with ordering and soldering. KiCad files are generated (`netlist.py` → `gen_schematic.py`, `gen_carrier.py`) and checked by `build.sh` (ERC, DRC, schematic parity).
Reason: per-module terminals force the enable, setpoint and force wires to cross; single-sided would need ~10 wire jumpers. Sockets keep Teensy and DAC replaceable. Protection values keep the calibrated 0–3.3 V signal (99.9 %) and make an unplugged input read 0 N.
Alternatives: single-sided milled board with jumpers; perfboard; direct force connection without protection.
Update 2026-10-05 (b): module connectors changed to pluggable Phoenix MSTB 2,5 (board header MSTB 2,5/5-GF-5,08 1776537, cable plug MSTB 2,5/5-STF-5,08 1778014, both with screw flanges; optional coding CP-MSTB 1734634) so a module cable pops in and locks instead of 5 screws per module. Flanges make each header 35.7 mm wide → board 154 × 96 mm. Pin order unchanged (1 EN … 5 F), now left to right.
Update 2026-10-05: makerspace review → all corners 45° (no 90° bends), ground fill 0.5 mm from other copper (no solder mask there), separate top/bottom PDFs. Their process has no solder mask / silkscreen; plating of holes and vias still to confirm.
Update 2026-10-02 (b): module D confirmed back; board label updated.
Update 2026-10-02: force tracks rerouted under the Teensy and past its end (were 0.37 mm from unused socket pins; now ≥ 1.39 mm from any other pad); all other gaps ≥ 0.74 mm. Module D treated as active (repaired before ordering); its direction stays unlabelled until confirmed.

## D16 — 2026-10-02 — Perturbation angle: Vicon axes, vector split over neighbouring cables
Decision: the API takes a pull direction in Vicon axes seen from above (0 front, +90 left, −90 right, 180 back; normalised to (−180, 180]) and a resultant amplitude above baseline. Modules sit at A +90, B 0, C −90, D 180 (D back confirmed by the project lead). Between two neighbouring modules the amplitude is split as a vector (cos / sin of the angle past the first); on a module's axis that module alone pulls. A module is usable when its channel is on (`ch_X = 1`); other angles are refused (422). Implemented in `bumpem/geometry.py`, used by `POST /api/v1/perturbation` and `bumpem perturb`.
Reason: project lead's choice of convention (Vicon axes); the split reproduces the legacy diagonals (`legacy/Arduino_Script.ino:82`, force × 1/√2 per cable).
Assumptions: horizontal cables at right angles, attached at one point. With B missing, baseline tension leaves a constant pull of `baseline_n` towards D.
Alternatives: clockwise 0–360 convention (the lab's verbal description of the setup); per-module amplitudes only (already available as `POST /pulse`).

## D17 — 2026-10-05 — The server serves the browser UI; websockets is a server dependency
Decision: `bumpem serve` mounts `../BumpemUI/web` at `/ui/` (`--ui PATH`), `/` redirects there (BumpemUI U2). The `server` extra now includes `websockets`: plain uvicorn rejects WebSocket requests (404, "No supported WebSocket library"), so `/api/v1/stream` never worked outside the test client.
Reason: one URL, no CORS; the live stream is required by the UI.
Consequence: reinstall the extras once: `pip install -e ".[server,dev]"`.

## D18 — 2026-10-05 — The server sets the channels to the mounted modules at connect
Decision: `bumpem serve --modules ACD` (default `ACD`) switches ch_A..ch_D at connect: listed modules on, others off (only while DISARMED). `--modules ""` keeps the firmware defaults (A, B, C on, D off).
Reason: the firmware's power-up defaults date from when D was out of service; on the real board the UI showed the front (B, not installed) reachable and the back (D, installed) refused, so a back pull reached only A. Fixing it in the server needs no re-flash and is one option to change when B is mounted.
Alternatives: change the firmware defaults (PROTOCOL.md + re-flash); tick channels in the UI after every power-up.

## D19 — 2026-10-05 — Testing and production modes
Decision: `bumpem serve --testing` / `--production` (default). Testing: `POST /api/v1/test/pull` does one open-loop pull on one module (save params → gains 0, kff 2, baseline 0, cap = force, arm_ms 0, only that module → ARM → PULSE → RELEASE 0 → restore params); arm / pulse / perturbation refused. Production: the full UI (arm with force feedback, perturbations); test pulls refused. Error code `wrong_mode` (409). UI: `/ui/testing.html` vs `/ui/`.
Reason: the project lead wants a plain "does each motor react?" check without arming or constant tension, separate from the arming / feedback workflow; mixing both on one page caused confusion.
Alternatives: one page with a test card (tried, confusing); CLI only.

## D20 — 2026-10-12 — Saved settings, applied at connect
Decision: one JSON file (`bumpem serve --settings`, default `BumpemServer/settings.json`, not in git) holds the board parameters; `POST /api/v1/settings` stores the board's current values, and the server writes the file to the board at every connect, only while DISARMED or ESTOP (else when it next disarms). Not stored: `ch_*` (owned by `--modules`), `wd_ms`, `loop_ms`, `tel_div`.
Reason: parameters live in the Teensy's RAM; every replug silently brought back kff 7.5, baseline 5 N and zero offsets 0 (closed loop then holds ~15 N instead of the 2 N asked).
Alternatives: store in the Teensy's EEPROM (firmware + PROTOCOL change, re-flash); CLI flags per parameter; the UI re-sends values (every client would need it).

## D21 — 2026-10-12 — Recording on the server
Decision: `POST /api/v1/log/start|stop` writes full-rate telemetry (`force_<ts>[_label].csv`, header of `bumpem/datalog.py`) and an events file (board events + one `CMD` row per pulse the server sent, as JSON) to `--log-dir` (default `BumpemServer/Logs/`, not in git).
Reason: closed-loop tests need target vs measured at the board rate; the stream is thinned to 30 Hz for display, and the server already sees every line.
Alternatives: log in the UI (browser, thinned data); always-on logging (fills the disk, no labels); a separate logger program (cannot share the serial port).
---

## D22 — 2026-10-19 — Access control: the server stays on this computer, no authentication
Decision: the server runs on the computer the operator sits at (setup 1: Teensy on USB, Vicon over Ethernet, browser on the same PC) or on the Vicon PC itself (setup 3). It listens on 127.0.0.1 only; `bumpem serve` refuses a non-loopback `--host` unless `--allow-network` is given. No login or token.
Reason: the project lead wants no unauthorized connections; with the browser on the same computer nothing else needs to connect, so the OS login is the access control and STOP stays reachable without credentials. The Vicon network still has to reach the server's computer (DataStream is Ethernet), so binding to loopback is what keeps the lab network out.
Alternatives: a separate operator laptop over a direct Ethernet cable with a token, one controlling client, STOP open to all (setup 2: API change, kept for later if the operator cannot sit at the server); USB networking between two PCs (same as Ethernet, fiddlier); TLS (pointless without network access).

## D23 — 2026-10-26 — Carrier board force inputs: 1 MΩ pull-up in D1–D4, R5–R8 empty
Decision: as built, each force input has R1–R4 1 kΩ in series, 1 MΩ from the input to 3.3 V in the D1–D4 places (fitted instead of the BAT85 by mistake, kept on purpose) and nothing in R5–R8 (1 MΩ pull-down; ground holes not drilled). Do not fit R5–R8 or swap D1–D4 to BAT85 without revisiting this.
Reason: with an amplifier connected the pull-up costs ≤ 3 mV (≤ 0.2 N near 0 N, removed by Zero sensors). A force cable that comes loose reads ≈ 200 N: the controller drives that motor to 0 A (kp_track 0.24 × (5 − 200) + feed-forward 4.7 < 0) and the over-force check (≥ fault_n 195 N for 20 ms, `main.ino`) trips FAULT and aborts the pulse. With the designed pull-down a loose cable reads 0 N and the controller keeps pulling (~6 A at baseline 5 N); with both fitted it reads ≈ 100 N and trips nothing.
Alternatives: design as drawn (pull-down + BAT85 clamp: over-voltage protection if an IAA100 were set to 0–10 V, but unsafe on a loose cable); BAT85 only (protection, input floats when unplugged). The IAA100s are trimmed to 0–3.3 V (`docs/knowledge/calibration.md`), so the clamp would not act in normal use.

## D24 — 2026-10-26 — Carrier board for the makerspace mill: single-sided, wire links, force pull-up to the enable line
Decision: second carrier layout `hardware/carrier/milled/` for the HS Offenburg PCB mill (no plating, no solder mask): all copper on the bottom, no ground fill, unused socket pins as bare holes, 7 wire links (W1–W7) instead of vias, 1 kΩ resistors used as bridges. Force input: 1 kΩ series, 1 MΩ from the plug-side force pin to the same module's enable line. v1 (`hardware/carrier/`) stays the design for a professional maker (Aisler / JLCPCB).
Reason: the v1 board milled there needed top-side joints under the sockets, hand-made vias and an SCL wire, and its 0.5 mm ground-fill gaps let solder short VIN to ground. A 1 MΩ to 3.3 V on each input (D23) would need a 3.3 V rail across the single layer (more links); tied to the enable line it keeps D23's behaviour where it matters (armed: loose cable → ≈ 200 N → FAULT) and reads 0 N when disarmed.
Alternatives: order v1 from a professional maker (best, ~€25–45, 5–10 days); greedy auto-routing of the single layer (7–17 links, nets boxed in); keep D23's 3.3 V pull-up (≈ 3 more links).

## D25 — 2026-10-27 — Sensor gain range 0.5–3 (firmware 1.0.1)
Decision: `gain_A`..`gain_D` accept 0.5–3 (was 0.5–2), in firmware, PROTOCOL.md and the simulator. Firmware version 1.0.1.
Reason: module B now has a 200 kg load cell on an IAA100 set up for the 100 kg cells. 12 kg check (B zeroed, 0.4 N empty): 56.0 N for 117.7 N → `gain_B` 2.12 needed; the IAA100 SPAN trim is at its end stop (≈ 112 N with `gain_B` 2).
Alternatives: `gain_B` 2 (B reads ≈ 5 % low; with force feedback B pulls ≈ 5 % above the command); change the IAA100 coarse gain switches (switch table not in the repo).

## D26 — 2026-10-27 — Test pull limit 150 N (was 30 N)
Decision: `POST /test/pull` accepts `force_n` up to 150 N; testing page input up to 150.
Reason: 2026-10-27 the modules gave weak or no pulls on the dummy and the user needs larger open-loop pulls to compare (30 vs 50+ N) while finding the cause. Open loop (`kff` 2, `i_full` 30): DAC full scale at ≈ 120 N, so 150 N is a full-current pull; `fmax_n` = `force_n`, the fault cut-out stays as set.
Alternatives: keep 30 N and test larger pulls in production mode (open-loop settings by hand).

## D27 — 2026-10-30 — Recording downloadable through the API
Decision: `GET /api/v1/log/file?kind=force|events` returns the last finished recording's CSV as a download; new error code `not_found` (404). The production page becomes the lab's test UI (BumpemUI U6): Record → Stop downloads the force CSV.
Reason: after the 2026-10-29 lab meeting the user wants pulls by force + angle with the force recording exported as CSV at Stop; the browser can only get the file through the API (and the server PC may not be the one with the browser).
Alternatives: build the CSV in the browser from the stream (30 Hz, not the full board rate); open the Logs folder by hand.

## D28 — 2026-11-02 — Offline Windows bundle: per-user Python 3.12 + venv, repos as source
Decision: `scripts/build_bundle.sh` makes a folder/zip for the Vicon PC: python.org 3.12.10 installer run per-user (no admin), a venv inside the bundle, packages from win_amd64 wheels pinned to the versions tested on the Mac, both repos as plain source (`git archive HEAD`); the server runs as `python -m bumpem.cli serve` from `BumpemServer/` (no install of `bumpem`, so the defaults for `settings.json`, `Logs/` and `../BumpemUI/web` resolve as on the Mac). Teensy is never flashed from that PC.
Reason: the Vicon network has no internet and the PCs are locked down (TODO "Offline install"); the project lead approved starting tests there (user, 2026-11-02).
Alternatives: PyInstaller exe (larger, AV false positives under ESET); conda (bigger, needs its own installer); installing `bumpem` as a wheel (paths would point into site-packages).

## D29 — 2026-11-02 — Bundle: optional conda env via Miniforge (not Anaconda)
Decision: the bundle also carries Miniforge3 25.11.0-1 (Windows x64, checksum checked at build) and `1_install_conda.bat`: per-user install, conda env `BumpemHome` created offline with Python 3.12 (fallback: clone base), packages from the same wheels. The launchers use `venv\` if present, else that env. 25.11.0-1 is the last Miniforge whose base is Python 3.12; the wheels are cp312.
Reason: the user wants the same conda env as on the Mac. Miniforge uses conda-forge only; Anaconda's default channel needs a paid licence for organisations over 200 people.
Alternatives: Anaconda/Miniconda (licence); a newer Miniforge (Python 3.13+: wheels for that version needed); only venv (kept as option a).

## D30 — 2026-11-02 — Bundle conda option: Miniconda (Anaconda) instead of Miniforge (replaces D29's installer)
Decision: `1_install_conda.bat` installs Miniconda3-py312_26.9.4-0 (Windows x64, checksum from repo.anaconda.com checked at build). Before installing, the script shows Anaconda's Terms of Service link and the user must answer Y; only then it installs silently and sets `CONDA_PLUGINS_AUTO_ACCEPT_TOS=yes` for that run. Env creation as in D29.
Reason: the user wants Anaconda's conda; IBMS is its own organisation with 6 employees (user, 2026-11-02), under Anaconda's 200-employee free limit. The user accepts the terms, not the script.
Alternatives: keep Miniforge (no terms, same conda); full Anaconda installer (~1 GB, not needed).

## D31 — 2026-11-02 — Vicon: force plates only, no marker data (for now)
Decision: the host reads only the GRAIL belts' force plates from Vicon DataStream over Ethernet (`EnableDeviceData`; no marker or segment data). `scripts/vicon_probe.py` and the planned `bumpem/vicon.py` enable device data only. Marker streaming (D7's recovery input) is deferred until the recovery algorithm is integrated.
Reason: the user needs only the force data for now (2026-11-02); it is what the previous student used (manual §6.2: LAN cable to the Nexus PC, DataStream SDK, vertical GRF; `legacy/MATLAB_script.m:39,75-82`). Less data per frame, and markers need not be labelled live in Nexus.
Alternatives: stream markers too (D7, needed later for recovery); read the plates from D-Flow instead of Vicon (no SDK or interface known).

## D32 — 2026-11-02 — Vicon force plates in the server: live plot, recording while armed
Decision: the server reads the force plates itself (`bumpem/vicon.py`: `ViconReader` over DataStream, `SimReader` for `sim`), connected at startup with `bumpem serve --vicon HOST:PORT` or from the UI (`POST /vicon/connect`). Each frame's mean Fz per plate goes on the WebSocket stream (`vicon`, thinned like telemetry); every subsample is written to `vicon_<stamp>.csv` **while the board is armed** (any state but DISARMED / ESTOP), started and stopped by the server from the board's telemetry, no button. Each row carries the latest board time (`board_ms`) to line up with `force_*.csv`. Files never overwrite each other (`_2` suffix within one second).
Reason: user (2026-11-02): live ground-force graph under the rope-force graph; record Vicon from Arm until stopped. Recording in the server (not the browser) keeps the full 1000 Hz rate and works with the tab closed.
Alternatives: a Record button for Vicon (forgettable at the start of a trial); recording in the browser (thinned, lost on reload); Vicon in a separate process (second clock, harder to align).

## D33 — 2026-11-02 — One Record for board + Vicon; settings in every recording (replaces D32's automatic recording)
Decision: Vicon is no longer recorded automatically while armed. `POST /log/start` records the board (force + events) and, when Vicon is connected (or connects during the recording), `vicon_<same stem>.csv`; `POST /log/stop` ends all. `GET /log` adds `vicon_file`, `vicon_rows`; `/log/file?kind=vicon`; `GET /vicon/file` removed. The events file starts with a `PARAMS` row (all board parameters as JSON). Release / STOP do not stop a recording.
Reason: user (2026-11-02): one Record button next to Arm, enabled once armed, Stop rec ends it. Same stem = files of one trial belong together. The settings row makes every recording analysable on its own (gains, baseline, gains/offsets per sensor), needed for the force-accuracy issues reported the same day.
Alternatives: keep automatic Vicon recording beside the button (two rules for one trial); stop at Release (loses the release in the data).

## D34 — 2026-11-02 — Closed loop with kff 2 (feedforward ≈ 1 N per N), not 7.5
Decision: run perturbations with `kff` = 2 (set in the UI's Board settings, saved to `settings.json`); gains `kp`/`kd` unchanged for now. Firmware default stays 7.5 (v0 value, no re-flash). Further accuracy by raising `kp_pulse` stepwise (Stanford procedure, `knowledge/controller.md` §5), only on the bench, with recordings.
Reason: with the ESCON scaling confirmed on A and B (0–10 V = 0–30 A → 9.9 A at the DAC's 3.3 V, `knowledge/control.md`) and the motor's 0.231 Nm/A, the feedforward alone pulls **≈ 0.5 · kff × target** (`docs/tests/open-loop-test-module-C.md`): 7.5 → 3.75×, 2 → 1×. The feedback is weak in comparison (kp 0.24 = 0.08 A real ≈ 1 N per N of error). With a tense rope that cannot move (opposite rope tight), nothing absorbs the excess: steady force ≈ (3.75·F + 0.96·F)/1.96 ≈ 2.4 × F, so a 20 N pull reads ~40–48 N; with a moving rope, friction and the derivative term hide part of it. Same at Arm: baseline 4 N → ≈ 9 N. Matches the user's report (2026-11-02) and the 4 N hold of 2026-10-27 (A 3.1, B 4.7, C 3.3, D 5.6 N). Lowering kff lowers the current: the safe direction. Open loop with kff 2 was measured ≈ 1:1 before friction (C: 22 N → 15–16 N).
Alternatives: correct the scaling in firmware terms (`i_full` 9.9, `kt` 0.231, `kff` 1: same feedforward, but kp/kd then act 3× stronger: retune first); integral term (firmware change, later if a steady error remains); per-tower kff (if D still reads high: check D's ESCON scaling, upload only).

## D35 — 2026-11-02 — Updates without reinstalling: update package + update.bat
Decision: `scripts/build_bundle.sh --update` builds `../bumpemInstallation/BumpemUpdate_<date_time>/` + `.zip` (both repos at HEAD, wheels, launchers, guide, `VERSION.txt`; no installers, no settings). On the lab PC the user unzips it and runs its `update.bat`: finds the installation (`%USERPROFILE%\BumpemLab`, then `C:\Users\operator\BumpemLab` = the Vicon PC, else asks), refuses while port 8000 is in use, shows installed vs new `VERSION.txt`, asks Y/N, moves the old `BumpemServer`/`BumpemUI` to `backup\<date_time>\`, copies the new code, puts back `settings.json`, `force_logger_cal.json`, `Logs\` (moved), copies launchers and wheels, `pip install` from the wheels (only changes), import check. A failed copy restores the old folders. Full bundles also carry `VERSION.txt` and `update.bat`.
Reason: user (2026-11-02): updating should not mean reinstalling; the lab PC's own settings (e.g. kff 2, D34) and recordings must survive. Running from the new folder means the script never overwrites itself while cmd reads it.
Alternatives: reinstall each time (loses settings unless copied by hand; the Mac's settings.json in the full bundle overwrote the lab's); git on the lab PC (offline, no git installed); an update.bat living in the install folder that pulls a zip (it would replace itself while running).

## D36 — 2026-11-02 — Vicon SDK shipped as a wheel in the bundle (no SDK installer on the lab PCs)
Decision: `scripts/vicon_wheel.sh <SDK Win64 zip>` takes `Win64/Python/vicon_dssdk` out of Vicon's DataStream SDK 1.13.0 `.msi` (msiextract, nothing run), removes `install_requires=['enum34']` and builds `vendor/vicon_dssdk-1.13.0-py3-none-any.whl` (not in git). `build_bundle.sh` copies it into `wheels\`; `1_install.bat`, `1_install_conda.bat` and `update.bat` install it with `--no-deps` and check `from vicon_dssdk import ViconDataStream` (a failed load only warns). `install_vicon_python.bat` stays as fallback (now `--no-deps`, accepts the Python folder or the package folder).
Reason: the lab PCs have no Python/.NET SDK client (only D-Flow's `ViconDataStreamSDK_CPP.dll`); the SDK installer may need the administrator; Vicon's licence for the Python package is MIT (redistribution allowed, licence in the wheel). `_CoreClient3.pyd` links `python3.dll` (stable ABI): works with Python 3.12. enum34 is a Python 2 backport that shadows the standard `enum` on Python 3. Needs the Visual C++ 2015+ runtime (`MSVCP140.dll`), which Nexus/D-Flow PCs normally have.
Alternatives: run the SDK installer on the lab PC (admin, ESET); the student's route (.NET DLL from MATLAB: not on the lab PCs); `pyvicon-datastream` (source only, needs a compiler, Windows untested, no force plates documented).
SDK facts checked in its ViconDataStream.py: `GetFrame()` returns False on NoFrame (raises on other errors) → reader/probe fixed; force plate device outputs are plate-local, Z up, forces on the plate (standing reads negative Fz).

## D37 — 2026-11-02 — Force plates through Vicon's force-plate API, wait for device data
Decision: `ViconReader` reads `GetForcePlates()` IDs and `GetGlobalForceVector(id)` (Fz = 3rd component, every subsample), like `legacy/MATLAB_script.m:75-82`, instead of device outputs; after `EnableDeviceData` it keeps fetching frames (up to the 5 s timeout) until plates appear. Names: Nexus force-plate device names when they match the IDs one to one, else `Plate <id>`.
Reason: `vicon_check` on the D-Flow PC (2026-11-02): SDK 1.13 connects to Nexus 2.8.1 at 192.168.1.60:801 (100 Hz), but the device list was empty on the first frame (data arrive a few frames after enabling). Global axes = the lab axes our angles use; same numbers as the student's script.
Alternatives: device outputs (plate-local axes, names of outputs vary per plate type).

## D38 — 2026-11-02 — Vicon SDK in its own process
Decision: `ViconReader` starts a separate Python process (`multiprocessing`, spawn) that holds the SDK connection (`_SdkSession`) and sends `("ready", plates, rate)` / `("frame", n, subs)` / `("end", text)` over a pipe; a thread in the server receives them. Closing sends "stop", then joins / terminates. The reader's process exits with the server (daemon).
Reason: user (2026-11-02): with Vicon and the board connected, board commands time out. Vicon's `_CoreClient3.pyd` never releases Python's GIL (no `PyEval_SaveThread` import): its `GetFrame` waits for the next frame holding it, so the server's serial reader and request threads stall. Measured on the Mac with a fake SDK that waits 10 ms per frame holding the GIL (`tests/fake_vicon_sdk.py`, host "gil"): longest pause seen by a 1 ms-sleep thread 14–15 ms with the SDK in-process, 1.5–1.8 ms with it in its own process (≈ without Vicon).
Alternatives: ClientPull with short calls (still holds the GIL per call, can drop frames); a separate Vicon program writing to a file/socket (another window to start).

## D39 — 2026-11-02 — Display telemetry: median of the samples between messages; recordings stay raw
Decision: the WebSocket thins telemetry to `telemetry_hz` by sending, per channel, the median of the board samples since the previous message (`_MedianThin`) instead of dropping samples. The UI asks for 20 Hz → median of 5 samples (50 ms at 100 Hz). Recordings are unchanged: every sample, raw. The firmware's `filter_hz` stays 0.
Reason: user (2026-11-02): rope force signal very noisy with spikes. The noise is in the raw single ADC read per 10 ms loop; dropping samples for display kept spikes at full height. A median removes single-sample spikes without touching control or data. `filter_hz` also filters the controller's input (adds lag to perturbations): bench decision with recordings, not a display fix.
Alternatives: firmware oversampling (several ADC reads per loop, median/mean: cleaner for control too; needs PROTOCOL.md, re-flash); `filter_hz` > 0; smoothing only in the browser (would work on already-dropped samples).

## D40 — 2026-11-02 — Plate force shown and recorded as ground reaction force (positive up)
Decision: `_SdkSession` negates the Z of `GetGlobalForceVector`, so the stream (`vicon.fz`), the plot and `vicon_*.csv` (`Fz_<plate>`) carry the vertical ground reaction force, positive up. The simulator already did. `vicon_check` / `vicon_probe` still print Vicon's raw numbers (diagnostics).
Reason: user (2026-11-02): treadmill forces appear negative. Vicon gives the force on the plate (down); gait analysis and the 250 N step threshold of the legacy script use the upward reaction.
Alternatives: flip only in the plot (CSV would disagree with the screen).
## D41 — 2026-11-03 — Saved settings re-sent when the board restarts; clients warn on a mismatch
Decision: the server watches the board's uptime (`t_ms` in telemetry); a jump back by more than 1 s while connected = board restart. It then re-sends channels (`--modules`), its `wd_ms` and the saved settings (as at connect; waits for DISARMED if needed), and sends the stream event `RESTART` with how it went (also written to a running recording's events file). The UI shows a warning line under the header whenever the board's parameters differ from the saved file, or when no file is saved (BumpemUI U10).
Reason: the perturbation test of 2026-11-03 (`tests/force_20261103_112027.csv`) ran on firmware defaults (kff 7.5, baseline 5 N; kff back-calculated from the DAC) instead of kff 2 (D34): pulls 1.7–1.9 × the target, opposite rope up to 58 N. Settings were written only at Connect; a Teensy reset that keeps the USB link went unnoticed before (2026-10-27). Nothing on the page showed which values the board ran.
Alternatives: block Arm on a mismatch (also blocks deliberate unsaved tuning); store parameters in the Teensy's EEPROM (firmware change, re-flash; still no visible check).

## D42 — 2026-11-03 — Sensor gains from hung weights: calibrate page → CSV → apply_calibration.bat
Decision: BumpemUI `calibrate.html` (U11) records, per sensor, a tara and several known weights as 2 s means of the **raw** reading (telemetry with the board's gain/offset taken out, so its current settings don't matter) and downloads `calibration_<stamp>.csv` (`time,sensor,kind,mass_kg,expected_n,raw_mean_n,raw_sd_n,samples,clipped_pct,tare_n,net_n,board_gain,board_offset,f_full,g,fw,port`, g = 9.81). `scripts/apply_calibration.py` (`apply_calibration.bat`, double-click on the lab PC, newest CSV in BumpemLab or Downloads) fits gain = slope of expected force over raw (with intercept when ≥ 2 weights; else through the tara), writes `gain_X` into settings.json (backup `.bak`), scales an existing `offset_X` by new/old gain, refuses gains outside the firmware's 0.5–3, and writes a report. No API change (page uses `/params`, the stream at full rate, connect, estop).
Reason: user (2026-11-03): pull strength depends on accurate sensors; B's 200 kg cell (1.0 mV/V) vs 100 kg (1.6 mV/V) suggests gain ≈ 3.2, not the 2.12 in use. Offsets are re-zeroed in the lab (Zero sensors) since they depend on the rope setup; the slope does not. Fit with intercept: the 0 N floor of the ADC biases a tara at rest (seen on B and C, 2026-11-03), not the slope.
Alternatives: server endpoint that writes the CSV (API change, no gain); fit in the page and PATCH gains directly (no record, lab PC not where the weights are hung).
Open: if B needs > 3, the firmware range (PROTOCOL.md first, re-flash) or the IAA100 trim must change.

## D43 — 2026-11-03 — Calibration fit through the tara; full-scale points left out (amends D42)
Decision: gain = least-squares slope through the tara (Σ E·net / Σ net², net = raw − tara) instead of a free fit with intercept; points with raw ≥ 99.5 % of `f_full` are left out (script) / refused (page).
Reason: first calibration (2026-11-03, `~/Downloads/calibration_20261103_1413.csv`, 12/16/32 kg): with only 12 and 16 kg below full scale, the free fit gave D an intercept of −5.5 N and A a slope of 0.97 against point ratios 1.005–1.023. Every 32 kg point on A, C, D read exactly 200.00 N, sd 0 = ADC full scale (`f_full` 200 at gain 1): a 100 kg cell reads at most ~20 kg. The tara's 0 N clipping (B 20 %, C 35 % of samples) biases it by tenths of a N: negligible against 57–165 N.
Alternatives: keep the free fit and ask for widely spread weights (the lab's set is 12/16/32 kg).

## D44 — 2026-11-05 — Study runner on the server: gait pattern, blocks, perturbation at a gait phase (replaces the planned trials)
Decision: `bumpem/study.py` + `/api/v1/study` (API.md "Study"). The UI loads a protocol (subject + blocks, BumpemUI `protocol.html`) once Vicon is connected. Foot strikes are detected **per belt** (`gait.py`, one detector per plate, 250 N). **Record gait pattern** collects foot strikes for `duration_s` (default 20 s) → stride time per side (median-filtered: 0.5–1.5 × median, ≥ 5 strides per side). **Start** runs the current block: steps = valid foot strikes of either foot; a perturbation is due after `interval_min…max` steps (random, new draw each time) or at the listed step numbers (predefined), then sent at the next foot strike of `trigger_side` with board delay = `gait_phase_pct` × that side's stride time; amplitude = % body weight × mass × g; several directions are taken in turn, shuffled. Start needs the board ARMED, a gait pattern at the block's speed, every direction reachable and within `fmax_n − baseline_n`. The block stops (resumable) when the board leaves ARMED, Vicon is lost or a pulse is refused. After the last perturbation: `block_done` (operator starts the next block; a new speed needs a new gait pattern), then `finished`. Events file: `STUDY`, `FS`, `PERT` rows. Server 0.6.0.
Reason: user (2026-11-05): study page with Arm (records), Record gait pattern (heel strikes from the plate forces), Start the study block by block, block n of N.
Alternatives: the planned `/trials` schema (one perturbation list, no subject, PTO only in ms or % stance); gait phase from a fixed stride time (wrong when the speed changes); running the schedule in the browser (timing through the UI, stops when the tab closes).
Open: not yet validated on recorded lab data (CLAUDE.md rule 5: per-belt detection with the MATLAB logic, threshold for walking); plates → server → board latency not corrected (TODO: board ↔ Vicon timing); which plate is the left belt (default: names, else the first).

## D45 — 2026-11-05 — Study contacts as the lab's SLAP script, thresholds from the plate noise, Vicon frame clock (amends D44)
Decision: the study detects contacts per plate with `gait.ContactDetector`, a port of `scripts/Pertubation_analog/AAPertAnalogTrig_SLAP.m` (hysteresis: touch-down above `td_n`, foot-off below `fo_n`; first touch-down only after the force was below `td_n`), checked on every sample (the script returned after the first event of each 100 ms DAQ block). Defaults are the script's 100 / 25 N; the gait pattern lowers them per plate to the swing noise (`fit_thresholds`: swing = foot-off → next touch-down, 30 ms from each edge; td = mean + max(6 sd, 20 N), fo = mean + max(3 sd, 10 N), never above 100 / 25 N), kept only if they find the same touch-downs as 100 / 25 N (± 1), else 100 / 25 N with a message. The gait pattern gives stride (touch-down → touch-down, 0.5–1.5 × median: the script's filter, both bounds; the script's second line overwrote the first) and stance (touch-down → foot-off) per side. New block field `gait_phase_of` `stance` (default, as the script's 60 % of contact) | `cycle`. Delay = phase − age of the touch-down sample − `latency_ms` (Start body, default 0); below 0 → + one stride: the same phase of the side's next contact (the script waited stride − 0.40 s + 60 % contact for the same reason). Plate samples are timed on Vicon's frame clock ((frame + subsample / n) / rate, steady 1 ms at 1000 Hz) instead of their arrival time on the PC; `gait.rate_hz` reports the plate rate. Events file gains `FO` rows and `next_contact` in `PERT`.
Reason: user (2026-11-05): gait detection as the lab's SLAP script; plate rate as close to 1000 Hz and as steady as possible; force threshold as small as possible but stable. The legacy 250 N single threshold (D44) found contacts ~13 ms late and had no foot-off hysteresis.
Alternatives: fixed low thresholds (a noisy plate gives false steps); thresholds from standing still (swing noise while running includes belt vibration); processing in 100 ms blocks like the DAQ script (adds up to 100 ms of delay: each 10 ms Vicon frame is processed as it comes).
Open: validate on a recorded lab file (CLAUDE.md rule 5): thresholds, stance, stride against the SLAP script's output; measure `latency_ms`.

## D46 — 2026-11-05 — Study status says which block Start runs; protocol readable from the server
Decision: study status adds `next_block`, `next_speed_ms`, `gait_ok` (a gait pattern exists at that speed); `GET /api/v1/study/protocol` returns the loaded protocol. `check_start` uses the same test.
Reason: user (2026-11-05) could not start block 2: block 2 runs at another speed, so a new gait pattern was needed, and the page could only tell that from the protocol in its own browser storage (missing on another browser).

## D47 — 2026-11-05 — `bumpem serve --modules` default ABCD (amends D18)
Decision: the server switches on all four channels at connect by default (was ACD, set while B's ESCON was broken). The lab launchers already passed `--modules ABCD`.
Reason: user (2026-11-05): only three sensors under the rope-force plot on the Mac simulator; B has been driven since 2026-11-03.

## D48 — 2026-11-05 — Gait pattern only while ARMED
Decision: `POST /study/gait` answers 409 unless the board is ARMED; the board leaving ARMED during the gait pattern cancels it (back to the previous state, `message` says why), as it stops a running block.
Reason: user (2026-11-05): no gait recording before Arm. Arm starts the recording (U14), so the gait pattern is always in the data, and the subject is on the system with tension on when it is measured.

## D49 — 2026-11-05 — Kept connections (COM3, Vicon) with alerts; every clock on the station PC's; sync handshake at Start
Decision: `--board` / `--vicon` (and the last UI connect) are **targets**: connected at startup without ever stopping the server, re-tried every 5 s while not connected; lost = no board line for 2 s / no Vicon frame for 2 s (or the reader ended) → disconnected with a message, a running block stops. `POST /disconnect` stops the retries. `start_server.bat` sets `BOARD=COM3`, `VICON=192.168.1.60:801`. `bumpem/clocksync.py` `ClockFit` maps the board clock (`t_ms`) and the Vicon frame clock onto `pc_s` (monotonic seconds since the server started): least-delayed arrival per 1 s, least-squares line over 60 s → drift, jitter, late arrivals; offset only during the first 3 s. `GET /sync` reports both plus `in_sync` (span ≥ 5 s, jitter ≤ 2 ms board / 5 ms Vicon, data ≤ 200 ms old, no Vicon frame lost in 10 s). `POST /study/start` runs that check (handshake), writes it as a `SYNC` events row and refuses when out of sync. CSVs gain `pc_s` (force, events, Vicon per subsample); the events file starts with `CLOCK` (`pc_s` ↔ wall time). The study measures a touch-down's age on the PC clock.
Reason: user (2026-11-05): a more stable and precise system: at Start the study a handshake that puts all technologies on the clock of the station PC; connect automatically to COM3 and the Vicon address, alert on connection errors.
Alternatives: one handshake only at Start (clocks drift 20–50 ppm: 0.1–0.2 s per hour); NTP between PCs (the board and Vicon frames have no NTP); hardware sync pulse into the Teensy (most precise, optional TODO: needs firmware + a wire).
Measured on the Mac simulator: board jitter 0.02 ms, Vicon 0.11–0.14 ms; on the lab system still to see (USB, network).

## D50 — 2026-11-16 — Final protocol fields; saved perturbation patterns; amplitude N or % BW; duration check; walking / running
Decision: protocol per the lab's list. Subject: `mass_kg`, `height_cm`, `mode` walking | running, `baseline_n` (set on the board by BumpemActivation before Arm; Start refuses a different board baseline). Block: `label`, `speed_ms`, `duration_s`, `warmup_s` (steps not counted), `n_perturbations`, `pattern`, `trigger_side` (leg for the phase), `gait_phase_pct` of the gait **cycle** (`gait_phase_of` default now `cycle`), ramp up / down (`phase1_ms` / `phase2_ms`), `amplitude_mode` `newton` | `percent_bw` + `amplitude`, `dur_ms`. **Patterns** (`bumpem/patterns.py`, `/api/v1/patterns`, folder `BumpemServer/patterns/`, kept by `update.bat`): saved sequences of `{angle_deg, gap_steps}`, never overwritten; a block names one and gets its first n items, so every participant gets the same directions at the same step gaps; the server copies the items into the protocol at load (logged). Duration: the block ends at the last perturbation or `duration_s`, whichever first; Start refuses a block whose perturbations do not fit at the **measured** cadence and names the maximum that fits (BumpemSetUp does the same with 1.8 / 2.8 steps/s for walking / running). `mode` also sets the gait-pattern plausibility limits (walking stride 0.7–1.8 s, contact ≥ 0.35 s; running stride 0.45–1.0 s, contact ≤ 0.4 s → message). Old fields (`directions_deg`, `timing_mode`, `intensity_pct_bw`) still accepted for scripts and tests.
Reason: user (2026-11-16): block = duration, number of bumps, direction (random, from a separate generator; one pattern reused for every participant), leg for the phase, gait-cycle phase, ramp up / down, amplitude, perturbation duration; global = body mass, walking / running, height; added block name, baseline tension, speed, spacing, warm-up, subject code; amplitude absolute or normalised by choice; too many bumps for the duration = block refused with the maximum; walking / running drives the calculations.
Alternatives: directions shuffled per run (participants not comparable); gaps random per run (pattern = directions only; user took directions + gaps); cadence from speed (needs a speed–cadence model per person: the measured gait pattern is used at Start instead).

## D51 — 2026-11-16 — Delay report from every recording; error log for Claude; a block needs a recording
Decision: `bumpem/delays.py` measures each pulse of a recording: command (server send → board PSTART − requested delay), rise (board start → rope force over baseline + max(2 SD, 2 N), 3 samples), lag (half amplitude, measured vs target), ratio (plateau / amplitude); study pulls also timing error = rope force start − (touch-down on the PC clock − Vicon latency + phase) → recommended System delay = the one used + median error. `GET /api/v1/log/delay` (writes `delay_<stem>.txt`), `bumpem delays <events.csv>` (Mac), a "delay report" link after Stop rec. For it: CMD rows carry `sent_pc`, PERT rows `td_pc`, `phase_ms`, `age_ms`, `latency_ms`; the Vicon reader reports `GetLatencyTotal` (`latency_ms` column in `vicon_*.csv`, median in `/sync`). `bumpem/errlog.py`: `errors_<day>.jsonl` in the log folder: API answers ≥ 400, unhandled exceptions (logging + thread hook), board reader errors, FAULT / WD / PABORT / ESTOP, connections failed / lost, study stops / early ends / refused pulses / gait-pattern messages, page JavaScript errors (alerts.js → `POST /errors`); `GET /errors`, `GET /errors/file`. `collect_for_claude.bat` zips error logs + delay reports (30 days), the newest 3 recordings with a delay report each, VERSION, settings and the server state. `POST /study/start` refuses without a running recording; BumpemActivation starts one at Start and asks twice before Stop rec while a study runs. The stream's send after a page closed no longer raises.
Reason: user (2026-11-16): start testing the delays; keep a log of errors to feed to Claude. The user's own test that morning: Stop rec pressed after the gait pattern, all 3 blocks ran unrecorded; uvicorn printed "Unexpected ASGI message 'websocket.send', after sending 'websocket.close'".
Alternatives: a separate delay-test mode (the study's own pulls measure exactly what matters, ropes tied off, no harness); logging to the console only (lost when the window closes).
Measured on the Mac simulator: command 4–11 ms, timing error 8–16 ms → System delay 11 ms (sim; the lab adds USB, ESCON, motor and Vicon).

## D52 — 2026-11-18 — DAC under the carrier board; plate standoffs 19 mm
Decision: carrier v1's U2 footprint has the breakout's two pin rows swapped top-to-bottom (left-to-right order right), so the Adafruit MCP4728 only fits mirrored. The 2 × 6 female sockets go on the bottom of the board; the DAC plugs in from below, chip facing the plate, each pin under its own label; its male pins stay as they are. Printed carrier plate: standoffs 10 → 19 mm (DAC ≈ 15.6 mm below the board: socket 8.5 + header plastic 2.5 + PCB 1.6 + STEMMA QT plugs ~3; heights estimated, not measured), screws M3 × 16 → M3 × 25 (end 0.6 mm above the plate back, through the nut).
Reason: user (2026-11-18), photo `docs/hardware-photos/IMG_0382.HEIC`: labels on board and breakout mismatch; user chose the socket underneath (DAC stays swappable) and a reprint.
Alternatives: new DAC with its pins soldered from the chip side, face down on top (another DAC); move the pins of this DAC (already resoldered once: pads at risk); DAC soldered straight under the board, no socket (no reprint, not swappable).

## D53 — 2026-11-19 — Session zip per study; study name; saved studies as templates
Decision: `bumpem/session.py`. The server remembers when a study was loaded and every recording made while it is loaded (one already running at load counts). `POST /study/export` (refused while recording, during a block or a gait recording) writes `<subject_id>_<study_name>_<YYYY-MM-DD>_<HHMM>.zip` (load date + time; `_2` … if it exists) in the log folder: one folder inside with the recordings' CSVs, a delay report per recording (made if missing), `protocol.json`, `study.json` (final status, gait patterns, load / export time, recordings), `params.json` (board now), `settings.json`, the session days' error logs. `GET /study/export` downloads it. `GET /studies` lists the zips with a `protocol.json`; `GET /studies/{name}/protocol` returns it (BumpemSetUp: start a new session from a saved study). Protocol: `subject.study_name` (letters, digits, spaces, `-`, `_`, max 40); `subject_id` now validated: letters, digits, `-`, `_`, max 40.
Reason: user (2026-11-19): at the end of a study all files in one zip named after the participant and the study with the date and session time; the participant is an ID (letters and digits) into a master file kept elsewhere, not a name; the study name is a global parameter; import a CSV or a previously saved study.
Alternatives: real names in the file name (refused by the user's ID scheme; files travel, e.g. `collect_for_claude.bat`); one zip per recording (a session has several); zip in the browser (old lab Firefox, no library offline).
Also: removed a local `from pathlib import Path` in `create_app` that shadowed the module's `Path` (NameError in any endpoint using `Path`).

## D54 — 2026-11-19 — Replay a participant's recorded force plates as the Vicon source
Decision: `ReplayReader` (`bumpem/vicon.py`), host `replay:<name>` (CLI `--vicon`, `POST /vicon/connect`): plays `replays/<name>.csv` in real time at the recording's frame rate, same frame / subsample layout as Vicon, looped (frame numbers keep counting). `scripts/make_replay.py` cuts a stretch of a `vicon_*.csv` (seconds from its start) into that file, keeping only t_s, frame, sub and the Fz columns. Names: letters, digits, `.` `_` `-` (no paths). `replays/` is gitignored: real participants' data stay on the Mac. First replays (2026-11-19 study): `walking_1.7ms` (15–76 s, 61 s, steady) and `running_3.33ms` (66–136 s, 70 s, the stretch before the first pull, runner across the right belt). Checked: a 20 s gait pattern on the replays gives walking stride 951 / 952 ms (sd 14), contact 566 / 576 ms (treadmill: 949 / 949, 564 / 573) and running 361 / 332 ms with thresholds 100 / 25 N and the mode warning (treadmill: 347 / 325 ms): the running fault reproduces on the Mac.
Reason: user (2026-11-19): a simulation tool that uses the trials' data to simulate the participant running; needed to fix and test the running step detection without the lab.
Alternatives: a synthetic gait model fitted to the data (loses the crossing and the impact bounce that cause the fault); replay including the pulls (the person's reaction to the pulls would be replayed regardless of what the board does).

## D55 — 2026-11-20 — ESCON set value 3.3 V → 20 A; board control values to match, set by update.bat
Decision: all four ESCONs on AnIN2 0 V → 0 A, 3.3 V → 20 A (6.06 A/V; files `escon/module*_2026-11-20_20A.edc`, backups without `_20A`). Board: `i_full` 20, kff 0.9, kp 0.08, kd 0.2 (track and pulse). `update.bat` runs `scripts/escon_20A_settings.py` after restoring the PC's settings.json: sets those six keys only while the file is still on the old range (`i_full` ≠ 20) or missing; sensor gains, offsets and limits kept; `.bak` kept.
Reason: with 0–10 V → 30 A the DAC reached 9.9 A: A plateaued at 57–75 N for 100 N. User (technician OK, e-stop set up). On the Mac (A, wobbly anchor): 23.3 / 53.6 / 100.4 N for 24 / 54 / 104 N targets, 14.3 A at 100 N. kd 1.17 (old gains ÷ 3) oscillated at 50 Hz (35 ↔ 110 N at 50 N), kd 0.2 is calm. 20 A, not 30 A: 30 A is the ESCON's < 20 s peak and the motor's saturation onset; 20 A leaves headroom for ≈ 150 N.
Alternatives: 30 A range (more force, no margin); keep 9.9 A (≈ 60–75 N real); changing the firmware defaults (kff 7.5, `i_full` 30, still about 4× too strong on a fresh board with no saved settings) needs a flash: open, the saved settings cover it while settings.json exists.

## D56 — 2026-11-20 — Pull cap 75 N, warning above 50 N (reliable force) until the steel shafts
Decision: board Max force `fmax_n` 79 N (75 N pull + 4 N rest; saved on the Mac, set on the lab PC by `update.bat` via `scripts/escon_20A_settings.py`). `RELIABLE_N = 50` in `bumpem/server.py`: `/info` returns `reliable_n`; `/pulse` and `/perturbation` replies carry `warning` (pull still sent) when one rope gets more; `POST /study` returns `warnings` per block (split over all four towers). The UI shows them (U27).
Reason: user (2026-11-20): limit 75 N, alert above 50 N that the system may not reach the force. Tests: A, B, D held 50 N on target; C slips at 75 N, D at 100 N, B creeps at 120 N (`docs/tower-limits.md`).
Alternatives: hard cap at 50 N (user wants to try up to 75 N); warning only in the UI (a constant in two repos; the server value covers every client).

## D57 — 2026-11-23 — Running: steps on the sum of both belts, side from the weight shift
Decision: in `running` mode the study detects contacts on the **sum of both plates** (`gait.RunningDetector`): touch-down above 25 %, foot-off below 10 % of body weight (from `mass_kg`, set at load); a touch-down counts once the sum stays above the foot-off level for 20 ms (shorter = noise) and carries its own sample time (its age, ≈ 20–28 ms at sending, comes off the delay as before). Side: share of the force on the left belt over those 20 ms; more than 0.15 above the previous contact's = left, below = right, else the opposite of the previous side; first contact: share > 0.5 = left. The gait pattern keeps these thresholds (`gait.detector` `sum`, `noise_sd_n` null). Walking unchanged (per plate, swing-noise thresholds).
Reason: user (2026-11-23): runners cannot keep one foot per belt; use a force threshold on the summed belts and tell left / right from the weight distribution. Replay `running_3.33ms` (2026-11-19, runner across the right belt): per-plate 361 / 332 ms stride (2× too many steps); summed: 173 contacts in 61 s, step 352 ms (sd 6), stride 705 / 703 ms, contact 207 ms; 171 of 172 sides agree with the full-contact comparison; on the server (sim board + replay): gait pattern 701 / 700 ms, a block's 31 steps alternate, pulls on left steps at 140 ms (20 % of the cycle). Same signal as `legacy/MATLAB_script.m` (`Fz_total`).
Alternatives: per-plate with a tape line (participants cross anyway); swing-noise thresholds on the sum (no swing on one belt alone; body weight is known and the flight phase reads ≈ 0); centre of pressure from Vicon (not recorded today: `vicon_*.csv` has Fz only); counting steps and alternating without the weight (one missed step swaps every side after it). Limit: a runner who crosses the feet (left foot right of the right foot) gets the sides swapped: check once in the lab against video or foot markers.

## D58 — 2026-11-23 — Gait check: live detection without the board, for a video check
Decision: `bumpem/gaitcheck.py` + `/api/v1/gaitcheck` (GET / POST / DELETE, both modes, Vicon only): the study's detectors (walking per plate, 100 / 25 N then thresholds from the first 10 s of swing noise; running on the belt sum, D57) publish `gaitcheck` stream items: TD (step, stride), FO (contact), PHASE (timer at `gait_phase_pct` of the side's mean stride or contact over the last 10, once 3 exist; past → next contact, as the study) and STATUS. Times are the plate sample on the station-PC clock (`t_pc`). A running recording gets them as `GAITCHECK` rows. Plates: the loaded study's, else the default. Independent of a study (it may run alongside).
Reason: user (2026-11-23): a test section on the home screen to check contact times for walking and running, filmed at high frame rate together with the participant, to see whether phase, contact times and left / right are right.
Alternatives: using the study's gait pattern (needs the board ARMED and a loaded protocol); pulling at the phase (a rope on a person only for a detection check); the page flash alone as the time reference (screen adds network + refresh delay: the page shows a server clock to read in the video instead).

## D59 — 2026-11-24 — Printed touch covers over the 48 V and 24 V supplies
Decision: one slotted box per supply (`parts.psu_cover`), open towards the profile, fixed only to the two side faces next to the supply face (ear with key in the slot nearest the corner, M6 + T-nut); 3 mm vent slots, both end walls closed except a 50 × 30 mm cable opening in the middle at the profile side, so the box fits either way up; 48 V cover in two halves joined by a lip (375 mm > 250 mm bed). Walls 5.5 mm beside and 6 mm in front of the supply.
Reason: user (2026-11-24): the supplies' 230 V terminals are open; nobody should touch them by mistake, especially reaching in from above; cables need 5 cm in the middle. Supplies are on their own, side faces free, makerspace printer.
Alternatives: one box around both supplies (they are far apart on the tower); fixing to the supply face (taken by the brackets); terminal caps only (the electrician's job, still useful).

## D60 — 2026-11-25 — Walking: re-strike and L/R alternation on top of the per-plate detection
Decision: `gait.WalkingDetector` (study and gait check, walking): the per-plate thresholds stay; a touch-down needs 5 ms above td_n and ≥ 150 ms since that plate's foot-off; a rise of 30 % body weight within 30 ms on a loaded plate (≥ 150 ms after its touch-down) is a touch-down, its side from the alternation. Gait check status reports `restrikes` and `alternation_breaks`.
Reason: user (2026-11-25): in a walking gait test a foot landing on both belts broke the pattern. In the 2026-11-19 walking study such a step keeps the other belt above 25 N, so the next foot landing there was missed (one contact of 1–1.6 s); the fitted low thresholds (29 / 14.5 N) also gave 118 bounce touch-downs right after foot-off on the left plate. Alternation errors 143 → 2.
Alternatives: belt sum as for running (no flight phase in walking: double support hides the touch-down); side from the force share alone (wrong for a foot fully on the other belt); side by alternation for every touch-down (one missed step would flip all sides after it).

## D61 — 2026-11-25 — Start refused on an implausible gait pattern, unless used anyway
Decision: the gait pattern's mode check (stride / contact outside the subject's mode range, D50) is stored as `gait.implausible`; `POST /study/start` answers 409 with the reasons unless `use_anyway: true`, which starts and writes `gait_override` (the reasons) into the STUDY start row and a warning into the error log. BumpemActivation shows the reasons and a tick box; Start stays disabled until it is ticked (U32).
Reason: TODO 0 / 3 (2026-11-19 running study): the check flagged the running stride, the block started anyway and every pull went to the wrong moment. The user asked for this item (2026-11-25).
Alternatives: refuse with no override (a participant whose gait is unusual could never be tested); a browser confirm() (easy to click through, not shown in the events file); keep the warning only (what failed on 2026-11-19).

## D62 — 2026-11-25 — Automatic check of the board's control values
Decision: the server reads `i_full`, `kff`, `kp_*`, `kd_*`, `fmax_n` from the board (at most every 5 s, with `/sync`, and fresh at Arm). Problems: `i_full` ≠ 20 (the ESCON range, D55) or `kff` > 2 → `/sync` `control.problems`, a red line on every page and **Arm refused** (409). Differences from settings.json → warnings only (tuning stays possible). On the simulator everything is a warning.
Reason: user (2026-11-25): an automatic check of kff when the app runs, instead of reading the values by eye after Connect. A board on firmware defaults (kff 7.5 / `i_full` 30, after a reset or with a missing settings file) pulls about 4× too hard on the 20 A range.
Alternatives: compare only with settings.json (a wrong or missing file would pass); block on any difference (stops tuning with Apply before Save); check only at Connect (misses a Teensy reset later; the restart re-apply D41 covers most, the check confirms it).

## D63 — 2026-11-27 — Empty-plate check before a study (zero stays in Nexus)
Decision: `POST /vicon/zero-check {nexus_zeroed: true}`: 1 s of plate data, each plate's mean within ±10 N and no sample beyond 30 N; kept until Vicon reconnects, written to the events file (`ZERO`). `POST /study/start` refuses without a passing check. Simulated / replayed plates: not checked (ok). BumpemActivation step 2: tick 'Plates zeroed in Nexus', Check empty plates (U34).
Reason: user (2026-11-27): zeroing the plates must be done before a study. 2026-11-19 the plates read −22 / −70 N empty (TODO 0). The user chose to keep zeroing in Nexus and have Bump'em confirm it (not a software offset).
Alternatives: Bump'em subtracts its own offset (two zeros to keep apart, raw vs zeroed columns); a tick box only (an unzeroed plate passes).

## D64 — 2026-11-27 — Session zips in BumpemLab\Sessions
Decision: `bumpem serve --sessions DIR`; default `Sessions` next to BumpemServer (lab PC: `BumpemLab\Sessions`, Mac: `IBMS_Bumpem/Sessions`); with only `--log-dir` given (simulator, test servers) the zips stay in that folder. `session.export` reads the recordings from Logs and writes the zip to the sessions folder. `GET /studies` and Import saved study read the sessions folder and still Logs (zips from before). `update.bat` creates Sessions and moves the zips from Logs into it; updates never touch it.
Reason: user (2026-11-27): a folder in BumpemLab with all saved sessions.
Alternatives: keep them in BumpemServer\Logs (mixed with every test recording, and inside the folder updates replace); a folder on the Desktop (outside the install, depends on the Windows user).

## D65 — 2026-12-02 — Plate delay test: send → a weight on a force plate moves
Decision: the delay report (`bumpem/delays.py`) adds per pulse `plate_ms` = server sent → the Fz of a still plate leaves its baseline (max(5 SD, 2 N), 5 samples in a row), on real time (sample `pc_s` − Vicon latency), minus the requested delay; also `plate_n` (largest change) and `rope_plate_ms` (rope sensor start → plate start). Plates whose 300 ms baseline spans ≥ 15 N (a person walking) are skipped. Run with the Delay test page: one tower's rope tied to a 10–20 kg weight standing on a plate, treadmill stopped.
Reason: user (2026-12-02): measure from creating the perturbation to it arriving, independently of the tower's own sensor (10 ms samples, the same sensor the controller uses); the plate gives 1 ms samples on the Vicon clock, the path the study's touch-downs take.
Alternatives: the rope sensor only (`rise_ms`, 10 ms resolution); a separate test page (the Delay test already pulls, records the plates and writes the report).

## D66 — 2026-12-02 — Delay compensation: the rope force start lands on the chosen phase
Decision: perturbation start = the rope force first exceeds its baseline by 2 N (`START_N`). For each study pull the server takes off: Vicon latency (live median, `GetLatencyTotal`) + `fixed_ms` (server sends → rope force starts without the ramp; default `FIXED_MS` 16 ms) + ramp part = `phase1_ms` × min(1, 2 N / the strongest tower's force of that pull). `POST /study/start` takes `fixed_ms` (0–500) instead of `latency_ms`; PERT rows log `vicon_ms`, `fixed_ms`, `ramp_ms`, `comp_ms`; the delay report gives `recommended_fixed_ms` = fixed used + median timing error (older recordings keep `recommended_latency_ms`).
Reason: user with lab partners and literature (2026-12-02): the perturbation begins when the ramp-up exceeds a set force, 2 N, and that moment should fall on the selected stance / gait phase. Plate tests on tower A (30 N, 12 kg weight, ramps 20 / 50 / 150 ms): the force reaches x % of its plateau at ≈ 16 ms + x × ramp after send (errors ≤ 3–6 ms, pull-to-pull SD 5–6 ms).
Alternatives: one hand-typed System delay (wrong whenever a block's ramp or force changes, and it held the Vicon latency as a guess); half or full force as the reference (not the lab's definition; would add half or the whole ramp); measuring the fixed delay per tower (A only so far; the delay report corrects it with a person in the harness).

## D67 — 2026-12-02 — Perturbation start traced back along the rise
Decision: the delay report finds the 2 N start (D66) by fitting a line to the rope force samples on the clear rise (from the last sample at or below min(10 N, 25 % of the pull) to the first above max(that + 3 N, 40 %)) and extending it down to 2 N above the level of the 100 ms before the board start; `start_method` `rise`. Ramps slower than 0.4 N/ms (`RISE_MIN_N_MS`) and pulls without a clear rise keep the first of 3 samples above 2 N (`crossing`).
Reason: user (2026-12-02) asked whether to raise the start threshold to 5 N because a walking person moves the rope by ±1.7 N (running ±2.9 N) on their own. 5 N would change the definition and moved the start 10 ms later. Checked against the plate start (1 ms) on tower A: traced back SD 2.3 / 4.9 ms vs crossing 3.5 / 6.5 ms at 20 / 50 ms ramps; at 150 ms (0.2 N/ms) traced was worse (18.6 vs 15.1), hence the slope limit. Walking study (19 Nov): pull-to-pull SD 3.9 vs 6.4 ms.
Alternatives: 5 N threshold (changes the lab's definition, later and still fooled by running); 2 SD of the rest noise (the old rule, threshold changes with the person).
