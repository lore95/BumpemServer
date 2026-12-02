# Bump'em data guide

How to read what a Bump'em session records: which files there are, what every column means, how the clocks line up and where the pulls and steps are. For the people who analyse the data. State of 2026-11-30. The full technical contract is `docs/API.md` ("Recording", "Vicon force plates", "Study"). PDF: `scripts/todo_pdf.sh docs/data-guide.md docs/data-guide.pdf "Bump'em data guide"`.

**Before you start:** files carry the participant ID (e.g. `S014`), never a name. Keep it that way in every copy, figure and table.

---

## 1 · Where the data is

| What | Where (lab PC) |
|---|---|
| One zip per study session: **use this for analysis** | `BumpemLab\Sessions\<ID>_<study>_<YYYY-MM-DD>_<HHMM>.zip` |
| Every recording, also test pulls and delay tests outside a study | `BumpemLab\BumpemServer\Logs\` |

The date and time in the zip name are when the study was loaded on BumpemSetUp. Exported twice (e.g. after an extra recording): `_2`, `_3` … the newest has everything.

## 2 · What is in a session zip

One folder with the zip's name, containing:

| File | Contents |
|---|---|
| `force_<stem>.csv` | the four ropes: asked force, measured force, motor command; every 10 ms |
| `events_<stem>.csv` | everything that happened: settings, study blocks, steps, pulls, board states |
| `vicon_<stem>.csv` | the two treadmill force plates (vertical force), every plate sample (e.g. 1000 Hz) |
| `delay_<stem>.txt` | the delay report of that recording: per pull, how late and how strong |
| `protocol.json` | the study as it was run: participant (ID, mass, height, mode), blocks, speeds, forces, pattern |
| `study.json` | the study's final state, with the **gait pattern** of each speed (stride and contact time per side, thresholds) |
| `params.json` | the board's settings at the end (gains, limits, sensor calibration) |
| `settings.json` | the saved default settings |
| `errors_<YYYYMMDD>.jsonl` | warnings and errors of those days (one JSON per line) |

`<stem>` = `<YYYYMMDD_HHMMSS>[_label]`: when that recording started. A session can hold several recordings (e.g. one per block, or one after a STOP); each has its own three CSVs with the same stem. Vicon reconnected during a recording: a second file `vicon_<stem>_2.csv`.

## 3 · The columns

### `force_<stem>.csv`: the ropes (one row per board loop, 10 ms = 100 Hz)

| Column | Unit | Meaning |
|---|---|---|
| `time_ms` | ms | board clock (counts from the board's power-on) |
| `state` | | `DISARMED`, `ARMING` (ramping up to rest tension), `ARMED`, `FAULT`, `ESTOP` |
| `pulse_id` | | the pull running in this loop; `0` = none. Same number as in the events file |
| `target_A` … `target_D` | N | the force the board asks of that rope (rest tension between pulls) |
| `measured_A` … `measured_D` | N | the rope force from that tower's load cell (calibrated and zeroed on the board, not filtered) |
| `dac_A` … `dac_D` | 0–4095 | the motor current command; motor current ≈ `dac` / 4095 × 20 A. `4095` = the motor is at its limit |
| `pc_s` | s | the same moment on the **PC clock** (section 4); empty in the first seconds |

Towers: **A left, B front, C right, D back** of the participant.

### `vicon_<stem>.csv`: the treadmill plates (one row per plate sample)

| Column | Unit | Meaning |
|---|---|---|
| `host_s` | s | when the frame arrived at the PC (PC clock, with network delay; do not use for timing) |
| `frame`, `sub` | | Vicon frame number and the sample within that frame (0, 1, 2 …) |
| `board_ms` | ms | the latest board time when the frame arrived (rough link to the force file) |
| `Fz_Left`, `Fz_Right` | N | **vertical ground reaction force, positive up** (standing still ≈ + body weight). Names as in Nexus; `Left` = the left belt |
| `pc_s` | s | the sample's real moment on the **PC clock** (section 4): use this |
| `latency_ms` | ms | Vicon's own estimate of camera → PC delay for that frame |

### `events_<stem>.csv`: what happened (`time_ms,kind,args,pc_s`)

`time_ms` = board clock, `pc_s` = PC clock, `args` = a number or a JSON object (in quotes). The kinds:

| `kind` | When | `args` |
|---|---|---|
| `CLOCK` | first row | `pc_s` and the wall-clock date and time (`wall`): ties `pc_s` to the real date |
| `PARAMS` | second row | every board setting at the start (gains, limits, calibration) |
| `SYNC` | study Start | clock check: drift and jitter of board and Vicon (section 4) |
| `ZERO` | plate check before the study | each plate's mean and max with nobody on it |
| `STUDY` | study loaded, block started / stopped / done, gait pattern | `load` (participant), `start` (block number, label, speed), `stop` (why), `done` |
| `FS` | a **touch-down** counted in a running block | `side` (`left` / `right`), `step` (count since the block started, after the warm-up) |
| `FO` | a **foot-off** in a running block | `side` |
| `PERT` | a study pull decided | `pulse_id`, `block`, `index` (1st, 2nd … pull of the block), `side` and `step` that triggered it, `angle_deg`, `amplitude_n`, ramps (`phase1_ms`, `dur_ms`, `phase2_ms`), `td_pc` (the touch-down sample on the PC clock), `phase_ms`, `age_ms`, the timing compensation (`vicon_ms` + `fixed_ms` + `ramp_ms` = `comp_ms`), `delay_ms` (how long the board waited) |
| `CMD` | a pull sent to the board (study or test) | `pulse_id`, `amps` = force per tower in N (e.g. `{"C": 106.07, "D": 106.07}`), `sent_pc`, the same angle / amplitude / ramps |
| `PSTART` | the board **starts** the pull (after `delay_ms`) | `pulse_id` |
| `PEND` | the pull is over | `pulse_id` |
| `PABORT` | a pull was cancelled | `pulse_id` |
| `STATE` | the board changed state | `ARMED`, `DISARMED`, `FAULT`, `ESTOP` … |
| `FAULT` | a rope went over the fault force | tower, force |
| `WD` | the board lost the PC (watchdog) | |
| `GAITCHECK` | only during a gait check (video check) | touch-down / foot-off / phase moments |

Angles: **0° = forward, +90° = left, −90° = right, 180° = backward**: the direction the participant is pulled.

**Times of steps:** the `FS` / `FO` rows are stamped when the server *decided* (a few ms after the foot landed: it waits for the force to stay up). For the exact touch-down, use the plates: the moment `Fz` crosses the threshold in `study.json`, or `td_pc` in the `PERT` row for the step that triggered a pull.

## 4 · Lining up the files: the PC clock

Board and Vicon each have their own clock. The server maps both onto one clock, the PC's: **`pc_s`** (seconds since the server started), in every file. Use `pc_s` to put ropes, plates and events on one time axis.

- `pc_s` is empty for the first ~3 s of a recording (the mapping needs data first). Rows without it: leave them out, or use `time_ms` (force, events) and `board_ms` (vicon) for a rough match.
- How good the mapping was: the `SYNC` row at study Start (`jitter_ms` ≤ 2 ms board, ≤ 5 ms Vicon = good).
- Real date and time of a row: `wall` of the `CLOCK` row + (`pc_s` − `pc_s` of the `CLOCK` row).
- `pc_s` restarts at 0 when the server is restarted, so compare `pc_s` only within one recording.

## 5 · One pull, from step to rope

All rows of one pull share its **`pulse_id`**. For a study pull:

1. `FS` row: the trigger foot lands (`step` = n).
2. `PERT` row: the pull is decided. `td_pc` = touch-down on the PC clock, `phase_ms` = the wanted gait phase after it, `delay_ms` = how long the board waits before starting.
3. `CMD` row: sent to the board; `amps` = force per tower.
4. `PSTART` row: the board starts the ramp up (`pulse_id` appears in the force file from here).
5. Force file: `target_*` ramps up over `phase1_ms`, holds, ramps down over `phase2_ms`; `measured_*` follows with a delay.
6. `PEND` row: done; rest tension again.

**Perturbation start** (lab definition, 2026-12-02): the rope force first exceeds its rest level by 2 N. **Intended start** = real touch-down + phase = `td_pc` − Vicon latency + `phase_ms` (on the PC clock). **Actual start** = when `measured_*` rises 2 N above its level of the 100 ms before the board starts the pull. A walking person moves the rope by ±2 N on their own and the rope sensor samples every 10 ms, so the delay report traces the 2 N moment back along the clear rise: a straight line fitted to the samples between min(10 N, 25 % of the pull) and 40 % of the pull, extended down to 2 N (`start_method` `rise`). On ramps slower than 0.4 N/ms it takes the first of 3 samples above 2 N (`crossing`). The server aims the pull at the intended start (`comp_ms`). The difference is in `delay_<stem>.txt` as `timing_error_ms`, per pull, with the recommended Fixed delay. The rope sensor samples every 10 ms, so single pulls scatter about ±5 ms.

**Force reached:** compare `measured_*` with `target_*` during the hold. The delay report gives the `ratio` (measured / asked) per pull. Until the steel shafts are fitted, pulls above the tower limits (`docs/tower-limits.md`) may fall short because a drum slips.

## 6 · Reading it in Python

```python
import json, zipfile, pandas as pd

