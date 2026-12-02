# Bump'em operator guide

How to run Bump'em on the lab PC, from switching on to packing up. For the people who run tests and studies; how the system is built is in the handbook (`docs/handbook/`). State of 2026-11-30. PDF: `scripts/todo_pdf.sh docs/operator-guide.md docs/operator-guide.pdf "Bump'em operator guide"` (also in every lab bundle).

**The rules that never change**

- The **GRAIL treadmill e-stop** is the primary stop. **STOP** (red button, or the **Esc** key, on every page) and **Release** both drop the rope tension: **stop the treadmill first**, unless it is an emergency.
- **No person in the harness until the Bump'em e-stop is wired and tested** (`docs/TODO.md`, section 1).
- **Force limits until the steel shafts are in** (`docs/tower-limits.pdf`): towers A, B, D at most **50 N** per pull, tower C at most **20 N**; the board refuses more than 75 N. The pages warn above 50 N.
- First pulls after any change: **nobody attached**, ropes on a solid anchor.
- Participant IDs only (e.g. `S014`), **never names**: the ID ends up in every file name.

---

## 1 · Switch on

1. Lab PC on. Teensy on USB.
2. **24 V on** (the four amplifiers), then **48 V on** (the four motor drivers). 24 V must come first: without the amplifiers the board reads 0 N and would push the current up.
3. Nexus running and live (for the force plates). D-Flow: look only, change nothing.
4. In the `BumpemLab` folder double-click **`start_server.bat`**. A black window opens (the server: leave it open) and the browser opens the home page `http://127.0.0.1:8000/ui/`.
5. A **red line** under the page title means something is missing (Teensy not found, Vicon not connected, board values wrong): it says what and retries every 5 s. Fix the cause; the line goes away by itself.

**The home page**

| Tile | Page | For |
|---|---|---|
| Create a pattern | BumpemPattern | the sequence of directions and step gaps every participant gets |
| Set up a study | BumpemSetUp | participant, blocks, speeds, forces; then **Start the study** |
| Run the study | BumpemActivation | the study, step by step |
| Test pulls | BumpemTest | single pulls, board settings, sensor zero |
| Delay test | BumpemDelay | how fast and how strong each tower pulls (report) |
| Gait check | BumpemGaitCheck | step detection live, for a video check |
| Calibrate sensors | calibrate | load cells with weights |
| Motor test | testing | one open-loop pull per motor (only with `bumpem serve --testing`) |

Every field has a **?** next to it: hover or tap it for what the field means, often with a picture.

## 2 · Test pulls (BumpemTest)

The page shows one step at a time on the left (vertical tabs, ✓ done when finished), the rope forces and the plate forces always on the right. **Next** opens the step below.

