# Bump'em methods guide

How the IBMS Bump'em produces its data: what is measured, how, with which processing, and which choices were made and why. Written for the methods section of a publication and for reviewers' questions. State of 2026-12-02 (server with D67, firmware v1). Every number here is taken from the code, the board's parameters or a measurement on the rig, with its date; values marked **to verify** are not confirmed yet. Decision numbers (D…) point to `docs/DECISIONS.md`, where each has its reason and the alternatives. PDF: `scripts/todo_pdf.sh docs/methods-guide.md docs/methods-guide.pdf "Bump'em methods guide"`.

**For each study, report the values of that session, not the ones here.** Every session zip holds them: `params.json` (board settings), `protocol.json` (blocks), `study.json` (gait patterns), the delay report per recording (`docs/data-guide.md`).

---

## 1 · System

A cable-driven waist perturbation system after the Stanford Bump'em design (Stanford build guide, ICRA 2020; IBMS adaptation: Palanisamy, MSc thesis 2026), around the GRAIL dual-belt treadmill.

| Part | IBMS |
|---|---|
| Towers | 4, around the treadmill: **A left, B front, C right, D back** of the participant; each anchored to the floor with 4 bolts |
| Motor, driver | maxon EC 90 flat (500267, 260 W, 48 V) per tower; maxon ESCON 70/10 in current mode, analog set value **0–3.3 V → 0–20 A** (D55) |
| Drum, rope | printed reel drum, radius 19.05 mm (Stanford CAD; **to verify** with a caliper); Dyneema rope 3 mm |
| Rope force sensor | DYMH-103 tension load cell (100 kg) at the harness end of each rope, Futek IAA100 amplifier |
| Safety link | 21 kg fishing line between rope and load cell: the breakaway (knotted ≈ 100 N, **to verify** by a break test) |
| Harness | waist climbing harness, load cell clipped to it with a carabiner |
| Controller | Teensy 4.1, MCP4728 12-bit DAC to the ESCONs, load cells on its 10-bit ADC |
| Station PC | Python server (`bumpem serve`): gait detection, timing, recording; browser pages for the operator |
| Ground reaction forces | GRAIL treadmill force plates (one per belt), read from Vicon Nexus over the DataStream SDK |

Directions: angles in the Vicon frame, **0° = forward, +90° = left, −90° = right, 180° = backward**, the direction the participant is pulled.

## 2 · Force control (on the Teensy)

Fixed-rate loop every **10 ms** (100 Hz), per tower (`firmware/src/main.ino`):

```
f      = ADC / 1023 × 200 N × gain + offset           measured rope force (calibrated, unfiltered)
i_des  = kp (f_target − f) − kd (f − f_prev) / 10 ms + kff × f_target × rc / kt
DAC    = clamp(i_des / i_full, 0, 1) × 4095            → ESCON current set value
```

| Setting | Value (2026-12-02) | Note |
|---|---|---|
| kp, kd (rest and pulse) | 0.08, 0.2 | lowered from the thesis' 0.24 / 3.5: kd 3.5 made the force flip every sample on the 20 A range (2026-11-20) |
| kff | 0.9 | feedforward; with `rc / kt` = 0.125 A per N it asks ≈ 0.11 A per N |
| rc, kt | 0.01905 m, 0.1524 | as the thesis firmware; kt is a model constant (maxon nominal 0.2268 N·m/A; Stanford measured 0.89 × nominal) |
| i_full | 20 A | current at the DAC's full scale (ESCON setting) |
| Rest tension | **4 N** on every rope between pulls | ropes never go slack while armed |
| Force clamp | target ≤ **79 N** (75 N pull + 4 N rest), in firmware | D56, until the steel shafts are fitted |
| Fault | measured ≥ 195 N for 20 ms → pull aborted, FAULT | |
| Watchdog | no message from the PC for 1 s → pull aborted, rest tension held | |
| Force filter | **none** (`filter_hz` 0): the controller and the recordings use the unfiltered force | |

The board checks the controller values at every Connect and Arm: Arm is refused when `i_full` ≠ 20 or kff > 2 (firmware defaults after a reset; D62).