z = zipfile.ZipFile("S014_KneeStudy_2026-11-19_1430.zip")
name = lambda start: next(n for n in z.namelist() if n.split("/")[-1].startswith(start))
force = pd.read_csv(z.open(name("force_")))
vicon = pd.read_csv(z.open(name("vicon_")))
events = pd.read_csv(z.open(name("events_")))
protocol = json.load(z.open(name("protocol.json")))

pert = events[events.kind == "PERT"].copy()
pert = pert.join(pd.json_normalize(pert.args.map(json.loads)).set_index(pert.index))
for _, p in pert.iterrows():                       # each pull: rope force from 0.2 s before to 1 s after the touch-down
    t0 = p.td_pc
    win = force[(force.pc_s > t0 - 0.2) & (force.pc_s < t0 + 1.0)]
    plates = vicon[(vicon.pc_s > t0 - 0.2) & (vicon.pc_s < t0 + 1.0)]
    print(p["index"], p.angle_deg, p.amplitude_n, win[["measured_A", "measured_B", "measured_C", "measured_D"]].max().round(1).to_dict())
```

In MATLAB: `readtable` reads each CSV; `jsondecode` the `args` column.

## 7 · Things to watch for

- **STOP or FAULT** during a block: `state` turns `ESTOP` / `FAULT`, the block stops (`STUDY` row with the reason); the next block may be in a new recording.
- **Warm-up:** no steps are counted and no pulls are sent in the block's first `warmup_s`; `FS` rows start after it.
- **Gait pattern used anyway** (the page warned it looked wrong): the `STUDY` start row has `gait_override` with the reasons. Check those blocks.
- **Saturation:** `dac_*` at 4095 means the motor gave all it could; the rope force may then fall short.
- **Rest tension:** between pulls each rope holds `baseline_n` (e.g. 4 N); subtract it to get the perturbation force alone.
- Test recordings in `Logs\` have no `PERT` / `FS` rows: only `CMD`, `PSTART`, `PEND`.
