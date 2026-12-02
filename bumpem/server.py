"""`bumpem serve`: HTTP + WebSocket API for the board (docs/API.md, `board` and `host` endpoints).

The server owns the serial port. Clients (UI, MATLAB, scripts) use only this API.
Interactive test page: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import asyncio
import json
import re
import statistics
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import geometry
from .clocksync import ClockFit
from .delays import analyze as analyze_delays
from .errlog import ErrorLog, install as install_errlog
from . import protocol as P
from .datalog import ForceLog, ViconLog
from .device import Board, BoardError
from .patterns import Pattern, PatternStore
from . import session
from .gaitcheck import GaitCheck, GaitCheckBody
from .study import FIXED_MS, Protocol, Study, default_plates

SERVER_VERSION = "0.6.0"
MODES = ("production", "testing")
LOST_S, RETRY_S = 2.0, 5.0          # target not heard from this long = lost; retry period (D49)
SYNC_LIMITS = {"board": 2.0, "vicon": 5.0}   # max clock jitter, ms, for the study handshake
ESCON_I_FULL = 20.0     # A at the DAC's 3.3 V: all four ESCONs since 2026-11-20 (escon/README.md, D55)
ZERO_LIMIT_N = 10.0     # empty plate after Nexus' zero: mean within ±10 N (2026-11-19: −22 / −70 N unzeroed, D63)
KFF_MAX = 2.0           # above: firmware-default strength on the 20 A range (kff 7.5 / i_full 30 ≈ 4× too strong, D62)
CONTROL_KEYS = ("i_full", "kff", "kp_track", "kp_pulse", "kd_track", "kd_pulse", "fmax_n")
TEST_PARAMS = {"kp_track": 0, "kd_track": 0, "kp_pulse": 0, "kd_pulse": 0, "kff": 2, "baseline_n": 0, "arm_ms": 0}   # open loop, no hold tension
RELIABLE_N = 50.0     # largest pull per rope the towers reach without slipping (docs/tower-limits.md, D56): above it, a warning


def force_warning(amps: dict[str, float], where: str = "") -> str | None:
    """A warning when the pull on one rope is above RELIABLE_N, else None."""
    if not amps or max(amps.values()) <= RELIABLE_N:
        return None
    m = max(amps, key=amps.get)
    return (f"{where}{amps[m]:.0f} N on rope {m} is above {RELIABLE_N:g} N: the towers may not reach that force "
            "(aluminium shafts slip, docs/tower-limits.pdf)")
API_VERSION = "1.0"
SETTINGS_SKIP = ("ch_A", "ch_B", "ch_C", "ch_D", "wd_ms", "loop_ms", "tel_div")   # owned by --modules / the server / timing


# ---------- errors (docs/API.md "Errors") ----------
class ApiError(Exception):
    def __init__(self, code: str, status: int, message: str):
        self.code, self.status, self.message = code, status, message


def _board_error(e: BoardError) -> ApiError:
    msg = str(e)
    if msg.startswith("no reply"):
        return ApiError("board_timeout", 504, msg)
    return ApiError("board_rejected", 409, msg.split(": ", 1)[-1])


# ---------- request bodies ----------
class ConnectBody(BaseModel):
    port: str = Field(description='Serial device (see GET /ports) or "sim"', examples=["sim"])


class ReleaseBody(BaseModel):
    ms: float = Field(1000, ge=0, le=10000, description="Ramp to 0 N over this time")


class PulseBody(BaseModel):
    amps: dict[str, float] = Field(description="N above baseline per channel", examples=[{"C": 10}])
    delay_ms: float = 0
    rise_ms: float = Field(examples=[50])
    dur_ms: float = Field(description="Start to end, ramps included", examples=[600])
    fall_ms: float = Field(examples=[50])


class TestPullBody(BaseModel):
    module: str = Field(pattern="^[ABCDabcd]$", description="A left, B front, C right, D back", examples=["C"])
    force_n: float = Field(gt=0, le=150, description="Pull force (open loop: calculated from the motor current)", examples=[5])
    dur_ms: float = Field(ge=100, le=1000, description="Start to end, 50 ms ramps included", examples=[400])


class ZeroCheckBody(BaseModel):
    nexus_zeroed: bool = Field(description="The operator zeroed the plates in Nexus with the treadmill empty (D63)")


class ViconBody(BaseModel):
    host: str = Field(pattern=r"^(sim|replay:[A-Za-z0-9_.\-]+|[A-Za-z0-9.\-]+:\d{1,5})$",
                      description='Nexus address:port, "sim", or "replay:<name>" (recorded plates, D54)',
                      examples=["192.168.1.60:801"])


class LogStartBody(BaseModel):
    label: str = Field("", pattern="^[A-Za-z0-9_-]{0,40}$", description="Added to the file names", examples=["closedloop_A"])


class ClientErrorBody(BaseModel):
    page: str = Field("", max_length=200)
    message: str = Field(max_length=4000)
    stack: str = Field("", max_length=8000)


class GaitBody(BaseModel):
    duration_s: float = Field(20, ge=5, le=120, description="Recording time for the gait pattern")


class StudyStartBody(BaseModel):
    fixed_ms: float = Field(FIXED_MS, ge=0, le=500, description="Server sends → rope force starts, without the ramp (D66)")
    use_anyway: bool = Field(False, description="Start although the gait pattern does not look like the subject's mode (D61)")


class PerturbationBody(BaseModel):
    angle_deg: float = Field(description="Pull direction: 0 front, +90 left, -90 right, 180 back (Vicon axes)",
                             examples=[135])
    amplitude_n: float = Field(gt=0, description="Resultant force above baseline along angle_deg", examples=[20])
    phase1_ms: float = Field(ge=0, description="Acceleration phase one (ramp up)", examples=[50])
    dur_ms: float = Field(gt=0, description="Start to end, ramps included", examples=[400])
    phase2_ms: float = Field(ge=0, description="Acceleration phase two (ramp down)", examples=[50])
    delay_ms: float = Field(0, ge=0, description="Board-side delay before the start")


# ---------- shared state ----------
def _telemetry_dict(t: P.Telemetry) -> dict[str, Any]:
    return {"type": "telemetry", "t_ms": t.t_ms, "state": t.state, "pulse_id": t.pulse_id,
            "target": t.target, "measured": t.measured, "dac": t.dac}


class Hub:
    """The one board connection plus the WebSocket clients listening to it."""

    def __init__(self, wd_ms: int = 1000, modules: str | None = None, settings: str | None = None, log_dir: str = "Logs",
                 vicon: str | None = None):
        self.wd_ms = wd_ms
        self.vicon_target = vicon                 # --vicon / last Vicon connect: kept connected (D49)
        self.board_target: str | None = None      # --board / last connect: kept connected (D49)
        self.board_message: str | None = None     # why the board target is not connected
        self.board_clock, self.vicon_clock = ClockFit(), ClockFit()   # device clocks → pc_s
        self._vicon_lost_frames: deque[tuple[float, int]] = deque()  # (pc_s, frames missing)
        self._vicon_last: tuple[int, float] | None = None          # last frame number, its pc_s
        self._sup_stop = threading.Event()
        self.errlog = ErrorLog(log_dir, self.pc)         # problems for Claude (D51)
        self._vicon_lat: deque[float] = deque(maxlen=200)
        self.last_sent_pc: float | None = None             # PC time of the last PULSE sent (delay report)
        self.vicon = None                         # ViconReader / SimReader
        self.zero: dict[str, Any] | None = None   # last plate zero check since the Vicon connection (D63)
        self._vicon_recent: deque = deque(maxlen=4000)   # (host_s, {plate: Fz}) per subsample, for the zero check
        self.vicon_message: str | None = None
        self.vlog: ViconLog | None = None         # open while a recording runs and Vicon is connected
        self._t0 = time.monotonic()
        self._vicon_lock = threading.Lock()
        self.settings_path = Path(settings) if settings else None   # saved parameters, written to the board at connect
        self.settings_applied, self.settings_pending, self.settings_message = False, False, None
        self.log_dir = log_dir
        self.log: ForceLog | None = None
        self.last_log: dict[str, Path] = {}   # files of the last finished recording, for GET /log/file
        self.modules = modules        # e.g. "ACD": channels switched on at connect, the others off
        self.modules_pending = False  # True while the board was not DISARMED when the channels had to be set
        self._last_t_ms: int | None = None   # board uptime of the last telemetry: a jump back = board restarted
        self.board_restarts = 0              # restarts seen since the server started (handled)
        self._control: dict[str, Any] | None = None   # last control check (D62) and when (monotonic)
        self._control_t = 0.0
        self.board: Board | None = None
        self.port: str | None = None
        self.next_pulse_id = 1
        self._clients: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self._conn_lock = threading.Lock()    # one connect / disconnect at a time (double clicks, two tabs)
        self._test_lock = threading.Lock()    # one test pull at a time
        self._ping_stop = threading.Event()   # replaced per connection, so an old ping thread can't be revived
        self.study: Study | None = None       # docs/API.md "Study"
        self.gaitcheck: GaitCheck | None = None   # docs/API.md "Gait check" (D58)
        self.study_t0: datetime | None = None  # when the study was loaded: session date + time in the zip name (D53)
        self.study_stems: list[str] = []       # recordings made while it was loaded
        self.last_export: Path | None = None

    # --- connection ---
    def connect(self, port: str) -> None:
        with self._conn_lock:
            self._connect(port)

    def _connect(self, port: str) -> None:
        self._disconnect()
        if port == "sim":
            from .sim import SimLink
            board = Board(SimLink())
        else:
            from .device import SerialLink
            try:
                board = Board(SerialLink(port))
            except Exception as e:  # serial.SerialException, FileNotFoundError, ...
                raise ApiError("invalid", 422, f"cannot open {port}: {e}") from None
        self._last_t_ms = None
        self.board_clock.reset()
        board.on_error = lambda where, text: self.errlog.write("error", "board", f"reader error in {where}", port=port, traceback=text)
        board.add_listener(self._dispatch)
        self.board, self.port = board, port
        self.settings_applied, self.settings_pending, self.settings_message = False, False, None
        self._control = None
        self.apply_modules()
        self.apply_settings()
        if port != "sim" and self.wd_ms > 0:   # firmware aborts a pending pulse if the server dies
            self.call(board.set, "wd_ms", self.wd_ms)
            self._ping_stop = stop = threading.Event()
            threading.Thread(target=self._ping_loop, args=(board, stop), daemon=True).start()

    def apply_modules(self) -> None:
        """Firmware boots with A, B, C on and D off: switch the channels to the mounted modules.
        Channels only change while DISARMED; otherwise retry when the board next reports DISARMED."""
        board = self.board
        if self.modules is None or board is None:
            return
        try:
            for m in "ABCD":
                board.set(f"ch_{m}", 1 if m in self.modules.upper() else 0)
            self.modules_pending = False
        except BoardError as e:
            self.modules_pending = True
            print(f"warning: channels not set yet ({e}); retrying when the board is DISARMED")

    # --- saved settings (docs/API.md "Saved settings") ---
    def read_settings(self) -> dict | None:
        if self.settings_path is None or not self.settings_path.is_file():
            return None
        return json.loads(self.settings_path.read_text())

    def apply_settings(self) -> None:
        """Write the saved parameters to the board, only while it is DISARMED or in ESTOP (else when it next disarms)."""
        board, saved = self.board, self.read_settings()
        if board is None or saved is None:
            return
        end = time.monotonic() + 1.0                       # the first telemetry line tells the state
        while board.last is None and time.monotonic() < end:
            time.sleep(0.01)
        if board.last is None or board.last.state not in ("DISARMED", "ESTOP"):
            self.settings_pending = True
            return
        todo = {k: v for k, v in saved["params"].items() if k not in SETTINGS_SKIP}
        errors: dict[str, str] = {}
        for _ in range(2):                                  # second pass: baseline_n / fmax_n depend on each other
            errors = {}
            for k, v in todo.items():
                try:
                    board.set(k, v)
                except BoardError as e:
                    errors[k] = str(e).split(": ", 1)[-1]
                except OSError:
                    return                                  # link gone; the next request reports board_lost
            todo = {k: todo[k] for k in errors}
            if not todo:
                break
        self.settings_applied, self.settings_pending = True, False
        self.settings_message = "; ".join(f"{k}: {m}" for k, m in errors.items()) or None
        if errors:
            print(f"warning: saved settings not fully applied ({self.settings_message})")

    def save_settings(self) -> None:
        if self.settings_path is None:
            raise ApiError("invalid", 422, "saved settings are off (bumpem serve --settings \"\")")
        params = {k: v for k, v in self.call(self.need().get).items() if k not in SETTINGS_SKIP}
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps({"saved": datetime.now().isoformat(timespec="seconds"), "params": params}, indent=1))
        self.settings_applied, self.settings_pending, self.settings_message = True, False, None

    def _board_restarted(self, board: Board) -> None:
        """Uptime jumped back while connected: the board is on firmware defaults again (API.md "Saved settings")."""
        if board is not self.board:
            return
        print("warning: board restarted (uptime dropped): sending channels, watchdog and saved settings again")
        self.settings_applied, self.settings_pending, self.settings_message = False, False, None
        try:
            self.apply_modules()
            if self.port != "sim" and self.wd_ms > 0:
                board.set("wd_ms", self.wd_ms)
        except (BoardError, OSError) as e:
            print(f"warning: after the board restart: {e}")
        self.apply_settings()
        how = ("no saved settings" if self.read_settings() is None else "settings pending" if self.settings_pending
               else "settings not applied" if not self.settings_applied
               else "settings partly applied" if self.settings_message else "settings applied")
        t = board.last.t_ms if board.last else 0
        self._publish({"type": "event", "t_ms": t, "kind": "RESTART", "args": [how]}, ("event", t, "RESTART", how))
        self.board_restarts += 1

    def control_check(self, fresh: bool = False) -> dict[str, Any] | None:
        """The board's control values against the ESCON range and the saved file (D62); read at most every 5 s unless
        `fresh`. Problems block Arm (real board only), warnings are shown."""
        board = self.board
        if board is None:
            return None
        if fresh or self._control is None or time.monotonic() - self._control_t > 5:
            try:
                p = board.get()
            except (BoardError, OSError):
                return self._control
            problems, warnings = [], []
            if abs(float(p.get("i_full", 0)) - ESCON_I_FULL) > 1e-6:
                problems.append(f"i_full {p.get('i_full'):g} A on the board, the ESCONs give {ESCON_I_FULL:g} A at full scale")
            if float(p.get("kff", 0)) > KFF_MAX:
                problems.append(f"kff {p.get('kff'):g} on the board, more than {KFF_MAX:g} (0.9 is tuned for the 20 A range)")
            if problems:
                problems.append("the board looks like it is on firmware defaults: Disconnect and Connect (writes the saved "
                                "settings), or set the values and Save as default")
            saved = ((self.read_settings() or {}).get("params") or {})
            for k in CONTROL_KEYS:
                if k in saved and k in p and abs(float(p[k]) - float(saved[k])) > 1e-6:
                    warnings.append(f"{k} {p[k]:g} on the board, {saved[k]:g} saved (Save as default if it is meant)")
            if self.port == "sim":                          # no ESCON behind the simulator
                problems, warnings = [], [x for x in problems if not x.startswith("the board looks")] + warnings
            self._control = {"ok": not problems, "problems": problems, "warnings": warnings,
                             "values": {k: p.get(k) for k in CONTROL_KEYS}}
            self._control_t = time.monotonic()
        return self._control

    def settings_info(self) -> dict[str, Any]:
        saved = self.read_settings()
        return {"file": str(self.settings_path) if self.settings_path else None,
                "saved": saved["saved"] if saved else None, "params": saved["params"] if saved else None,
                "applied": bool(saved) and self.settings_applied, "pending": bool(saved) and self.settings_pending,
                "message": self.settings_message}

    # --- recording (docs/API.md "Recording") ---
    def log_info(self) -> dict[str, Any]:
        lg = self.log
        return self._log_dict(self.log, self.vlog)

    @staticmethod
    def _log_dict(lg: ForceLog | None, vlg: ViconLog | None) -> dict[str, Any]:
        vpath = vlg.path if vlg else lg.vicon_path if lg else None
        return {"recording": False, "file": str(lg.force_path) if lg else None,
                "events_file": str(lg.events_path) if lg else None, "vicon_file": str(vpath) if vpath else None,
                "rows": lg.rows if lg else 0, "vicon_rows": vlg.rows if vlg else 0, "duration_s": lg.duration_s if lg else 0}

    def log_info(self) -> dict[str, Any]:
        return {**self._log_dict(self.log, self.vlog), "recording": self.log is not None}

    def log_start(self, label: str) -> dict[str, Any]:
        params = self.call(self.need().get)                  # first events row: the settings this recording ran with
        with self._lock:
            if self.log is not None:
                raise ApiError("board_rejected", 409, "already recording (POST /api/v1/log/stop first)")
            self.log = ForceLog(self.log_dir, label)
            if self.study is not None:
                self.study_stems.append(self.log.stem)
            t = self.board.last.t_ms if self.board and self.board.last else 0
            pc = self.pc()
            self.log.event(t, "CLOCK", json.dumps({"pc_s": round(pc, 4), "wall": _wall()}), pc)
            self.log.event(t, "PARAMS", json.dumps(params, separators=(",", ":")), pc)
            self._vicon_open()
        return self.log_info()

    def log_stop(self) -> dict[str, Any]:
        with self._lock:
            lg, self.log = self.log, None
            vlg = self._vicon_close()
        if lg is None:
            return self.log_info()
        lg.close()
        self.last_log = {"force": lg.force_path, "events": lg.events_path}
        if lg.vicon_path:
            self.last_log["vicon"] = lg.vicon_path
        return self._log_dict(lg, vlg)

    def log_file(self, kind: str) -> Path:
        if self.log is not None:
            raise ApiError("board_rejected", 409, "still recording (POST /api/v1/log/stop first)")
        path = self.last_log.get(kind)
        if path is None or not path.is_file():
            raise ApiError("not_found", 404, "no finished recording since the server started"
                           + (" with Vicon data" if kind == "vicon" and self.last_log else ""))
        return path

    def log_command(self, kind: str, data: dict) -> None:
        """A command the server sent, stamped with the latest board time, into the events file."""
        with self._lock:
            if self.log is not None:
                t = self.board.last.t_ms if self.board and self.board.last else 0
                self.log.event(t, kind, json.dumps(data, separators=(",", ":")), self.pc())

    # --- Vicon force plates (docs/API.md "Vicon force plates") ---
    def vicon_info(self) -> dict[str, Any]:
        v = self.vicon
        return {"connected": v is not None, "host": v.host if v else None, "default_host": self.vicon_target, "zero": self.zero,
                "rate_hz": v.rate_hz if v else None, "plates": list(v.plates) if v else [], "message": self.vicon_message}

    def vicon_connect(self, host: str) -> None:
        from .vicon import open_reader
        with self._vicon_lock:
            self._vicon_disconnect()
            self.vicon_message = None
            try:
                reader = open_reader(host, lambda f, s: self._on_vicon(reader, f, s), lambda m: self._vicon_lost(reader, m))
            except ValueError as e:
                raise ApiError("invalid", 422, str(e)) from None
            except TimeoutError as e:
                raise ApiError("board_timeout", 504, str(e)) from None
            with self._lock:
                self.vicon_clock.reset()
                self._vicon_last, self._vicon_lost_frames = None, deque()
                self.vicon, self.zero = reader, None
                self._vicon_recent.clear()
                self._vicon_open()                     # joins a recording that is already running
            reader.start()

    def vicon_disconnect(self) -> None:
        with self._vicon_lock:
            self._vicon_disconnect()

    def _vicon_disconnect(self) -> None:
        with self._lock:
            v, self.vicon, self.zero = self.vicon, None, None
            self._vicon_close()
        if v is not None:
            v.close()
            if self.study is not None:
                self.study.vicon_lost()
            if self.gaitcheck is not None:
                self.gaitcheck.stop("Vicon lost")

    def _vicon_lost(self, reader, message: str) -> None:   # reader thread
        if self.vicon is reader:
            self.vicon_message = message
            self.errlog.write("error", "vicon", f"reader ended: {message}", host=reader.host)
            with self._lock:
                self.vicon = None
                self._vicon_close()
            reader.close()
            if self.study is not None:
                self.study.vicon_lost()
            if self.gaitcheck is not None:
                self.gaitcheck.stop("Vicon lost")

    def _vicon_open(self) -> None:           # caller holds self._lock
        if self.log is not None and self.vlog is None and self.vicon is not None:
            self.vlog = ViconLog(self.log_dir, self.log.stem, self.vicon.plates)
            self.log.vicon_path = self.vlog.path

    def _vicon_close(self) -> ViconLog | None:   # caller holds self._lock
        vlg, self.vlog = self.vlog, None
        if vlg is not None:
            vlg.close()
        return vlg

    def _on_vicon(self, reader, frame: int, subs: list[dict[str, float]]) -> None:   # reader thread
        if self.vicon is not reader or not subs:
            return
        host_s = time.monotonic() - self._t0
        b = self.board
        board_ms = b.last.t_ms if b is not None and b.last is not None else None
        n, rate = len(subs), reader.rate_hz
        dev = [(frame + (i + 1 - n) / n) / rate for i in range(n)]   # Vicon's clock: frame + subsample (steady)
        last = self._vicon_last
        if last is not None and frame > last[0] + 1:
            self._vicon_lost_frames.append((host_s, frame - last[0] - 1))
        self._vicon_last = (frame, host_s)
        self.vicon_clock.add(dev[-1], host_s)
        lat = getattr(reader, "latency_ms", None)
        if lat is not None:
            self._vicon_lat.append(lat)
        self._vicon_recent.extend((host_s, s) for s in subs)
        with self._lock:
            clients = list(self._clients)
            if self.vlog is not None:
                self.vlog.frame(host_s, frame, board_ms, subs, [self.vicon_clock.to_pc(d) for d in dev], lat)
        item = {"type": "vicon", "host_s": round(host_s, 4), "frame": frame,
                "fz": {p: round(sum(s[p] for s in subs) / len(subs), 1) for p in subs[0]}}
        for loop, q in clients:
            loop.call_soon_threadsafe(_put_drop, q, item)
        st = self.study
        if st is not None:
            st.on_samples(list(zip(dev, subs)), host_s)
        gc = self.gaitcheck
        if gc is not None:
            gc.on_samples(list(zip(dev, subs)), host_s)

    def zero_check(self) -> dict[str, Any]:
        """Empty plates after Nexus' zero (D63): 1 s of subsamples, every plate's mean within ±ZERO_LIMIT_N, nothing
        beyond 3× (somebody on it). Simulated / replayed plates are never empty: not checked."""
        v = self.vicon
        if v is None:
            raise ApiError("not_connected", 409, "Vicon not connected")
        if v.host == "sim" or v.host.startswith("replay:"):
            res = {"ok": True, "checked": "simulated", "limit_n": ZERO_LIMIT_N, "plates": {}, "message": "simulated plates: not checked"}
        else:
            t0 = time.monotonic() - self._t0
            time.sleep(1.0)
            rows = [s for t, s in list(self._vicon_recent) if t > t0]
            if not rows:
                raise ApiError("board_timeout", 504, "no plate data in 1 s: is Nexus live?")
            plates, bad = {}, []
            for name in v.plates:
                x = [s[name] for s in rows if name in s]
                m, sd, mx = statistics.fmean(x), statistics.pstdev(x), max(abs(f) for f in x)
                plates[name] = {"mean_n": round(m, 1), "sd_n": round(sd, 1), "max_n": round(mx, 1)}
                if mx > 3 * ZERO_LIMIT_N:
                    bad.append(f"{name} up to {mx:.0f} N: somebody or something on it? Treadmill empty, then check again")
                elif abs(m) > ZERO_LIMIT_N:
                    bad.append(f"{name} reads {m:+.0f} N empty: zero it in Nexus, then check again")
            res = {"ok": not bad, "checked": "plates", "limit_n": ZERO_LIMIT_N, "plates": plates, "message": "; ".join(bad) or None}
        self.zero = {**res, "pc_s": round(self.pc(), 3)}
        self.log_command("ZERO", self.zero)
        return self.zero

    # --- station-PC clock, kept connections, sync (docs/API.md "Automatic connection", "Clocks and sync") ---
    def pc(self) -> float:
        return time.monotonic() - self._t0

    def start_supervisor(self) -> None:
        """First connect to the targets now (startup), then keep them connected in two threads."""
        self._connect_board_target()
        self._connect_vicon_target()
        for fn in (self._watch_board, self._watch_vicon):
            threading.Thread(target=fn, daemon=True).start()

    def stop_supervisor(self) -> None:
        self._sup_stop.set()

    def _connect_board_target(self) -> None:
        if self.board is None and self.board_target:
            try:
                self.connect(self.board_target)
                self.board_message = None
            except ApiError as e:
                if e.message != self.board_message:      # the server window: once per new reason, not every retry
                    print(f"warning: board: {e.message}; retrying every {RETRY_S:g} s")
                    self.errlog.write("warn", "board", f"cannot connect {self.board_target}: {e.message}")
                self.board_message = e.message

    def _connect_vicon_target(self) -> None:
        if self.vicon is None and self.vicon_target:
            prev = self.vicon_message                 # vicon_connect clears it at each try
            try:
                self.vicon_connect(self.vicon_target)
            except ApiError as e:
                if e.message != prev:
                    print(f"warning: Vicon: {e.message}; retrying every {RETRY_S:g} s")
                    self.errlog.write("warn", "vicon", f"cannot connect {self.vicon_target}: {e.message}")
                self.vicon_message = e.message

    def _watch_board(self) -> None:
        nxt = time.monotonic() + RETRY_S
        while not self._sup_stop.wait(0.5):
            b = self.board
            if b is not None and time.monotonic() - b.last_rx > LOST_S:
                quiet = time.monotonic() - b.last_rx
                with self._conn_lock:
                    if self.board is b:
                        port = self.port
                        self._disconnect()
                        self.board_message = f"lost {port}: no data for {quiet:.0f} s (USB cable, Teensy power?)"
                        print(f"warning: board {self.board_message}")
                        self.errlog.write("error", "board", self.board_message)
                st = self.study
                if st is not None:
                    st.stop("board link lost")
                nxt = time.monotonic() + 1.0
            elif b is None and self.board_target and time.monotonic() >= nxt:
                self._connect_board_target()
                nxt = time.monotonic() + RETRY_S

    def _watch_vicon(self) -> None:
        nxt = time.monotonic() + RETRY_S
        while not self._sup_stop.wait(0.5):
            v, last = self.vicon, self._vicon_last
            if v is not None and last is not None and self.pc() - last[1] > LOST_S:
                quiet = self.pc() - last[1]
                with self._vicon_lock:
                    if self.vicon is v:
                        self._vicon_disconnect()
                        self.vicon_message = f"lost {v.host}: no frame for {quiet:.0f} s (Nexus still in Live mode?)"
                        print(f"warning: Vicon {self.vicon_message}")
                        self.errlog.write("error", "vicon", self.vicon_message)
                nxt = time.monotonic() + 1.0
            elif v is None and self.vicon_target and time.monotonic() >= nxt:
                self._connect_vicon_target()
                nxt = time.monotonic() + RETRY_S

    def sync_info(self) -> dict[str, Any]:
        now = self.pc()
        while self._vicon_lost_frames and now - self._vicon_lost_frames[0][0] > 60:
            self._vicon_lost_frames.popleft()
        out: dict[str, Any] = {"pc_s": round(now, 4), "wall": _wall()}
        problems = []
        for name, fit, conn, target, msg in (
                ("board", self.board_clock, self.board is not None, self.board_target or self.port, self.board_message),
                ("vicon", self.vicon_clock, self.vicon is not None, self.vicon_target, self.vicon_message)):
            c = fit.status(now) if conn else None
            if c is not None:
                bad = [f"span {c['span_s']} s < 5 s"] if c["span_s"] < 5 else []
                if c["jitter_ms"] > SYNC_LIMITS[name]:
                    bad.append(f"jitter {c['jitter_ms']} ms > {SYNC_LIMITS[name]:g} ms")
                if c["age_ms"] is None or c["age_ms"] > 200:
                    bad.append(f"no data for {c['age_ms']} ms")
                if name == "vicon":
                    c["lost_frames"] = sum(k for _, k in self._vicon_lost_frames)
                    c["latency_ms"] = round(statistics.median(self._vicon_lat), 1) if self._vicon_lat else None
                    recent = sum(k for t, k in self._vicon_lost_frames if now - t <= 10)
                    if recent:
                        bad.append(f"{recent} frames lost in the last 10 s")
                c["ok"] = not bad
                problems += [f"{name}: {b}" for b in bad]
            else:
                problems.append(f"{name}: " + ("not connected" + (f" ({msg})" if msg else "") if not conn
                                               else "clock not measured yet (3 s of data needed)"))
            out[name] = {"target": target, "connected": conn, "message": msg, "clock": c}
        out["in_sync"], out["problems"] = not problems, problems
        out["control"] = self.control_check()
        return out

    def broadcast(self, item: dict) -> None:
        """To every stream client, not recorded (the study writes its own events rows)."""
        with self._lock:
            clients = list(self._clients)
        for loop, q in clients:
            loop.call_soon_threadsafe(_put_drop, q, item)

    def disconnect(self) -> None:
        with self._conn_lock:
            self._disconnect()

    def _disconnect(self) -> None:
        self.log_stop()
        board, self.board, self.port = self.board, None, None
        self._control = None
        self._ping_stop.set()
        if board is not None:
            board.close()

    def _ping_loop(self, board: Board, stop: threading.Event) -> None:
        while not stop.wait(0.3):
            try:
                board.ping()
            except BoardError:
                pass   # busy or late reply; the next ping retries
            except Exception:
                return  # port closed (disconnect, cable pulled): this connection is over

    def wait_state(self, states: tuple[str, ...], timeout: float) -> str:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            t = self.board.last if self.board else None
            if t and t.state in states:
                return t.state
            time.sleep(0.01)
        t = self.board.last if self.board else None
        raise ApiError("board_timeout", 504, f"board did not reach {'/'.join(states)} (state {t.state if t else None})")

    def test_pull(self, module: str, force_n: float, dur_ms: float) -> int:
        """Testing mode: one open-loop pull on one module from DISARMED/ESTOP, back to DISARMED, parameters restored."""
        with self._test_lock:
            b = self.need()
            state = b.last.state if b.last else None
            if state not in ("DISARMED", "ESTOP"):
                raise ApiError("board_rejected", 409, f"board is {state}: test pulls start from DISARMED or ESTOP (release first)")
            saved = self.call(b.get)
            setup = {**TEST_PARAMS, "fmax_n": force_n, **{f"ch_{m}": int(m == module) for m in "ABCD"}}
            try:
                for k, v in setup.items():           # baseline 0 before the new cap, so the cap is always >= baseline
                    self.call(b.set, k, v)
                self.call(b.arm)
                self.wait_state(("ARMED",), 2.0)
                pid = self.next_pulse_id
                self.call(b.pulse, pid, {module: force_n}, rise_ms=50, dur_ms=dur_ms, fall_ms=50)
                self.next_pulse_id += 1
                time.sleep(dur_ms / 1000 + 0.1)
                return pid
            finally:                                  # always end slack and with the user's parameters back
                try:
                    if b.last and b.last.state in ("ARMED", "FAULT", "ARMING"):
                        self.wait_state(("ARMED", "FAULT"), 2.0)
                        b.release(0)
                    self.wait_state(("DISARMED", "ESTOP"), 2.0)
                    for k in ["fmax_n"] + [k for k in setup if k != "fmax_n"]:   # old cap first, then the old baseline fits
                        b.set(k, saved[k])
                except (BoardError, ApiError) as e:
                    print(f"warning: test pull clean-up incomplete ({e}); check the parameters")

    def need(self) -> Board:
        if self.board is None:
            raise ApiError("not_connected", 409, "no board connected (POST /api/v1/connect)")
        return self.board

    def call(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except BoardError as e:
            raise _board_error(e) from None
        except ValueError as e:
            raise ApiError("invalid", 422, str(e)) from None
        except OSError as e:                                  # pyserial errors are OSErrors: the port is gone
            raise ApiError("board_lost", 503, f"serial link lost ({e}): replug the Teensy, then Disconnect and Connect") from None

    # --- live stream ---
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        with self._lock:
            self._clients.add((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._clients = {c for c in self._clients if c[1] is not q}

    def _dispatch(self, msg: P.Message) -> None:   # board reader thread
        if isinstance(msg, P.Telemetry):
            self.board_clock.add(msg.t_ms / 1000, self.pc())
            item = _telemetry_dict(msg)
            last, self._last_t_ms = self._last_t_ms, msg.t_ms
            if last is not None and msg.t_ms + 1000 < last:
                threading.Thread(target=self._board_restarted, args=(self.board,), daemon=True).start()
        elif isinstance(msg, P.Event):
            item = {"type": "event", "t_ms": msg.t_ms, "kind": msg.kind, "args": list(msg.args)}
            if msg.kind in ("FAULT", "WD", "PABORT") or (msg.kind == "STATE" and list(msg.args) == ["ESTOP"]):
                self.errlog.write("warn", "board", " ".join([msg.kind, *msg.args]), board_ms=msg.t_ms, port=self.port)
            st = self.study
            if msg.kind == "STATE" and msg.args and msg.args[0] != "ARMED" and st is not None and st.state in ("running", "gait"):
                # not on the reader thread: the study may be waiting in send() for this thread's reply
                threading.Thread(target=st.stop, args=(f"board {msg.args[0]}",), daemon=True).start()
            if msg.kind == "STATE" and list(msg.args) == ["DISARMED"]:
                if self.modules_pending:
                    threading.Thread(target=self.apply_modules, daemon=True).start()   # not on the reader thread
                if self.settings_pending:
                    threading.Thread(target=self.apply_settings, daemon=True).start()
        else:
            return
        self._publish(item, ("telemetry", msg) if isinstance(msg, P.Telemetry)
                      else ("event", msg.t_ms, msg.kind, " ".join(msg.args)))

    def _publish(self, item: dict, row: tuple) -> None:
        """To every stream client, and to the running recording (`row`: ("telemetry", msg) or ("event", t, kind, text))."""
        with self._lock:
            clients = list(self._clients)
            if self.log is not None:                # full board rate, before the stream thins it
                if row[0] == "telemetry":
                    self.log.telemetry(row[1], self.board_clock.to_pc(row[1].t_ms / 1000))
                else:
                    self.log.event(*row[1:], self.board_clock.to_pc(row[1] / 1000))
        for loop, q in clients:
            loop.call_soon_threadsafe(_put_drop, q, item)


def _wall() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


class _MedianThin:
    """Thinned telemetry for display: `measured` = per-channel median of the samples since the last message sent."""

    def __init__(self):
        self.acc: dict[str, list[float]] = {}

    def add(self, item: dict) -> None:
        for c, v in item["measured"].items():
            self.acc.setdefault(c, []).append(v)

    def take(self, item: dict) -> dict:
        out = {**item, "measured": {c: statistics.median(v) for c, v in self.acc.items() if v}}
        self.acc = {}
        return out


def _put_drop(q: asyncio.Queue, item: dict) -> None:
    try:
        q.put_nowait(item)
    except asyncio.QueueFull:
        pass


# ---------- app ----------
def create_app(wd_ms: int = 1000, board: str | None = None, ui_dir: str | None = None,
               modules: str | None = None, mode: str = "production",
               settings: str | None = None, log_dir: str = "Logs", vicon: str | None = None,
               patterns: str = "patterns", sessions: str | None = None) -> FastAPI:
    """ui_dir: folder with the browser UI (BumpemUI/web), served at /ui/ when it exists.
    settings: JSON file of saved board parameters (None = off). log_dir: folder for recordings.
    vicon: Vicon address:port (or "sim") connected at startup. patterns: folder of saved perturbation patterns (D50).
    sessions: folder for session zips (D64; None = log_dir)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    hub = Hub(wd_ms, modules, settings, log_dir, vicon)
    sessions_dir = Path(sessions or log_dir)
    session_dirs = [sessions_dir] + ([Path(log_dir)] if Path(log_dir).resolve() != sessions_dir.resolve() else [])   # old zips in Logs too
    store = PatternStore(patterns)

    @asynccontextmanager
    async def lifespan(_):
        undo = install_errlog(hub.errlog)         # unhandled exceptions → the error log (D51)
        hub.board_target = board                  # kept connected; a failure here never stops the server (D49)
        hub.start_supervisor()
        yield
        hub.stop_supervisor()
        undo()
        hub.vicon_disconnect()
        hub.disconnect()

    app = FastAPI(title="bumpem server", version=SERVER_VERSION, lifespan=lifespan,
                  description="Board API of docs/API.md. Stop the treadmill before `release` or `estop`.")
    app.state.hub = hub

    @app.exception_handler(ApiError)
    async def _api_error(request, e: ApiError):
        hub.errlog.write("error" if e.status >= 500 else "warn", "api", e.message, code=e.code, status=e.status,
                         request=f"{request.method} {request.url.path}")
        return JSONResponse({"error": {"code": e.code, "message": e.message}}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request, e: RequestValidationError):
        hub.errlog.write("warn", "api", str(e.errors())[:2000], code="invalid", status=422,
                         request=f"{request.method} {request.url.path}")
        return JSONResponse({"error": {"code": "invalid", "message": str(e.errors())}}, status_code=422)

    # --- connection ---
    @app.get("/api/v1/info")
    def info():
        b = hub.board
        return {"server": SERVER_VERSION, "api": API_VERSION, "mode": mode, "port": hub.port,
                "board": hub.call(b.info) if b else None, "reliable_n": RELIABLE_N}

    @app.get("/api/v1/ports")
    def ports():
        from .device import find_ports
        return find_ports()

    @app.post("/api/v1/connect")
    def connect(body: ConnectBody):
        hub.board_target = body.port              # kept connected from now on (D49)
        hub.connect(body.port)
        hub.board_message = None
        return info()

    @app.post("/api/v1/disconnect")
    def disconnect():
        hub.board_target, hub.board_message = None, None   # no retries until the next connect
        hub.disconnect()
        return {}

    # --- state and parameters ---
    @app.get("/api/v1/status")
    def status():
        b = hub.need()
        t = b.last
        return {"port": hub.port, "state": t.state if t else None, "pulse_id": t.pulse_id if t else 0,
                "telemetry": _telemetry_dict(t) if t else None}

    @app.get("/api/v1/params")
    def params():
        return hub.call(hub.need().get)

    @app.patch("/api/v1/params")
    def patch_params(body: dict[str, float]):
        b = hub.need()
        for name, value in body.items():   # one by one, stop at the first rejection
            try:
                b.set(name, value)
            except BoardError as e:
                err = _board_error(e)
                raise ApiError(err.code, err.status, f"{name}: {err.message}") from None
        return hub.call(b.get)

    # --- saved settings and recording ---
    @app.get("/api/v1/settings")
    def get_settings():
        return hub.settings_info()

    @app.post("/api/v1/settings")
    def save_settings():
        hub.save_settings()
        return hub.settings_info()

    @app.delete("/api/v1/settings")
    def delete_settings():
        if hub.settings_path is not None:
            hub.settings_path.unlink(missing_ok=True)
        hub.settings_applied, hub.settings_pending, hub.settings_message = False, False, None
        return hub.settings_info()

    @app.get("/api/v1/log")
    def get_log():
        return hub.log_info()

    @app.post("/api/v1/log/start")
    def log_start(body: LogStartBody | None = None):
        return hub.log_start((body or LogStartBody()).label)

    @app.post("/api/v1/log/stop")
    def log_stop():
        return hub.log_stop()

    @app.get("/api/v1/log/file")
    def log_file(kind: str = Query("force", pattern="^(force|events|vicon)$")):
        path = hub.log_file(kind)
        return FileResponse(path, media_type="text/csv", filename=path.name)

    @app.get("/api/v1/log/delay")
    def log_delay(format: str = Query("json", pattern="^(json|text)$")):
        if hub.log is not None:
            raise ApiError("board_rejected", 409, "still recording (Stop rec first)")
        files = hub.last_log
        if not files.get("events") or not files["events"].is_file():
            raise ApiError("not_found", 404, "no finished recording since the server started")
        res = analyze_delays(files["events"], files["force"], files.get("vicon"))
        out = files["events"].with_name(files["events"].name.replace("events_", "delay_").replace(".csv", ".txt"))
        out.write_text(res["text"], encoding="utf-8")
        if format == "text":
            return PlainTextResponse(res["text"])
        return {"file": str(out), **res}

    @app.get("/api/v1/errors")
    def get_errors(limit: int = Query(200, ge=1, le=500)):
        return list(hub.errlog.recent)[-limit:]

    @app.post("/api/v1/errors")
    def post_error(body: ClientErrorBody):
        hub.errlog.write("error", "client", body.message, page=body.page, stack=body.stack or None)
        return {}

    @app.get("/api/v1/errors/file")
    def errors_file(day: str = Query("", pattern="^([0-9]{8})?$")):
        path = hub.errlog.path(day or None)
        if not path.is_file():
            raise ApiError("not_found", 404, f"no error log for {day or 'today'}")
        return FileResponse(path, media_type="application/json", filename=path.name)

    @app.get("/api/v1/sync")
    def get_sync():
        return hub.sync_info()

    @app.get("/api/v1/vicon")
    def get_vicon():
        return hub.vicon_info()

    @app.post("/api/v1/vicon/connect")
    def vicon_connect(body: ViconBody):
        hub.vicon_target = body.host
        hub.vicon_connect(body.host)
        return hub.vicon_info()

    @app.post("/api/v1/vicon/zero-check")
    def vicon_zero_check(body: ZeroCheckBody):
        if not body.nexus_zeroed:
            raise ApiError("invalid", 422, "zero the plates in Nexus first (treadmill empty), then tick that it is done")
        return hub.zero_check()

    @app.post("/api/v1/vicon/disconnect")
    def vicon_disconnect():
        hub.vicon_target, hub.vicon_message = None, None
        hub.vicon_disconnect()
        return hub.vicon_info()

    def only(m: str) -> None:
        if mode != m:
            raise ApiError("wrong_mode", 409, f"server is in {mode} mode; this needs `bumpem serve --{m}`")

    # --- actions ---
    @app.post("/api/v1/arm")
    def arm():
        only("production")
        c = hub.control_check(fresh=True) if hub.need() else None
        if c and not c["ok"]:
            raise ApiError("board_rejected", 409, "not armed: " + "; ".join(c["problems"]))
        hub.call(hub.need().arm)
        return {}

    @app.post("/api/v1/abort")
    def abort():
        hub.call(hub.need().abort)
        return {}

    @app.post("/api/v1/release")
    def release(body: ReleaseBody | None = None):
        hub.call(hub.need().release, (body or ReleaseBody()).ms)
        return {}

    @app.post("/api/v1/estop")
    def estop():
        hub.need().estop()   # not queued behind other requests
        return {}

    @app.post("/api/v1/clear")
    def clear():
        hub.call(hub.need().clear)
        return {}

    def send_pulse(amps: dict[str, float], delay_ms: float, rise_ms: float, dur_ms: float, fall_ms: float) -> int:
        b = hub.need()
        pid = hub.next_pulse_id
        hub.last_sent_pc = hub.pc()               # for the delay report (D51)
        hub.call(b.pulse, pid, amps, delay_ms=delay_ms, rise_ms=rise_ms, dur_ms=dur_ms, fall_ms=fall_ms)
        hub.next_pulse_id += 1
        return pid

    def enabled_modules() -> set[str]:
        p = hub.call(hub.need().get)
        return {m for m in geometry.MODULE_ANGLE_DEG if p.get(f"ch_{m}", 0) >= 1}

    @app.post("/api/v1/pulse")
    def pulse(body: PulseBody):
        only("production")
        amps = {k.upper(): v for k, v in body.amps.items()}
        pid = send_pulse(amps, body.delay_ms, body.rise_ms, body.dur_ms, body.fall_ms)
        hub.log_command("CMD", {"pulse_id": pid, "amps": amps, "sent_pc": round(hub.last_sent_pc, 4), **body.model_dump(exclude={"amps"})})
        return {"pulse_id": pid, "warning": force_warning(amps)}

    # --- host layer ---
    @app.get("/api/v1/geometry")
    def get_geometry():
        on = enabled_modules() if hub.board is not None else None
        return {"convention": geometry.CONVENTION,
                "modules": {m: {"angle_deg": a, "enabled": None if on is None else m in on}
                            for m, a in geometry.MODULE_ANGLE_DEG.items()},
                "reachable": None if on is None else geometry.reachable(on)}

    @app.post("/api/v1/perturbation")
    def perturbation(body: PerturbationBody):
        only("production")
        try:
            amps = geometry.split(body.angle_deg, body.amplitude_n, enabled_modules())
        except ValueError as e:
            raise ApiError("invalid", 422, str(e)) from None
        pid = send_pulse(amps, body.delay_ms, body.phase1_ms, body.dur_ms, body.phase2_ms)
        hub.log_command("CMD", {"pulse_id": pid, "amps": amps, "sent_pc": round(hub.last_sent_pc, 4), **body.model_dump()})
        return {"pulse_id": pid, "amps": amps, "warning": force_warning(amps)}

    @app.post("/api/v1/test/pull")
    def test_pull(body: TestPullBody):
        only("testing")
        m = body.module.upper()
        pid = hub.test_pull(m, body.force_n, body.dur_ms)
        hub.log_command("CMD", {"pulse_id": pid, "test_pull": m, "force_n": body.force_n, "dur_ms": body.dur_ms})
        return {"pulse_id": pid, "module": m, "force_n": body.force_n, "dur_ms": body.dur_ms}

    # --- study (docs/API.md "Study") ---
    study_mods: set[str] = set()                  # enabled channels, read at each block start

    def study_send(pert: dict) -> int:
        amps = geometry.split(pert["angle_deg"], pert["amplitude_n"], study_mods)
        pid = send_pulse(amps, pert["delay_ms"], pert["phase1_ms"], pert["dur_ms"], pert["phase2_ms"])
        hub.log_command("CMD", {"pulse_id": pid, "amps": amps, "study": True, "sent_pc": round(hub.last_sent_pc, 4), **pert})
        return pid

    def study_need() -> Study:
        if hub.study is None:
            raise ApiError("not_found", 404, "no study loaded (POST /api/v1/study)")
        return hub.study

    # --- perturbation patterns (docs/API.md "Perturbation patterns") ---
    @app.get("/api/v1/patterns")
    def list_patterns():
        return store.list()

    @app.get("/api/v1/patterns/{name}")
    def get_pattern(name: str):
        try:
            return store.get(name).model_dump()
        except KeyError:
            raise ApiError("not_found", 404, f"no pattern {name!r}") from None

    @app.post("/api/v1/patterns")
    def save_pattern(body: Pattern):
        try:
            return store.save(body).model_dump()
        except FileExistsError:
            raise ApiError("board_rejected", 409, f"pattern {body.name!r} exists: a saved pattern never changes, "
                           "use a new name") from None

    @app.get("/api/v1/study")
    def get_study():
        return hub.study.status() if hub.study else {"state": "none"}

    @app.post("/api/v1/study")
    def load_study(body: Protocol):
        only("production")
        old = hub.study
        if old is not None and old.state in ("running", "gait"):
            raise ApiError("board_rejected", 409, f"study is {old.state}: stop it first")
        if hub.vicon is None:
            raise ApiError("not_connected", 409, "Vicon not connected: the study needs the plates (POST /api/v1/vicon/connect)")
        for k, b in enumerate(body.blocks, 1):        # the pattern's content goes into the protocol (logged, D50)
            if b.pattern:
                try:
                    b.pattern_items = [it.model_dump() for it in store.get(b.pattern).items]
                except KeyError:
                    raise ApiError("invalid", 422, f"block {k}: pattern {b.pattern!r} not found on this PC "
                                   "(make it in BumpemPattern)") from None
        try:
            hub.study = Study(body, list(hub.vicon.plates), study_send, hub.broadcast, hub.log_command,
                              to_pc=hub.vicon_clock.to_pc, now=hub.pc,
                              report=lambda level, msg: hub.errlog.write(level, "study", msg),
                              vicon_ms=lambda: statistics.median(list(hub._vicon_lat)) if hub._vicon_lat else None)
        except ValueError as e:
            raise ApiError("invalid", 422, str(e)) from None
        hub.study_t0 = datetime.now()
        hub.study_stems = [hub.log.stem] if hub.log is not None else []     # a recording already running counts
        st = hub.study.status()
        hub.broadcast({"type": "study", **st})
        warnings = []
        for k, b in enumerate(body.blocks, 1):
            angles = {float(it["angle_deg"]) for it in b.pattern_items} if b.pattern_items else set(b.directions_deg)
            amp, rope = hub.study.amplitude_n(b), {}
            for a in angles if amp > 0 else ():
                for m, v in geometry.split(a, amp).items():
                    rope[m] = max(rope.get(m, 0.0), v)
            w = force_warning(rope, f"block {k}: ")
            if w:
                warnings.append(w)
        return {**st, "warnings": warnings}

    @app.get("/api/v1/study/protocol")
    def study_protocol():
        return study_need().protocol()

    @app.delete("/api/v1/study")
    def delete_study():
        st = hub.study
        if st is not None and st.state == "running":
            raise ApiError("board_rejected", 409, "a block is running: stop it first")
        hub.study = None
        hub.broadcast({"type": "study", "state": "none"})
        return {"state": "none"}

    # --- gait check (docs/API.md "Gait check", D58): plates only, no board ---
    @app.get("/api/v1/gaitcheck")
    def get_gaitcheck():
        return hub.gaitcheck.status() if hub.gaitcheck else {"running": False}

    @app.post("/api/v1/gaitcheck")
    def start_gaitcheck(body: GaitCheckBody):
        v = hub.vicon
        if v is None:
            raise ApiError("not_connected", 409, "Vicon not connected: the gait check needs the plates (POST /api/v1/vicon/connect)")
        try:
            plates = hub.study.plates if hub.study else default_plates(list(v.plates))
        except ValueError as e:
            raise ApiError("invalid", 422, str(e)) from None
        old, hub.gaitcheck = hub.gaitcheck, None
        if old is not None:
            old.stop("restarted")
        gc = GaitCheck(body, plates, hub.broadcast, hub.log_command, hub.vicon_clock.to_pc, hub.pc)
        hub.gaitcheck = gc
        st = gc.status()
        hub.broadcast({"type": "gaitcheck", "event": "STATUS", **st})
        hub.log_command("GAITCHECK", {"start": body.model_dump(), "plates": plates})
        return st

    @app.delete("/api/v1/gaitcheck")
    def stop_gaitcheck():
        gc = hub.gaitcheck
        if gc is None:
            return {"running": False}
        gc.stop()
        return gc.status()

    @app.post("/api/v1/study/gait")
    def study_gait(body: GaitBody | None = None):
        st = study_need()
        if hub.vicon is None:
            raise ApiError("not_connected", 409, "Vicon not connected")
        b = hub.need()
        if not b.last or b.last.state != "ARMED":
            raise ApiError("board_rejected", 409, f"board is {b.last.state if b.last else None}: Arm first (starts the recording)")
        try:
            st.record_gait((body or GaitBody()).duration_s)
        except RuntimeError as e:
            raise ApiError("board_rejected", 409, str(e)) from None
        return st.status()

    @app.post("/api/v1/study/start")
    def study_start(body: StudyStartBody | None = None):
        only("production")
        st, b = study_need(), hub.need()
        if hub.vicon is None:
            raise ApiError("not_connected", 409, "Vicon not connected")
        if not b.last or b.last.state != "ARMED":
            raise ApiError("board_rejected", 409, f"board is {b.last.state if b.last else None}: Arm first")
        if not (hub.zero and hub.zero["ok"]):     # D63: plates zeroed in Nexus and checked empty, this Vicon connection
            raise ApiError("board_rejected", 409, "check the empty plates first: treadmill empty, zero in Nexus, then "
                           "'Check empty plates' on BumpemActivation" + (f" (last check: {hub.zero['message']})" if hub.zero else ""))
        if hub.log is None:                       # a block without data is lost (2026-11-16: Stop rec before Start)
            raise ApiError("board_rejected", 409, "not recording: start the recording first (BumpemActivation does it at Start)")
        body = body or StudyStartBody()
        try:
            i = st.check_start(body.use_anyway)
        except RuntimeError as e:
            raise ApiError("board_rejected", 409, str(e)) from None
        sync = hub.sync_info()                    # handshake: every clock on the station PC's (D49)
        hub.log_command("SYNC", sync)
        if not sync["in_sync"]:
            raise ApiError("board_rejected", 409, "clocks not in sync: " + "; ".join(sync["problems"]))
        blk, p = st.p.blocks[i], hub.call(b.get)
        want = st.p.subject.baseline_n
        if want is not None and abs(p["baseline_n"] - want) > 0.01:
            raise ApiError("board_rejected", 409, f"board baseline {p['baseline_n']:g} N, the protocol wants {want:g} N: "
                           "Release, then Arm on BumpemActivation (it sets the baseline)")
        study_mods.clear()
        study_mods.update(m for m in geometry.MODULE_ANGLE_DEG if p.get(f"ch_{m}", 0) >= 1)
        limit = p["fmax_n"] - p["baseline_n"]
        angles = ({float(it["angle_deg"]) for it in blk.pattern_items[:blk.n_perturbations]} if blk.pattern_items
                  else set(blk.directions_deg))
        for a in angles:
            try:
                amps = geometry.split(a, st.amplitude_n(blk), study_mods)
            except ValueError as e:
                raise ApiError("board_rejected", 409, f"block {i + 1}: {e}") from None
            if max(amps.values()) > limit:
                raise ApiError("board_rejected", 409, f"block {i + 1}: {max(amps.values()):.1f} N on one rope is above "
                               f"Max force − baseline ({limit:g} N)")
        try:
            st.start(body.fixed_ms, body.use_anyway)
        except RuntimeError as e:
            raise ApiError("board_rejected", 409, str(e)) from None
        return st.status()

    @app.post("/api/v1/study/stop")
    def study_stop():
        st = study_need()
        st.stop()
        return st.status()

    @app.post("/api/v1/study/export")
    def study_export():
        st = study_need()
        if st.state in ("running", "gait"):
            raise ApiError("board_rejected", 409, f"study is {st.state}: wait for the block to end, or stop it")
        if hub.log is not None:
            raise ApiError("board_rejected", 409, "still recording: Stop rec first, so the last file is complete")
        params = None
        if hub.board is not None:
            try:
                params = hub.call(hub.board.get)
            except Exception:                        # board gone: the zip still has the recordings
                params = None
        saved = json.loads(hub.settings_path.read_text()) if hub.settings_path and hub.settings_path.is_file() else None
        t0 = hub.study_t0 or datetime.now()
        days = sorted({t0.strftime("%Y%m%d"), datetime.now().strftime("%Y%m%d")})
        subj = st.p.subject
        sessions_dir.mkdir(parents=True, exist_ok=True)
        res = session.export(hub.log_dir, session.zip_name(subj.subject_id, subj.study_name, t0), hub.study_stems,
                             {"protocol.json": st.protocol(), "study.json": {**st.status(), "loaded": t0.isoformat(timespec="seconds"),
                                                                             "exported": _wall(), "recordings": hub.study_stems},
                              "params.json": params, "settings.json": saved},
                             [hub.errlog.path(d) for d in days], out_dir=sessions_dir)
        hub.last_export = Path(res["file"])
        hub.log_command("STUDY", {"export": res["name"]})
        return res

    @app.get("/api/v1/study/export")
    def study_export_file():
        f = hub.last_export
        if f is None or not f.is_file():
            raise ApiError("not_found", 404, "no session zip since the server started (POST /api/v1/study/export)")
        return FileResponse(f, media_type="application/zip", filename=f.name)

    @app.get("/api/v1/studies")
    def studies():
        seen, out = set(), []
        for d in session_dirs:
            for s in session.saved(d) if d.is_dir() else []:
                if s["name"] not in seen:
                    seen.add(s["name"]); out.append(s)
        return out

    @app.get("/api/v1/studies/{name}/protocol")
    def studies_protocol(name: str):
        p = next((x for d in session_dirs if (x := session.saved_protocol(d, name)) is not None), None)
        if p is None:
            raise ApiError("not_found", 404, f"no saved session {name!r} in the sessions folder")
        return p

    # --- live stream ---
    @app.websocket("/api/v1/stream")
    async def stream(ws: WebSocket, telemetry_hz: float = Query(30, gt=0, le=1000)):
        await ws.accept()
        q = hub.subscribe()
        period, last_t = 1.0 / telemetry_hz, {"telemetry": 0.0, "vicon": 0.0}
        thin = _MedianThin()

        async def receive():
            while True:
                msg = await ws.receive_json()
                if isinstance(msg, dict) and msg.get("type") == "estop" and hub.board is not None:
                    hub.board.estop()

        rx = asyncio.create_task(receive())
        try:
            while not rx.done():
                try:
                    item = await asyncio.wait_for(q.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if item["type"] == "telemetry":
                    thin.add(item)
                if item["type"] in last_t:            # thinned for display, each type on its own
                    now = time.monotonic()
                    if now - last_t[item["type"]] < period:
                        continue
                    last_t[item["type"]] = now
                    if item["type"] == "telemetry":
                        item = thin.take(item)
                try:
                    await ws.send_json(item)
                except (WebSocketDisconnect, RuntimeError):   # the page closed while we were sending
                    break
        except WebSocketDisconnect:
            pass
        finally:
            rx.cancel()
            hub.unsubscribe(q)

    # --- browser UI (same origin as the API) ---
    if ui_dir:
        if Path(ui_dir).is_dir():
            app.mount("/ui", StaticFiles(directory=ui_dir, html=True), name="ui")

            @app.middleware("http")
            async def ui_no_cache(request, call_next):   # after an update the browser must not keep the old page
                response = await call_next(request)
                if request.url.path.startswith("/ui"):
                    response.headers["Cache-Control"] = "no-cache"
                return response

            @app.get("/", include_in_schema=False)
            def root():
                return RedirectResponse("/ui/testing.html" if mode == "testing" else "/ui/")

    return app
