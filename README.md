# BumpemServer

Software for the IBMS Bump'em: four cable towers (A left, B front, C right, D back) that pull a person on the GRAIL treadmill in any direction, triggered by their gait. This repo holds the Teensy firmware, the Python server that runs the towers and reads the Vicon force plates, the hardware files and all the documentation. The browser pages are in the sibling repo `../BumpemUI`.

## Where to start

| You want to | Read |
|---|---|
| **Run a session on the lab PC** (test pulls, a study) | `docs/operator-guide.md` (PDF: `docs/operator-guide.pdf`, also `OPERATOR_GUIDE.pdf` in every lab bundle) |
| **Analyse the recorded data** (files, columns, clocks, pulls) | `docs/data-guide.md` (PDF: `docs/data-guide.pdf`, also `DATA_GUIDE.pdf` in every lab bundle) |
| **Write the methods of a paper** (how the data is produced, processing, choices and limits) | `docs/methods-guide.md` (PDF: `docs/methods-guide.pdf`) |
| Know what still has to be done, with instructions | `docs/TODO.md` (PDF: `docs/todo.pdf`) |
| Understand or rebuild the hardware | `docs/handbook/` (LaTeX → `bumpem-handbook.pdf`), `hardware/*/README.md`, `escon/README.md` |
| Know the force limits right now | `docs/tower-limits.md` |
| Change the software | this README (below), `docs/API.md`, `docs/PROTOCOL.md`, `docs/FILES.md`, `CLAUDE.md` |
| See what was decided and why | `docs/DECISIONS.md`; the current state: `docs/STATUS.md` |

**Safety, always:** the GRAIL treadmill e-stop is the primary stop. STOP and Release drop the rope tension: stop the treadmill first. No person in the harness until the Bump'em e-stop is wired and tested. Until the steel shafts are fitted: at most 50 N per pull on A, B, D and 20 N on C (`docs/tower-limits.md`).

## How it fits together

```
browser pages (BumpemUI/web)  ──HTTP + WebSocket──▶  bumpem serve (Python)  ──USB serial──▶  Teensy 4.1 (firmware v1)
                                                      │ owns the serial port                  │ 10 ms force loop, limits,
Vicon Nexus (force plates) ──DataStream SDK──────────▶│ gait detection, studies,               │ e-stop, watchdog
                                                      │ recordings, session zips              ▼
                                                                                  DAC → 4 ESCON drivers → motors; load cells
```

- **Teensy:** all real-time control and every safety limit (force clamp, fault, stop, watchdog). Contract: `docs/PROTOCOL.md`.
- **Server** (`bumpem/`): the only program on the serial port, so STOP can never be blocked. Turns angles into per-tower forces, detects steps on the treadmill plates, runs studies, records. Contract for every client: `docs/API.md`.
- **Pages** (`../BumpemUI/web`): plain HTML / JS, served by the server at `/ui/`; they use only the API.
- Everything runs **without hardware**: `bumpem/sim.py` simulates the board, `--vicon sim` or `--vicon replay:<name>` the plates.

## On the lab PC (Windows, offline)

Installed from a bundle into `BumpemLab\`; start with `start_server.bat`, update with `update.bat`. Details: `scripts/bundle/README.txt`; a session step by step: `docs/operator-guide.md`. Session zips go to `BumpemLab\Sessions\`.

Build a bundle on the Mac: `scripts/build_bundle.sh --update` (code, packages, launchers) or without `--update` for a first install. Output in `../bumpemInstallation/`.

## On the Mac (development)

```sh
conda create -n BumpemHome python=3.12 && conda activate BumpemHome
pip install -e ".[server,dev]"
pytest                                            # ~110 tests, no hardware needed
bumpem serve --board sim --vicon sim              # http://127.0.0.1:8000/ui/  (pages), /docs (every API call)
bumpem serve --board sim --vicon replay:walking_1.7ms   # a recorded participant's plates (replays/, local only)
bumpem serve --board /dev/cu.usbmodem169222501    # the real Teensy
```

Options of `bumpem serve`: `--vicon HOST:PORT|sim|replay:<name>`, `--modules ABCD`, `--settings settings.json`, `--log-dir Logs`, `--sessions DIR` (default `../Sessions`), `--patterns patterns`, `--testing` (one open-loop pull per motor, no arming), `--port`, `--host` (this PC only unless `--allow-network`: the API has no login).

Command line without the server (it cannot run while the server holds the port):

```sh
bumpem ports                                      # find the Teensy
bumpem info    --port PORT
bumpem monitor --port PORT                        # ~100 telemetry lines per second
bumpem arm     --port PORT --watch 3              # ramp to the rest tension
bumpem pulse A=20 --rise 50 --dur 400 --fall 50 --port PORT --watch 2    # within the tower limits
bumpem release --port PORT                        # ramp to 0, drivers off
bumpem estop   --port PORT                        # drivers off now
```

Flash the firmware (ask the project lead first; never on the lab PC): `scripts/flash.sh`. The original thesis code stays in `legacy/` (read-only); `scripts/flash.sh legacy` builds it for reference.

## Changing things

1. A new firmware behaviour: `docs/PROTOCOL.md` first, then `firmware/src/main.ino`, then `bumpem/protocol.py` and `bumpem/sim.py`.
2. A new endpoint: `docs/API.md` first, then `bumpem/server.py` and a test, then the pages.
3. After any change: `pytest`, update `docs/STATUS.md`, add to `docs/DECISIONS.md` if you chose between options, commit as `<area>: <what>`.
4. Never commit participant data (`tests/*study*`, `Logs/`, `replays/` stay local) or names.

| Folder | Contents |
|---|---|
| `bumpem/` | the Python package: server, board client, simulator, gait detection, study runner, Vicon reader, recordings |
| `firmware/` | Teensy firmware v1 (PlatformIO) |
| `docs/` | API, protocol, status, decisions, TODO, operator guide, handbook, knowledge extracts from the thesis |
| `hardware/` | carrier PCB (KiCad, generated), printed tower parts (CadQuery), motor unit guides |
| `escon/` | ESCON Studio parameter files and how to load them |
| `scripts/` | lab bundle, flashing, calibration, replays, PDFs |
| `tests/` | pytest; `fake_vicon_dssdk/` stands in for the Vicon SDK |

License: proprietary to IBMS (Institute for Advanced Biomechanics and Motion Studies, Hochschule Offenburg), non-commercial academic use only. See `LICENSE`.