## 3 · The perturbation

**Shape.** A trapezoid in force above the rest tension, per pull: linear ramp up over `phase1_ms`, hold, linear ramp down over `phase2_ms`; `dur_ms` from the ramp's start to the end of the ramp down. Terms: `docs/knowledge/perturbation_definitions.md`.

**Amplitude.** In newtons or in % body weight (`amplitude` / 100 × mass × 9.81), **above the 4 N rest tension**.

**Direction.** A pull towards angle θ uses the two towers either side of it: tower 1 gets amplitude × cos δ, tower 2 amplitude × sin δ, δ = θ − tower 1's angle (`bumpem/geometry.py`). At 45° each tower pulls 70.7 % of the amplitude; the resulting force has the asked size and direction if both towers deliver their share.

**Perturbation start (D66).** The moment the rope force first exceeds its level just before the pull by **2 N**. Chosen by the lab (2026-12-02, with the literature): the pull is timed so that this moment falls on the chosen gait phase. **End**: the same threshold on the way down.

**Force delivered.** The rope force follows the target with a delay and does not always reach it:

| Measured (tower A, fixed anchor or a weight, today's gains) | |
|---|---|
| Plateau / target (30 N pulls, 2026-12-02) | 0.87–0.99 (20 ms ramps overshoot to ~35 N and ring at ~20 Hz on a weight) |
| 50 N pull (2026-11-20) | hold 53.6 N for 54 N asked, start peak 72 N in the first ~100 ms |
| 150 ms ramp, 400 ms pull at 30 N | reaches only ~74 % before the ramp down starts |

Report the force actually measured (`measured_*`), not the asked one. **Tower limits until the steel shafts are fitted** (`docs/tower-limits.md`): A, B, D ≤ 50 N, C ≤ 20 N per pull; above ~75 N drums slip on their aluminium shafts (C and D confirmed, 2026-11-20). Tower D slipped at 40 N on 2026-12-02 (26 % of the force arrived): **exclude D until it is repaired**.

## 4 · What is measured

| Signal | Sensor → file | Rate | Resolution | Processing |
|---|---|---|---|---|
| Rope force per tower | load cell → IAA100 → Teensy ADC → `force_*.csv` `measured_*` | 100 Hz (every loop) | 0.2 N (10-bit over 200 N; gain per sensor) | calibrated on the board, **not filtered** |
| Asked force, motor command | `target_*`, `dac_*` (0–4095 = 0–20 A) | 100 Hz | | |
| Vertical ground reaction force per belt | GRAIL plates → Nexus → DataStream → `vicon_*.csv` `Fz_*` | **1000 Hz** (100 frames/s × 10 subsamples) | as Nexus delivers | sign flipped so standing = + body weight (D40); **no filtering in Bump'em**; Nexus's own force-plate settings: **to verify and report** |
| Events (pulls, steps, settings, checks) | server → `events_*.csv` | | | |

**Calibration of the rope sensors (D42, D43).** Each sensor with hung weights (tare + ≥ 3 weights), straight line through the tare; gains of 2026-11-03: A 1.013, B 2.075, C 0.953, D 0.998. Zero offsets set with the ropes on and slack (`Zero sensors`) after any rope or sensor change; current offsets A −1.80, B −0.30, C −0.51, D −2.28 N.

**Plate zero (D63).** Zeroed in Nexus; before every study the server checks 1 s with the treadmill empty: each plate's mean within ±10 N and no sample above 30 N, else the study cannot start. The result is in the events file (`ZERO`).

**Displayed vs recorded.** The pages show medians of 5 board samples (D39); the files always keep every raw sample.

## 5 · Clocks and synchronisation (D49)

Board and Vicon each have their own clock. The server maps both onto one clock, the station PC's (`pc_s`, seconds since the server started), continuously: per 1 s of device time the least-delayed arrival is kept, and a straight line through the last 60 s gives offset and drift. A study cannot start unless both mappings are in sync (span ≥ 5 s, jitter ≤ 2 ms board / ≤ 5 ms Vicon, data ≤ 200 ms old, no Vicon frame lost in 10 s); the check is written to the events file (`SYNC`).

| Uncertainty | Size | How handled |
|---|---|---|
| Plate sample times | jitter ~0.1–1 ms | Vicon's own latency estimate per frame (`latency_ms`, ~4.4 ms) is subtracted for real time |
| Board sample times | the 10 ms loop; offset of the mapping varies ±5–10 ms between recordings | the start is traced between samples (D67); timing errors are judged as medians over many pulls |

## 6 · Gait events (from the plates only)

**Walking (D45, D60).** Per belt plate, with hysteresis: touch-down when Fz rises above `td_n` and stays there **5 ms**; foot-off when it falls below `fo_n`. Thresholds from the participant's own swing noise in the gait-pattern recording: `td_n` = swing mean + max(6 SD, 20 N), `fo_n` = swing mean + max(3 SD, 10 N), never above 100 / 25 N (the lab's SLAP script); kept only if they find the same touch-downs as 100 / 25 N (± 1 per side). A rise within 150 ms of the plate's foot-off is the same contact. A foot landing on a belt still loaded by the other foot (stepping across the middle) is found by its rise of **30 % of body weight within 30 ms**, at least 150 ms after that belt's touch-down; its side comes from the left / right alternation.

