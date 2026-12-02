# To do

Ordered by **urgency**: finish a section before the one below it matters. Rewritten 2026-11-27 with step-by-step instructions.
Each item: what and why, the steps, and **Done when**. Tick items off and tell Claude what you found, so `STATUS.md` stays current. PDF of this file: `scripts/todo_pdf.sh` → `docs/todo.pdf`.

**Danger:** 🔴 injury or burnt hardware if skipped / done wrong · 🟠 damaged electronics or misleading data · 🟡 small data error · 🟢 low.
**Needs:** `lab` (at the treadmill) · `subject` (a person on the treadmill) · `parts` · `electrician` / `supervisor` · `Mac` (no lab) · `Claude`.
**status?** = no result recorded yet: tell Claude whether it is done.

---

## Works now (2026-11-27)
- **Lab PC:** `BumpemUpdate_2026-11-25_1042` installed; calibration applied and saved; Vicon `192.168.1.60:801`, clocks in sync.
- **All four towers pull** on the 20 A range (kff 0.9, kp 0.08, kd 0.2); limits until the steel shafts: A, B, D ≤ 50 N, C ≤ 20 N (`docs/tower-limits.pdf`).
- **Walking study** worked on 2026-11-19 (stride ≈ 950 ms, pulls at the set phase); running step detection fixed on the summed belts (D57).
- **Done on the Mac, not yet on the lab PC (next update):** walking steps across the middle (D60), Start refused on an odd gait pattern (D61), automatic kff / `i_full` check (D62), empty-plate check (D63), session zips in `BumpemLab\Sessions` (D64), step-by-step pages (U35–U37).

## 1 · 🔴 Safety: before anyone is in the harness again
Studies with a person ran on 2026-11-19 **without the e-stop**. Do this section before the next participant.
- [ ] 🔴 **Buy the e-stop parts.** The two-box e-stop plugs into each 48 V supply's CN501 socket, which needs its own connector · `parts`
  1. Per RSP-2000 (4): 1 × Hirose **DF11-12DS-2C** housing + DF11 crimp terminals (or ready-crimped DF11 leads). Reichelt or Mouser; the makerspace probably has none.
  2. Two e-stop boxes with a normally-closed contact, wire for 4 runs (box → supply), heat-shrink. List and drawing: `docs/makerspace-list.md`.
  3. Done when: all parts are in the lab.
- [ ] 🔴 **Technician's OK for the two-box e-stop** before wiring it: it is not fail-safe (a cut wire = the button does nothing) · `supervisor`
  1. Show the technician `docs/makerspace-list.md` (e-stop part) and ask: two boxes as drawn, or something they prefer?
  2. Done when: they agree (note the date and name in STATUS).
- [ ] 🔴 **Wire the e-stop** (two-box version, chosen 2026-11-16) · `lab` `parts`
  1. All supplies off, power strips unplugged.
  2. Box 1 → supplies A and B, box 2 → supplies C and D: on each supply, CN501 **pin 7 and pin 11** through the box's contact.
  3. Mount both boxes side by side where the operator stands; label them **PRESS BOTH**.
  4. Done when: the test below passes.
- [ ] 🔴 **Test the e-stop before every session** · `lab`
  1. 48 V on, every ESCON's LED on.
  2. Press both buttons: every ESCON LED goes off.
  3. Release them: the LEDs come back.
  4. Done when: it works on all four towers. If one stays on: do not run the session.
