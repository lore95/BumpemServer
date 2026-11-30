Bump'em lab bundle (offline install for Windows 10 x64)
=======================================================
Built: @BUILT@   BumpemServer @SERVER@   BumpemUI @UI@

How to run a session (switch on, test pulls, a study, switch off, what to do when something goes wrong):
OPERATOR_GUIDE.pdf in this folder.
What is in the recorded files and how to analyse them: DATA_GUIDE.pdf in this folder.

1. Copy this whole folder to the PC, e.g. C:\Users\<you>\BumpemLab
   (install it where it will stay: the venv cannot be moved afterwards).
2. Install ONE of the two (both: for this user only, no admin, no internet; both end with "All packages OK"):
   a) 1_install.bat        Python 3.12 from python.org + venv\ in this folder (smaller, simpler)
   b) 1_install_conda.bat  Miniconda (Anaconda) + conda env "BumpemHome", Python 3.12, like the Mac.
                           Asks you to accept Anaconda's Terms of Service first (free under 200 employees: IBMS has 6).
                           By hand: Start menu > Anaconda Prompt > conda activate BumpemHome
   The .bat launchers below use venv\ if it exists, else the conda env.
   If the install is blocked or gone after a reboot: the PC has app lockdown / a write filter: ask the administrator.
3. Double-click start_simulator.bat: the browser opens http://127.0.0.1:8000/ui/ with a simulated board.
   Close the black window to stop the server.
4. With the Teensy on USB: start_server.bat. It connects to the Teensy (COM3) and Vicon (192.168.1.60:801) by itself
   and keeps retrying every 5 s; every page shows a red line while one of them is missing, with the reason.
   Teensy on another COM port (Device Manager > Ports): edit the line "set BOARD=COM3" in start_server.bat (Notepad).
   Windows 10 needs no Teensy driver. COM port: Device Manager > Ports (COM & LPT).
   The lab's saved settings (BumpemServer\settings.json, from the Mac) are written to the board at every connect.
   Recordings: BumpemServer\Logs\ (and downloaded by the browser at Stop recording).
   Saved sessions (one zip per participant session): Sessions\ in this folder.

Desktop shortcut with the Bump'em icon (once; no script needed)
- Right-click start_server.bat > Send to > Desktop (create shortcut). On the Desktop: right-click the shortcut >
  Properties > Change Icon... > Browse > this folder's bumpem.ico > OK > OK. Rename it e.g. "Bump'em".
  (A .bat file itself cannot have an icon; the black server window keeps the cmd icon.)

Sensor calibration with weights
- start_server.bat, open http://127.0.0.1:8000/ui/calibrate.html (link under Board settings), Connect, board DISARMED.
  Per sensor: Tara with the empty hook, then 3+ different weights (e.g. 2, 5, 8 kg) > Record weight. Download CSV.
- The lab's calibration ships in BumpemServer\calibration\. A new one: put calibration_<date>.csv in this folder
  (or leave it in Downloads). Close the server, double-click
  apply_calibration.bat: writes the gains into BumpemServer\settings.json (old one: settings.json.bak) and
  calibration_<date>_applied.txt. Then start_server.bat > Connect > Zero sensors (ropes slack) > Save as default.

Other tools
- force_logger.bat            one load cell, live plot + CSV (tower D; force_logger.bat --tower B). Server must be stopped.
- vicon_check.bat             Vicon connection report (read-only): network, port 801, SDK connect, Vicon DLL versions,
                              D-Flow's Vicon settings. Writes vicon_check_<date_time>.txt here: bring it to Claude.
- vicon_probe.bat             Vicon DataStream check (Nexus in Live mode). On the Nexus PC: no argument.
                              From another PC: vicon_probe.bat 192.168.1.60:801
- Vicon SDK (vicon_dssdk 1.13, MIT): included in wheels\ and installed by 1_install / update.bat ("Vicon SDK OK").
  install_vicon_python.bat "<SDK's Python folder>" only for bundles without it.

Never on this PC: flashing the Teensy (needs PlatformIO + internet: do it from the Mac).

Update (new version from the Mac, keeps this PC's settings)
- Copy BumpemUpdate_<date>.zip to this PC, right-click > Extract All, open the unzipped folder, double-click update.bat.
  It finds the installation (C:\Users\<you>\BumpemLab or C:\Users\operator\BumpemLab, else asks), shows installed vs new version (VERSION.txt),
  moves the old code to backup\<date_time>\, copies the new code, puts back BumpemServer\settings.json,
  force_logger_cal.json and Logs\, installs changed packages and checks them. Close the server first.
- Rollback: delete BumpemServer and BumpemUI in the installed folder, move the two from backup\<date_time>\ back.
  Recordings made after the update are in the new BumpemServer\Logs: move them out first.
- A full reinstall is only needed when Python itself changes (README of that bundle says so).

Remove everything
- a) Settings > Apps > "Python 3.12.10" > Uninstall.   b) Settings > Apps > "Miniconda3" > Uninstall (removes the env too).
- Delete this folder.