**Running (D57).** On the **sum of both belts** (flight phase between every step): touch-down at 25 % body weight, foot-off at 10 %, a touch-down counts after 20 ms above; side from the shift of force towards the left belt (> 0.15 change of the left share), else alternating.

**Time of a touch-down.** The sample where Fz crosses the threshold (1 ms resolution), on the Vicon frame clock, not when the PC received it.

**Gait pattern (per participant and speed).** 20 s of steady walking or running before each speed: stride (touch-down → touch-down, strides within 0.5–1.5 × the median) and stance (touch-down → foot-off) per side, ≥ 5 strides per side. Start is refused when they do not fit the mode (walking stride 0.7–1.8 s, contact 0.35–1.5 s; running 0.45–1.0 s, 0.08–0.4 s), unless the operator uses it anyway, which is written to the file with the reasons (D61). A **gait check** page shows the detection live with a clock for a high-speed video check (D58).

## 7 · When a pull is sent

1. **Which step.** Steps are counted (both feet) after the block's warm-up. A pull is due after its gap in steps (from the saved pattern, D50), and is sent at the next touch-down of the trigger side.
2. **Which moment.** Phase = `gait_phase_pct` % of that side's **mean** stance (touch-down → foot-off) or stride (touch-down → touch-down) from the gait pattern.
3. **Delay compensation (D66).** The board waits

   wait = phase − age of the touch-down − (Vicon latency + Fixed delay + ramp part)

   - age of the touch-down: on the PC clock when the pull is sent (detection time included);
   - Vicon latency: live median of the frames' own estimate;
   - Fixed delay: server sends → rope force starts, without the ramp: **16 ms**, measured on tower A with a 12 kg weight on a force plate (D65: the plate's force reaches x % of its plateau at ≈ 16 ms + x × ramp; ramps 20 / 50 / 150 ms, 30 N);
   - ramp part: `phase1_ms` × min(1, 2 N / force of the strongest tower) = the ramp's time to 2 N.

   If the moment has already passed, the pull aims at the same phase of that side's next contact. Each pull's parts are logged (`vicon_ms`, `fixed_ms`, `ramp_ms`, `comp_ms`).
4. **Check after each block.** The delay report compares each pull's measured start with the intended one (real touch-down + phase) and recommends a Fixed delay (median error added). The Fixed delay depends on the controller gains and on what the rope pulls: **confirm it with the first block of every study**, and re-measure after any change of gains.

**Expected accuracy (2026-12-02):** pull-to-pull scatter of the start **±4–6 ms** (10 ms board loop, rope and body). The stance of the pulled step itself varies: walking at 1.7 m/s, 573 ± 19 ms against a predicted 564–573 ms, so a fixed phase in ms lands at ±3.5 % of the actual stance. Neither can be compensated in advance; report the phase **actually achieved** per pull (start relative to that step's real touch-down and foot-off, from the plate files).

## 8 · Processing for analysis

- **Start of each pull (D67).** The 2 N moment on the strongest tower's rope force, against its level of the 100 ms before the board starts the pull, traced back along the clear rise: a least-squares line through the samples between min(10 N, 25 % of the pull) and 40 % of the pull, extended to 2 N. Ramps slower than 0.4 N/ms: the first of 3 samples above 2 N. Checked against the plate (1 ms) on tower A: scatter 2.3 / 4.9 ms (20 / 50 ms ramps) vs 3.5 / 6.5 ms with the first crossing. Why not a higher threshold: a walking person moves the rope by ±1.7 N on their own (running ±2.9 N); 5 N would change the definition and move the start ~10 ms later.
- **Timing error** = measured start − (touch-down − Vicon latency + phase); per pull in the delay report.
- **Force reached** = mean measured force over the hold (from ramp end + 50 ms to the start of the ramp down) / asked amplitude.
- **No filtering** is applied anywhere in Bump'em. Any filter used in the analysis (type, order, cut-off, zero-phase or not) belongs in the methods and must be applied to both rope and plate data alike when they are compared in time.
- Files and columns: `docs/data-guide.md`.

## 9 · Safety measures (for the ethics application)

- GRAIL treadmill e-stop as the primary stop; STOP button / Esc key on every page (drivers off at once); stop order: treadmill first.
- Firmware force clamp (79 N), over-force fault (195 N), watchdog (1 s), rest tension held when the PC is lost.
- Mechanical breakaway per rope (fishing line, see §1). The thesis also names an overhead fall-arrest harness: **to verify** that it is used at IBMS.
- Touch covers on the 48 V and 24 V supplies (D59).
- **Open before participants (TODO §1):** the Bump'em's own hardware e-stop, wired and tested; steel shafts; a check that a lost or unplugged force sensor stops the tower (today the board would read 0 N and pull harder, up to the clamp).

## 10 · Choices to state in a paper

| Choice | What we did | Why (decision) |
|---|---|---|
| Perturbation start | rope force +2 N over its pre-pull level | lab definition with the literature (D66) |
| Timing reference | % of the participant's mean stance or stride from a 20 s gait pattern per speed | steps vary; the current step's length is unknown in advance (D44, D50) |
| Delay compensation | Vicon latency + fixed 16 ms + ramp to 2 N | measured on a force plate (D65, D66) |
| Event detection | plate thresholds from the participant's swing noise; walking per belt with cross-over detection; running on the belt sum | D45, D57, D60 |
| Rest tension | 4 N on all ropes | ropes stay straight and the start is sharp |
| Pull limits | ≤ 50 N (A, B, D), ≤ 20 N (C) | drum slip on aluminium shafts (D56) |
| Controller gains | kp 0.08, kd 0.2, kff 0.9, 20 A range | the thesis gains oscillated on the 20 A range (D55) |
| No online filtering | raw rope and plate forces in every file | analysis chooses and reports its filter |
| Plate check | empty plates within ±10 N before a study | D63 |
| Clocks | all data on the station PC clock, sync check at Start | D49 |

## 11 · Limitations to report

1. Rope force sampled at 100 Hz (10 ms): the start is interpolated, single pulls scatter ±4–6 ms.
2. The Fixed delay (16 ms) was measured on a weight, tower A only; towers B–D and a person in the harness are confirmed per study by the delay report.
3. The force reached depends on the tower (shaft slip) and on the ramp: report measured forces.
4. Diagonal pulls rely on both towers delivering their share; their resulting direction is not measured (no Fx / Fy recorded from the plates, D31).
5. Running detection on the summed belts assumes the left foot lands further left than the right; not yet validated on a recording with the current detector.
6. Nexus's force-plate processing (filters, thresholds) is outside Bump'em: **to verify** and report.

## 12 · Checklist for the methods section

From each session zip: participant mass (`protocol.json`), blocks (speed, amplitude, directions, ramps, phase and its reference), gait patterns per speed (`study.json`), board settings (`params.json`: gains, rest tension, limits, calibration), the Fixed delay used and the timing error per block (delay report), pulls excluded and why (STOP, FAULT, a gait pattern used anyway: events file).