- [ ] 🔴 **Electrician visit** (breakers, cover on the 24 V supply's 230 V terminals, earth to the chopper on tower B, mains side of the 48 V supplies) · `electrician` · status?
  1. Give the electrician `docs/electrician/power-requirements-de.pdf` (German) or `power-requirements.pdf`.
  2. Ask how many 16 A breakers serve the sockets used (one power strip per tower, each in its own wall socket), and to fit the terminal covers and the earth wire.
  3. Done when: they have signed off; note what they changed.
- [ ] 🔴 **Electrical safety inspection (DGUV V3)** of the four towers · `supervisor` · status?
  1. Ask your supervisor whether the lab needs it for this setup and who books it.
  2. Done when: inspected (sticker / report) or the supervisor says it is not needed.
- [ ] 🔴 **Tower B: chopper → ESCON cable** with the right wire · `lab` `parts` · status?
  1. Power off. Replace the 14 AWG wire with **1.5 mm² fine-stranded** wire with **insulated ferrules** on both ends.
  2. Pull on each end gently: nothing moves in the terminal.
  3. Done when: fitted; tell Claude (status).
- [ ] 🔴 **Supply touch covers** (D59): first set printed and fits (user, 2026-12-01); print 3 more sets · `parts` `lab` `supervisor`
  0. **Next:** ask the print coordinator for 3 more sets from the same zip (no changes needed).
  1. The print coordinator has `hardware/enclosures/out/bumpem_psu_covers.zip` (3 parts, README inside). Ask the technician whether printed PETG / ASA is fine next to 230 V, or flame-retardant filament.
  2. Buy 12 × M6 × 16 button-head screws and 12 slot-10 **drop-in** T-nuts per tower.
  3. First set: power strip unplugged. Slide the 48 V halves on (half 1's lip into half 2), screw each to the two side faces; then the 24 V cover.
  4. Check: cables pass the 50 × 30 mm openings without pulling; the 24 V cover clears the IAA100; no gap a finger fits in.
  5. ~~Tell Claude what does not fit~~: fits as printed (2026-12-01). Print and fit 3 more sets.
  6. Done when: all four towers covered.

## 2 · Next lab visit
- [x] **Delay vs ramp: 3 plate delay tests on tower A** (done 2026-12-02: 16 ms + ramp; reference = force start 2 N; compensation built, D66) · `lab`
  1. Same setup as 2026-12-02 15:23: 12 kg weight on one plate only, rope from A sloping down ~30–45°, rope at ~4 N after Arm, Vicon connected the whole time.
  2. Delay test: only A, Forces `30`, Rounds `10`, Pull duration `400`. Run it three times with **Ramp `20`**, **`50`**, **`150`** ms.
  3. Upload the three sets of `force_` / `events_` / `vicon_` CSVs (to `tests/`).
  4. Decide which moment the gait phase means: force **start** (lab definition, baseline + 2 N), **half** force or **full** force.
  5. Done when: Claude has the three runs and the decision; then Claude builds the compensation (fixed delay + ramp part per block).
- [ ] 🟠 **Plate delay test** (D65): how long from sending a pull to it arriving · `lab`
  1. Treadmill stopped and off. Nexus live, plates zeroed in Nexus, Vicon connected (red line gone).
  2. A 10–20 kg weight on one plate, near the middle. Tie one tower's rope to it (the rope must slope down to the weight: the pull then lifts it a little). Nobody on the treadmill or in the rope line.
  3. Home → **Delay test**: only that tower ticked, Forces `20`, Rounds `10`, the rest as it is. Tick the safety line, **Arm**, **Run test**.
  4. Watch the weight: it must not slide or tip. If it does, a heavier weight.
  5. Double-click `collect_for_claude.bat`, bring the `ForClaude_<date_time>.zip` (or upload it to Claude).
  6. Done when: Claude has the zip. Repeat for the other towers if the first looks good.
- [ ] 🟠 **Install the next update** (all of "Done on the Mac" above) · `Claude` `lab`
  1. ~~Claude builds it~~ built 2026-12-02: `bumpemInstallation/BumpemUpdate_2026-12-02_1559.zip` (server 2ce9e87, UI 6c3eb7d; delay compensation with Fixed delay 16 ms, start traced back along the rise, CSV downloads on the delay report, plate delay test with live plate plot, data guide, refuse-Start, control check, empty-plate check, Sessions folder, flow pages). Copy it to the USB stick.
  2. Lab PC: close the server window, unzip, double-click `update.bat`, answer Y. It also creates `BumpemLab\Sessions` and moves the old session zips there.
  3. Double-click `start_server.bat`; in the browser Ctrl + Shift + R.
  4. Done when: no red line on the page about the board's control values (kff / `i_full`), and Test step 2 shows ✓.
- [ ] 🟠 **Zero the rope sensors after any rope or sensor change** · `lab`
  1. Ropes on and slack, board DISARMED: BumpemTest step 2 → Zero sensors → Save as default.
  2. Done when: all four read about 0 N with the ropes slack.
- [ ] 🟠 **Rope wound neatly after any rope change** (C jumped 0–15 N while holding on 2026-11-20 because of crossed turns) · `lab`
  1. Power off. Look at each drum: turns side by side, none crossing.
  2. If crossed: unwind by hand and rewind evenly under light tension.
  3. Done when: all four drums neat.
- [ ] 🟠 **Tell Claude the results of 2026-11-25** (marker check B + D, rope paths B + C) · `lab`
  1. Marker check: did the line move on B or D (yes / no, how far)?
  2. Rope paths: did B or C feel stiffer than A / D by hand; any rubbing spot or loose drum bolt?
  3. Done when: written in STATUS.
- [ ] 🔴 **No high-force pulls on C, D slips too: wait for the steel shafts** (section 4). Until then: C ≤ 20 N, A / B / D ≤ 50 N (`docs/tower-limits.pdf`) · `lab`
  1. Before each study: check every block's force in BumpemSetUp (the ⚠ appears above 50 N per rope).
  2. Done when: the shafts are in and tested.
- [ ] 🟠 **Video check of the step detection** (D57, D58, D60) · `lab` `subject`
  1. Home → Gait check. Walking first: participant's mass, the study's phase, tick **Also record**, Start.
  2. Film the participant's feet and the screen together at 120–240 fps (phone slow motion) for 1 minute.
  3. Same for running.
  4. In the video: for 10 steps, the frame where each foot lands / lifts vs the clock on screen; left / right right? Steps across the middle counted?
  5. Send Claude the timings and the events CSV (in `BumpemServer\Logs`).
  6. Done when: Claude confirms timing within ~20 ms and sides right.
- [ ] 🟠 **Start overshoot on a solid anchor** (wobbly anchor 2026-11-20: 50 N → 72 N peak, 100 N → 144 N peak) · `lab`
  1. Tie tower A's rope to a load-rated point (not the frame that flexes). Nobody attached.
  2. BumpemTest step 2: Max force 110 N, Apply (do not Save as default). Step 3: Arm, Record. Step 4: pull 50 N × 400 ms, then 100 N, both towards A only.
  3. Step 2: Max force back to 79 N, Apply.
  4. Stop rec; send Claude the force CSV.
  5. Done when: Claude says whether the peak was the anchor (gone now) or needs tuning.
- [ ] 🟠 **C's force flips 17 ↔ 27 N every 10 ms at 20 N** (A is calm) · `lab`
  1. Power off: check C's rope seating on the drum and pulley, the rope's knot at the anchor, the drum on its shaft (marker).
  2. Pull 20 N on C again, Record; send the CSV.
  3. Done when: the flipping is gone or Claude has the cause.
- [ ] 🟠 **Delay test with the 20 A settings** · `lab`
  1. Ropes on the anchor, nobody attached. Home → Delay test: all towers, 10 and 20 N, 2 rounds.
  2. Save the report (.html) and send it to Claude.
  3. Done when: the ratio is about 0.85–1.0 on every tower (or Claude has adjusted kff).
- [ ] 🟠 **Rope tension between pulls** (6.5–9 N for 5 N on 2026-11-19 with kff 5.5; B slack < 1 N 3–4 % of the time) · `lab` `Claude`
  1. With the new settings: Arm with the baseline, Record 60 s of walking with no pulls.
  2. Send the force CSV; Claude checks the rest tension and B's slack.
  3. Done when: rest within ±2 N of the baseline, no slack.
- [ ] 🟢 **Fixed delay with a person** (D66) · `lab`
  1. At Start leave **Fixed delay 16 ms** (measured with a 12 kg weight; the server adds the Vicon latency and the ramp).
  2. After the first block: open the delay report (Finish step / the recording's link), type its **recommended Fixed delay** next to Start for the next block.
  3. Done when: the report's timing error is within ±10 ms (the rope sensor's 10 ms samples limit it to about ±5 ms per pull).
- [ ] 🟢 **Amplifier range per tower** (the IAA100 output must stay ≤ 3.3 V, the Teensy's input) · `lab`
  1. Multimeter on one IAA100's output; pull that rope hard by hand (or a 75 N test pull on the anchor).
  2. Done when: ≤ 3.3 V on all four; note the values.
- [ ] 🟢 **Rope-force noise** for the oversampling decision (D39) · `lab`
  1. Arm, Record 30 s at rest, then one 20 N pull; send the force CSV.
  2. Done when: Claude has decided on oversampling.

## 3 · Software (Claude, on the Mac)
- [ ] 🟠 **Participant ID must contain a digit** (2026-11-19: "Carlo" ended up in every file name) · `Claude`
  1. Server: refuse a `subject_id` without a digit (API.md first); BumpemSetUp says why.
  2. Done when: "Carlo" is refused, "S014" accepted.
- [ ] 🟢 **Delay report fixes** · `Claude`
  1. Scatter: from the spread of real pulls instead of adding each part's worst case.
  2. Command delay below the clock's resolution: show "< 2 ms", not negatives.
  3. Lag: hidden when the pull reaches < 80 % of the target.
  4. Header: kff, kp, kd, `i_full`, Max force of the recording.
- [ ] 🟢 **Log foot strikes during the warm-up** (foot-offs are; counts 172 vs 234 looked wrong) · `Claude`
- [ ] 🟢 **Plate and board data up to 15 ms late on the lab PC:** Windows' 15.6 ms timer? Check and fix if so · `Claude`
- [ ] 🟢 **Decide on the firmware:** oversampling (D39), boot with `ch_D = 1` (PROTOCOL.md first, re-flash only after your OK) · `Claude`
- [ ] 🟢 **Fix the DAC rows** in `hardware/carrier/gen_carrier.py` before any new board order (D52) · `Claude`
- [ ] 🟢 **Soldering guide to as-built** (1 MΩ in the D1–D4 places, R5–R8 empty) · `Claude`
- [ ] 🟢 **Push both repos** (last pushed 2026-11-25; 10 + 11 commits since) · `Mac`
  1. In the terminal: `git -C ~/Documents/IBMS_Offenburg/IBMS_Bumpem/BumpemServer push` and the same for `BumpemUI`.

## 4 · Hardware finish
- [ ] 🔴 **Steel drive shafts for all four towers** (aluminium shafts slip on the 20 A range: C at 75 N, D at 100 N, B creeps at 120 N) · `parts` `lab` `supervisor`
  1. **Measure** one shaft with a caliper: diameter (9.52–9.53 mm = 3/8 in, or 10.00 mm = metric), length (Stanford: 76.2 mm), the collar's and bearing's bore. Tell Claude.
  2. **Quote, ready cut (preferred):** 4 + 2 spare × 3/8" × 76.2 mm, hardened and ground, h6 / Class L, ends chamfered: [PBC Linear Europe](https://www.pbclinear.eu/product/linear-shafting/), [Thomson 3/8 L CTL](https://www.thomsonlinear.com/en/product/3/8%20L), [metallstore.de](https://www.metallstore.de/stahl/1.1213-gehaertete-praezisionswelle-cf53/) (ask for Zuschnitt). Order through the lab's purchasing.
  3. **Or a 1 m rod** (CF53, h6, 9.525 mm: [metallstore.de](https://www.metallstore.de/stahl/1.1213-gehaertete-praezisionswelle-cf53/), [grafe-shop.de](https://www.grafe-shop.de/index.php?view=overview&categories_catid=1156)): cut with an abrasive cut-off wheel (hardened: no hacksaw) in the workshop, deburr.
  4. **Fit** each (`hardware/motor_unit/disassembly-guide.pdf`, `collar-fix-manual.pdf`): clean the bore, clamp the collar tight, blue threadlocker, check the drum screws.
  5. **Test** on a solid anchor: marker line across shaft, collar and drum; pulls at 50 / 100 / 150 N; the line must not move and the force must not fade over the hold.
  6. Done when: all four pass; Claude raises the study limits.
- [ ] 🟢 **Reprint the carrier plate** (19 mm standoffs for the DAC underneath) · `parts`
  1. Print `hardware/enclosures/out/carrier_plate.stl` (PETG / ASA, flat, key side down); 4 × M3 × 25 + M3 nuts.
  2. Done when: the board sits on it with the DAC plugged in from below.
- [ ] 🟢 **Tower B: old ESCON and load cell** · `supervisor`
  1. Label the old ESCON "faulty: USB + enable".
  2. Decide: keep B's 200 kg load cell (noisier) or buy a 100 kg DYMH-103 like the others.
- [ ] 🟢 **Measure the geometry** (the pull directions assume towers at 0 / 90 / 180 / −90° and horizontal ropes) · `lab`
  1. Tape measure: each tower's distance and angle from the treadmill centre; rope height at the tower and the harness height.
  2. Send Claude the numbers (photo of a sketch is fine).

## Later · optional: treadmill speed + start / stop from Bump'em (D-Flow app) · not started
Handoff with the whole plan, draft protocol and Lua script: `docs/treadmill-plan.md`. In this order, once we decide to.
- [ ] 🟢 **Step 1, look only on the D-Flow PC** · `lab`
  1. Photos of: Help → About (D-Flow version); the module list (every category; is there a network / UDP module?); the Treadmill module's inputs and outputs; the D-Flow install folder (search `socket`, `lua`, `core.dll`).
  2. Send them to Claude; Claude picks the route.
- [ ] 🟢 If LuaSocket would have to be added: OK of whoever is responsible for the D-Flow PC · `supervisor`
- [ ] 🟢 Step 2: API.md → server (`/treadmill`, UDP, max speed, Release refused while belts move) → UI; fake D-Flow for tests · `Claude`
- [ ] 🔴 Step 3: new D-Flow application (Script → Treadmill module), existing applications unchanged · `lab`
- [ ] 🔴 Step 4: first tests with **nobody on the treadmill**, someone at the GRAIL e-stop: 0.5 m/s, start / stop, left ≠ right, cable unplugged → belts ramp to a stop · `lab`

## Later · optional: hardware clock sync (Vicon ↔ Teensy)
- [ ] 🟢 **Vicon sync output** · `supervisor` `Claude`
  1. Ask which sync output Vicon has (voltage, connector) and whether it may be used.
  2. Claude: Teensy pin 2 is free (3.3 V max: a divider for 5 V).

## Done (recent first)
- [x] Step-by-step pages approved, classic pages removed (2026-11-30)
- [x] Sessions folder `BumpemLab\Sessions` (D64); step-by-step Test and Activation pages with vertical tabs (U35–U37); empty-plate check (D63); kff / `i_full` check (D62) (2026-11-27, Mac)
- [x] Start refused on an odd gait pattern (D61); walking steps across the middle (D60); lab week guide removed (2026-11-25)
- [x] Ticked on the checklist 2026-11-25: 20 A settings seen on the lab PC's page (kff 0.9, `i_full` 20 …), sensors zeroed, ropes wound neatly, both repos pushed, `open_loop_test.sh` edit settled, the STOP 51 s into the 2026-11-19 running recording answered (no note)
- [x] Lab PC 2026-11-25: update installed, calibration applied (gains 1.013 / 2.075 / 0.953 / 0.998, max 196 / fault 200 N), plates zeroed, marker check B + D, rope paths B + C, ceiling test on each tower (same as 2026-11-20)
- [x] Supply touch covers designed, print zip for the coordinator (D59, 2026-11-24/25)
- [x] Running step detection on the summed belts (D57); gait check page (D58) (2026-11-23)
- [x] Pulls falling short (9.9 A ceiling): ESCONs to 3.3 V = 20 A, warning above 50 N per rope in BumpemSetUp, 75 N cap (D55, D56, 2026-11-20)
- [x] ESCON range 3.3 V → 20 A on all four (backups + 20 A files `escon/`); A pulls 20 / 50 / 100 N on target with kff 0.9, kd 0.2 (2026-11-20)
- [x] Replay of recorded plates as the Vicon source (D54); session zip, Import saved study (D53, U26) (2026-11-19)
- [x] First walking and running studies with a person, analysed (2026-11-19)
- [x] Delay test page (U24, U25); carrier board (JLC) soldered, DAC underneath (D52) (2026-11-18)
- [x] Welcome page (U23), delay report + error log (D51), final protocol + BumpemPattern (D50) (2026-11-16)
- [x] Lab PC connections + clock sync (D49); study runner + study page (D44, D45, U14, U15)
- [x] New 3 mm ropes; printed parts mounted; load cells calibrated (D42 / D43); settings re-applied after a board restart (D41)