1. **Connect:** board (COM3) and Vicon are usually connected already by `start_server.bat`.
2. **Check settings:** the line at the top must be green: `i_full 20 A · kff 0.9 · …` If it is red, Arm is blocked: Disconnect and Connect (writes the saved settings), or ask. With the ropes **on and slack**: **Zero sensors**, then **Save as default** (after any rope or sensor change).
3. **Arm & record:** ropes on the anchor or the harness, everyone clear. **Arm** holds 4 N on every rope. Type a label (e.g. `pull_A_20N`), **Record**.
4. **Pull:** pick the direction on the dial (0° front, +90° left, −90° right, 180° back; grey = no tower can pull that way), the amplitude (within the limits above), **Perturb now**. The result line says which towers pulled how much.
5. **Finish:** **Stop rec** (big blue button), then with the treadmill stopped **Release…** (top right). The files are in `BumpemServer\Logs\`.

## 3 · A study (BumpemSetUp → BumpemActivation)

**Prepare (BumpemSetUp)**

1. Either **Import saved study** (pick one in the list beside it first: same blocks, new participant), **Import CSV / JSON** (a protocol file; **Download template** gives the format), or **New** and fill it in.
2. Fill in the participant: ID (never a name), mass, height.
3. Check each section and press **Confirm** on it. Any edit needs a new Confirm.
4. **Start the study**: opens BumpemActivation with this protocol.

**Run (BumpemActivation)**: six steps; the step bar shows ✓ as you go.

1. **Connect:** board, Vicon, which plate is the left belt; the line must say `Protocol loaded`.
2. **Zero plates:** treadmill empty, nobody on it. Zero both plates **in Nexus**, tick **Plates zeroed in Nexus**, press **Check empty plates**: ✓ when each plate reads within ±10 N. Start stays off until this passes (once per Vicon connection).
3. **Arm:** participant in the harness, ropes attached. **Arm** holds the rest tension and starts the recording.
4. **Gait pattern:** treadmill at the speed shown, participant walking or running steadily. **Record gait pattern** (20 s). If the result does not look like the participant's mode (wrong speed, wrong mode, plates swapped), the page says why: record it again, or tick **Use this gait pattern anyway** (written to the files). Needed again before each block at a new speed. If the button stays grey, the line under it says why.
5. **Run blocks:** the clock line must say `in sync ✓`. **Fixed delay** 16 ms (or the value the last delay report recommended); the server adds the Vicon latency and each block's ramp itself, so the rope force starts (2 N above rest) at the chosen phase. **Start the study**. The progress line counts the pulls; **Stop perturbations** pauses (Start again resumes). After a block: new speed → back to step 4 (the button says so), then Start the next block.
6. **Finish:** stop the treadmill, then **Release…**: ropes ramp to 0 N and the recording stops. When all blocks are done the **session zip** is saved by itself in `BumpemLab\Sessions\`; otherwise press **Save session zip**. Still recording (e.g. after STOP)? The big blue **Stop rec** here.

## 4 · Other checks

- **Gait check** (home tile): mode, mass, the study's phase, tick **Also record**, **Start check**. Shows each foot's touch-down and foot-off live with a clock to film together with the participant (120–240 fps). The summary counts steps across the middle of the treadmill.
- **Delay test** (home tile): ropes on the anchor, nobody attached. Pick towers, forces (10 / 20 N), rounds; **Arm**, **Run test**. The report (download it as .html) gives start delay, rise time and how much of the asked force each tower delivers.
- **Calibrate sensors** (home tile): per sensor tare with the empty hook, then 3+ weights; download the CSV; close the server, double-click `apply_calibration.bat`, start the server, Zero sensors, Save as default.

## 5 · Switch off

1. Treadmill stopped. **Release** (or the board is already DISARMED after a study).
2. Close the browser tab; close the black server window.
3. **48 V off**, then **24 V off**, then unplug USB if needed.

## 6 · Where the files are

| What | Where |
|---|---|
| Recordings (rope forces, events, plates, delay reports) | `BumpemLab\BumpemServer\Logs\` |
| One zip per study session (recordings + protocol + settings + errors) | `BumpemLab\Sessions\` |
| Saved patterns | `BumpemLab\BumpemServer\patterns\` |
| The board settings written at every Connect | `BumpemLab\BumpemServer\settings.json` |
| Old code after an update (rollback) | `BumpemLab\backup\<date_time>\` |

What is in the files and how to analyse them: `DATA_GUIDE.pdf` (`docs/data-guide.md`).

## 7 · When something goes wrong

| What you see | Do |
|---|---|
| Red line "Teensy … not connected" | USB cable; the right COM port in `start_server.bat`; replug the Teensy. The server retries by itself |
| Red line "Board control values wrong, Arm is blocked" | the board is on its default values (after a reset): Disconnect and Connect; if it stays red, do not pull, ask |
| Board shows **FAULT** | a rope went over the fault force or a sensor reads wrong: everyone clear, **Clear fault**, look at the forces before pulling again |
| Board shows **ESTOP** | STOP was pressed (or the link was lost): check, then Arm again |
| A pull is much weaker than asked | above the tower's limit, or a drum slipping on its shaft (marker check): stay within the limits |
| "Check the empty plates first" at Start | step 2 of the study page |
| Page looks old after an update | Ctrl + Shift + R |
| Anything else | double-click **`collect_for_claude.bat`**: it zips the logs, settings and the server's state into `ForClaude_<date_time>.zip`; bring it on the USB stick |

## 8 · Updates

A new version comes as `BumpemUpdate_<date>.zip` from the Mac. Close the server window. Unzip, double-click **`update.bat`** in the unzipped folder, answer **Y**. It keeps the settings, calibration, Logs, patterns and Sessions, and keeps the old code in `backup\`. Then `start_server.bat` and Ctrl + Shift + R in the browser. Details and rollback: `README.txt` in the bundle.
