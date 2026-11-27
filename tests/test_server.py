"""Server API against the real-time simulator (docs/API.md, board endpoints)."""
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from bumpem.server import create_app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def sim(client):
    assert client.post("/api/v1/connect", json={"port": "sim"}).status_code == 200
    return client


def err(r):
    return r.json()["error"]["code"]


def test_not_connected(client):
    r = client.post("/api/v1/arm")
    assert r.status_code == 409 and err(r) == "not_connected"
    assert client.get("/api/v1/info").json()["board"] is None


def test_info_and_params(sim):
    info = sim.get("/api/v1/info").json()
    assert info["api"] == "1.0" and info["board"]["proto"] == "1"
    p = sim.get("/api/v1/params").json()
    assert p["kff"] == 7.5 and len(p) == 32
    p = sim.patch("/api/v1/params", json={"kff": 2, "baseline_n": 3}).json()
    assert p["kff"] == 2 and p["baseline_n"] == 3


def test_lost_link_is_503(sim):
    def gone(_data):
        raise OSError(6, "Device not configured")       # what pyserial raises after the USB is unplugged
    sim.app.state.hub.board._link.write = gone
    r = sim.get("/api/v1/params")
    assert r.status_code == 503 and err(r) == "board_lost"
    assert sim.get("/api/v1/info").status_code == 503


def test_params_rejection_names_key(sim):
    r = sim.patch("/api/v1/params", json={"kff": 3, "fmax_n": 250})
    assert r.status_code == 409 and err(r) == "board_rejected"
    assert r.json()["error"]["message"].startswith("fmax_n:")
    assert sim.get("/api/v1/params").json()["kff"] == 3   # applied before the rejection


def test_invalid_body(sim):
    r = sim.post("/api/v1/pulse", json={"amps": {"C": 10}})
    assert r.status_code == 422 and err(r) == "invalid"
    r = sim.post("/api/v1/pulse", json={"amps": {"C": 10}, "rise_ms": 400, "dur_ms": 600, "fall_ms": 300})
    assert r.status_code == 422 and err(r) == "invalid"


def test_pulse_disarmed_rejected(sim):
    r = sim.post("/api/v1/pulse", json={"amps": {"C": 10}, "rise_ms": 50, "dur_ms": 600, "fall_ms": 50})
    assert r.status_code == 409 and err(r) == "board_rejected"
    assert "not armed" in r.json()["error"]["message"]


def wait_state(client, state, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get("/api/v1/status").json()
        if s["state"] == state:
            return s
        time.sleep(0.05)
    pytest.fail(f"state {state} not reached: {s}")


def test_arm_pulse_abort_estop(sim):
    sim.patch("/api/v1/params", json={"arm_ms": 0})
    assert sim.post("/api/v1/arm").status_code == 200
    wait_state(sim, "ARMED")
    r1 = sim.post("/api/v1/pulse", json={"amps": {"c": 10}, "rise_ms": 0, "dur_ms": 50, "fall_ms": 0})
    assert r1.json() == {"pulse_id": 1, "warning": None}
    time.sleep(0.2)
    r2 = sim.post("/api/v1/pulse", json={"amps": {"C": 10}, "rise_ms": 0, "dur_ms": 1000, "fall_ms": 0})
    assert r2.json() == {"pulse_id": 2, "warning": None}
    assert sim.post("/api/v1/abort").status_code == 200
    assert sim.post("/api/v1/estop").status_code == 200
    wait_state(sim, "ESTOP")


def test_stream_telemetry_and_estop(sim):
    with sim.websocket_connect("/api/v1/stream?telemetry_hz=50") as ws:
        msg = ws.receive_json()
        while msg["type"] != "telemetry":
            msg = ws.receive_json()
        assert set(msg["target"]) == {"A", "B", "C", "D"}
        ws.send_json({"type": "estop"})
        for _ in range(200):
            msg = ws.receive_json()
            if msg["type"] == "event" and msg["kind"] == "STATE" and msg["args"] == ["ESTOP"]:
                break
        else:
            pytest.fail("no ESTOP event")


def test_geometry_without_board(client):
    g = client.get("/api/v1/geometry").json()
    assert g["modules"]["D"] == {"angle_deg": 180.0, "enabled": None} and g["reachable"] is None


def test_perturbation_split_and_reach(sim):
    # setup 2026-10-02: A left, C right, D back; B (front) not installed
    sim.patch("/api/v1/params", json={"ch_A": 1, "ch_B": 0, "ch_C": 1, "ch_D": 1, "arm_ms": 0})
    g = sim.get("/api/v1/geometry").json()
    assert g["reachable"] == [{"from_deg": 90.0, "to_deg": -90.0}] and g["modules"]["B"]["enabled"] is False

    r = sim.post("/api/v1/perturbation", json={"angle_deg": 45, "amplitude_n": 20,
                                               "phase1_ms": 50, "dur_ms": 400, "phase2_ms": 50})
    assert r.status_code == 422 and err(r) == "invalid" and "module B" in r.json()["error"]["message"]

    sim.post("/api/v1/arm")
    wait_state(sim, "ARMED")
    base = sim.get("/api/v1/params").json()["baseline_n"]
    r = sim.post("/api/v1/perturbation", json={"angle_deg": 135, "amplitude_n": 20,
                                               "phase1_ms": 0, "dur_ms": 300, "phase2_ms": 0})
    assert r.status_code == 200
    assert r.json() == {"pulse_id": 1, "amps": {"A": 14.14, "D": 14.14}, "warning": None}
    end = time.time() + 2
    while time.time() < end:                       # board target reaches baseline + split amplitude
        t = sim.get("/api/v1/status").json()["telemetry"]["target"]
        if t["D"] > base + 14 and t["A"] > base + 14:
            break
        time.sleep(0.02)
    else:
        pytest.fail(f"pulse not seen in targets: {t}")
    assert t["B"] == pytest.approx(0, abs=0.01) or t["B"] <= base     # B untouched

    r = sim.post("/api/v1/perturbation", json={"angle_deg": 135, "amplitude_n": 20,
                                               "phase1_ms": 0, "dur_ms": 300, "phase2_ms": 0})
    assert r.status_code == 409 and r.json()["error"]["message"] == "busy"   # one pulse at a time (firmware)
    time.sleep(0.4)
    wait_state(sim, "ARMED")
    r = sim.post("/api/v1/perturbation", json={"angle_deg": 270, "amplitude_n": 10,
                                               "phase1_ms": 0, "dur_ms": 100, "phase2_ms": 0})
    assert r.status_code == 200, r.json()
    assert r.json()["amps"] == {"C": 10}


def test_ui_served_when_folder_exists(tmp_path):
    (tmp_path / "index.html").write_text("<title>ui</title>")
    with TestClient(create_app(ui_dir=str(tmp_path))) as c:
        r = c.get("/", follow_redirects=False)
        assert r.status_code in (302, 307) and r.headers["location"] == "/ui/"
        r = c.get("/ui/")
        assert "<title>ui</title>" in r.text and r.headers["cache-control"] == "no-cache"
        assert "cache-control" not in c.get("/api/v1/info").headers
    with TestClient(create_app(ui_dir=str(tmp_path / "missing"))) as c:
        assert c.get("/ui/").status_code == 404


def test_modules_set_at_connect():
    with TestClient(create_app(modules="ACD")) as c:
        c.post("/api/v1/connect", json={"port": "sim"})
        p = c.get("/api/v1/params").json()
        assert (p["ch_A"], p["ch_B"], p["ch_C"], p["ch_D"]) == (1, 0, 1, 1)
        assert c.get("/api/v1/geometry").json()["reachable"] == [{"from_deg": 90.0, "to_deg": -90.0}]


def test_modules_applied_once_disarmed():
    app = create_app()
    with TestClient(app) as c:
        hub = app.state.hub
        c.post("/api/v1/connect", json={"port": "sim"})
        c.patch("/api/v1/params", json={"arm_ms": 0})
        c.post("/api/v1/arm")
        wait_state(c, "ARMED")
        hub.modules = "ACD"
        hub.apply_modules()                      # armed: channels can't change yet
        assert hub.modules_pending
        c.post("/api/v1/release", json={"ms": 0})
        end = time.time() + 3
        while time.time() < end and hub.modules_pending:
            time.sleep(0.05)
        p = c.get("/api/v1/params").json()
        assert not hub.modules_pending and (p["ch_B"], p["ch_D"]) == (0, 1)


def test_concurrent_connects_leave_one_working_board():
    import threading
    app = create_app()
    with TestClient(app) as c:
        hub = app.state.hub
        ts = [threading.Thread(target=hub.connect, args=("sim",)) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=10)
        assert c.get("/api/v1/info").json()["board"]["proto"] == "1"


def test_testing_mode_pull_restores_everything():
    app = create_app(mode="testing", modules="ACD")
    with TestClient(app) as c:
        c.post("/api/v1/connect", json={"port": "sim"})
        before = c.get("/api/v1/params").json()
        peak = {"C": 0.0, "A": 0.0}
        app.state.hub.board.add_listener(
            lambda m: [peak.__setitem__(k, max(peak[k], m.target[k])) for k in peak] if hasattr(m, "target") else None)
        r = c.post("/api/v1/test/pull", json={"module": "c", "force_n": 5, "dur_ms": 300})
        assert r.status_code == 200, r.json()
        assert r.json()["module"] == "C"
        assert peak["C"] == pytest.approx(5, abs=0.2) and peak["A"] == 0      # only C pulled, from 0 N to 5 N
        assert c.get("/api/v1/status").json()["state"] == "DISARMED"
        assert c.get("/api/v1/params").json() == before                        # every parameter restored
        assert c.get("/api/v1/info").json()["mode"] == "testing"


def test_modes_refuse_each_other():
    with TestClient(create_app(mode="testing")) as c:
        c.post("/api/v1/connect", json={"port": "sim"})
        for path, body in [("/api/v1/arm", None), ("/api/v1/pulse", {"amps": {"C": 5}, "rise_ms": 0, "dur_ms": 100, "fall_ms": 0})]:
            r = c.post(path, json=body)
            assert r.status_code == 409 and err(r) == "wrong_mode"
    with TestClient(create_app()) as c:
        c.post("/api/v1/connect", json={"port": "sim"})
        r = c.post("/api/v1/test/pull", json={"module": "C", "force_n": 5, "dur_ms": 300})
        assert r.status_code == 409 and err(r) == "wrong_mode"


# ---------- saved settings and recording (docs/API.md) ----------
@pytest.fixture
def kept(tmp_path):
    """Server with a settings file and a log folder in a temp dir."""
    with TestClient(create_app(settings=str(tmp_path / "settings.json"), log_dir=str(tmp_path / "Logs"))) as c:
        c.tmp = tmp_path
        yield c


def _connect(c):
    assert c.post("/api/v1/connect", json={"port": "sim"}).status_code == 200


def _wait_state(c, state, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if c.get("/api/v1/status").json()["state"] == state:
            return
        time.sleep(0.02)
    raise AssertionError(f"never reached {state}")


def test_settings_saved_and_applied_at_connect(kept):
    _connect(kept)
    assert kept.get("/api/v1/settings").json()["params"] is None
    kept.patch("/api/v1/params", json={"kff": 2, "baseline_n": 3, "offset_A": -4.25})
    s = kept.post("/api/v1/settings").json()
    assert s["params"]["kff"] == 2 and s["saved"] and not any(k.startswith("ch_") or k == "wd_ms" for k in s["params"])
    kept.post("/api/v1/disconnect")
    _connect(kept)                                       # a new simulator = a replugged Teensy: firmware defaults
    p = kept.get("/api/v1/params").json()
    assert (p["kff"], p["baseline_n"], p["offset_A"]) == (2, 3, -4.25)
    s = kept.get("/api/v1/settings").json()
    assert s["applied"] and not s["pending"] and s["message"] is None


def test_settings_order_baseline_and_cap(kept):
    """Saved cap below the board's current baseline: needs the second pass."""
    (kept.tmp / "settings.json").write_text('{"saved": "x", "params": {"fmax_n": 4, "baseline_n": 2}}')
    _connect(kept)
    p = kept.get("/api/v1/params").json()
    assert (p["fmax_n"], p["baseline_n"]) == (4, 2)
    assert kept.get("/api/v1/settings").json()["message"] is None


def test_settings_wait_for_disarmed(kept):
    _connect(kept)
    kept.patch("/api/v1/params", json={"kff": 2, "arm_ms": 0})
    kept.post("/api/v1/settings")
    kept.patch("/api/v1/params", json={"kff": 5})
    kept.post("/api/v1/arm"); _wait_state(kept, "ARMED")
    hub = kept.app.state.hub
    hub.apply_settings()                                 # as at a connect while armed
    assert hub.settings_pending and kept.get("/api/v1/params").json()["kff"] == 5
    kept.post("/api/v1/release", json={"ms": 0}); _wait_state(kept, "DISARMED")
    end = time.monotonic() + 2
    while hub.settings_pending and time.monotonic() < end:
        time.sleep(0.02)
    assert kept.get("/api/v1/params").json()["kff"] == 2


def test_settings_again_after_board_restart(kept):
    """Teensy reset with the USB link kept (2026-10-27, 2026-11-03: a test ran on kff 7.5): saved values go back on."""
    _connect(kept)
    kept.patch("/api/v1/params", json={"kff": 2, "baseline_n": 4})
    kept.post("/api/v1/settings")
    kept.post("/api/v1/log/start")
    time.sleep(1.3)                                      # uptime must be > 1 s for the jump back to count
    hub = kept.app.state.hub
    hub.board._link.reboot()
    end = time.monotonic() + 3
    while not hub.board_restarts and time.monotonic() < end:
        time.sleep(0.02)
    p = kept.get("/api/v1/params").json()
    assert (p["kff"], p["baseline_n"]) == (2, 4)
    events = Path(kept.post("/api/v1/log/stop").json()["events_file"]).read_text()
    assert "RESTART" in events and "settings applied" in events


def test_settings_delete_and_off(kept, client):
    _connect(kept)
    kept.post("/api/v1/settings")
    assert kept.delete("/api/v1/settings").json()["params"] is None and not (kept.tmp / "settings.json").exists()
    _connect(client)                                     # server started without a settings file
    r = client.post("/api/v1/settings")
    assert r.status_code == 422 and client.get("/api/v1/settings").json()["file"] is None


def test_recording(kept):
    assert kept.post("/api/v1/log/start").status_code == 409            # not connected
    _connect(kept)
    assert kept.get("/api/v1/log").json() == {"recording": False, "file": None, "events_file": None, "vicon_file": None,
                                              "rows": 0, "vicon_rows": 0, "duration_s": 0}
    assert kept.get("/api/v1/log/file").status_code == 404              # nothing recorded yet
    kept.patch("/api/v1/params", json={"arm_ms": 0})
    r = kept.post("/api/v1/log/start", json={"label": "closedloop_A"}).json()
    assert r["recording"] and r["file"].endswith("_closedloop_A.csv")
    assert kept.post("/api/v1/log/start").status_code == 409            # already recording
    assert kept.get("/api/v1/log/file").status_code == 409              # still recording
    kept.post("/api/v1/arm"); _wait_state(kept, "ARMED")
    pid = kept.post("/api/v1/perturbation", json={"angle_deg": 90, "amplitude_n": 10, "phase1_ms": 20, "dur_ms": 120, "phase2_ms": 20}).json()["pulse_id"]
    time.sleep(0.4)
    done = kept.post("/api/v1/log/stop").json()
    assert not done["recording"] and done["rows"] > 20 and done["duration_s"] > 0.2
    force = open(done["file"]).read().splitlines()
    assert force[0].startswith("time_ms,state,pulse_id,target_A,measured_A,dac_A") and len(force) == done["rows"] + 1
    assert max(float(l.split(",")[3]) for l in force[1:]) > 10          # target_A went above baseline + 10 N
    import csv, json
    rows = list(csv.DictReader(open(done["events_file"])))
    cmd = json.loads(next(r["args"] for r in rows if r["kind"] == "CMD"))
    assert cmd["pulse_id"] == pid and cmd["angle_deg"] == 90 and cmd["amps"] == {"A": 10.0}
    assert {"PSTART", "PEND"} <= {r["kind"] for r in rows}
    assert kept.post("/api/v1/log/stop").json()["recording"] is False   # idle stop is fine
    dl = kept.get("/api/v1/log/file")
    assert dl.status_code == 200 and dl.content == Path(done["file"]).read_bytes()
    assert dl.headers["content-type"].startswith("text/csv") and Path(done["file"]).name in dl.headers["content-disposition"]
    assert kept.get("/api/v1/log/file?kind=events").content == Path(done["events_file"]).read_bytes()
    assert kept.get("/api/v1/log/file?kind=vicon").status_code == 404   # recorded without Vicon
    assert kept.get("/api/v1/log/file?kind=other").status_code == 422
    assert kept.post("/api/v1/log/start", json={"label": "bad label!"}).status_code == 422


def test_recording_stops_at_disconnect(kept):
    _connect(kept)
    f = kept.post("/api/v1/log/start").json()["file"]
    time.sleep(0.1)
    kept.post("/api/v1/disconnect")
    assert kept.app.state.hub.log is None and len(open(f).read().splitlines()) > 1


def test_vicon_recorded_with_the_board(kept):
    v = kept.get("/api/v1/vicon").json()
    assert not v["connected"] and v["default_host"] is None
    assert kept.post("/api/v1/vicon/connect", json={"host": "no port"}).status_code == 422
    v = kept.post("/api/v1/vicon/connect", json={"host": "sim"}).json()
    assert v["connected"] and v["plates"] == ["Left", "Right"]
    with kept.websocket_connect("/api/v1/stream?telemetry_hz=50") as ws:
        m = ws.receive_json()
        while m["type"] != "vicon":
            m = ws.receive_json()
        assert set(m["fz"]) == {"Left", "Right"} and m["frame"] > 0
    _connect(kept)
    kept.patch("/api/v1/params", json={"arm_ms": 0})
    kept.post("/api/v1/arm"); _wait_state(kept, "ARMED"); time.sleep(0.1)
    assert kept.get("/api/v1/log").json()["vicon_file"] is None          # arming alone records nothing
    r = kept.post("/api/v1/log/start", json={"label": "lr20"}).json()
    assert r["recording"] and Path(r["vicon_file"]).name == Path(r["file"]).name.replace("force_", "vicon_")
    time.sleep(0.6)
    kept.post("/api/v1/release", json={"ms": 0}); _wait_state(kept, "DISARMED")
    assert kept.get("/api/v1/log").json()["recording"]                  # Release does not stop the recording
    done = kept.post("/api/v1/log/stop").json()
    assert not done["recording"] and done["vicon_rows"] > 100            # ~1000 subsamples/s (slow CI: fewer)
    rows = open(done["vicon_file"]).read().splitlines()
    assert rows[0] == "host_s,frame,sub,board_ms,Fz_Left,Fz_Right,pc_s,latency_ms" and len(rows) == done["vicon_rows"] + 1
    assert all(row.split(",")[3] for row in rows[1:])                  # board time on every row
    import csv, json
    ev = csv.DictReader(open(done["events_file"]))
    clock, first = next(ev), next(ev)
    assert clock["kind"] == "CLOCK" and float(json.loads(clock["args"])["pc_s"]) > 0 and "T" in json.loads(clock["args"])["wall"]
    assert first["kind"] == "PARAMS" and json.loads(first["args"])["kff"] == 7.5 and first["pc_s"]
    assert sum(bool(row.split(",")[-2]) for row in rows[1:]) > 0.5 * done["vicon_rows"]   # pc_s once the Vicon fit exists
    assert kept.get("/api/v1/log/file?kind=vicon").content == Path(done["vicon_file"]).read_bytes()
    kept.post("/api/v1/vicon/disconnect")                                # recording without Vicon: no vicon file
    assert kept.post("/api/v1/log/start").json()["vicon_file"] is None
    kept.post("/api/v1/vicon/connect", json={"host": "sim"})            # joins the running recording
    time.sleep(0.2)
    done = kept.post("/api/v1/log/stop").json()
    assert done["vicon_file"] and done["vicon_rows"] > 0


def test_thinned_telemetry_is_median_of_samples():
    from bumpem.server import _MedianThin
    thin = _MedianThin()
    samples = [{"type": "telemetry", "t_ms": t, "measured": {"A": a, "C": 5.0}} for t, a in
               ((10, 4.0), (20, 95.0), (30, 4.2))]                     # one spike between two normal readings
    for s in samples:
        thin.add(s)
    out = thin.take(samples[-1])
    assert out["measured"] == {"A": 4.2, "C": 5.0} and out["t_ms"] == 30 and samples[1]["measured"]["A"] == 95.0
    thin.add(samples[0])
    assert thin.take(samples[0])["measured"]["A"] == 4.0                # starts over after each message


def test_reliable_force_warning(sim):
    """D56: pulls above reliable_n per rope are sent, with a warning; info says the value."""
    assert sim.get("/api/v1/info").json()["reliable_n"] == 50
    sim.patch("/api/v1/params", json={"arm_ms": 0, "ch_A": 1, "ch_B": 1, "ch_C": 1, "ch_D": 1})
    sim.post("/api/v1/arm")
    wait_state(sim, "ARMED")
    r = sim.post("/api/v1/perturbation", json={"angle_deg": 135, "amplitude_n": 60, "phase1_ms": 0, "dur_ms": 100,
                                               "phase2_ms": 0})
    assert r.status_code == 200 and r.json()["warning"] is None             # 42 N per rope on a diagonal
    time.sleep(0.4)                                                         # one pulse at a time
    r = sim.post("/api/v1/pulse", json={"amps": {"C": 60}, "delay_ms": 0, "rise_ms": 0, "dur_ms": 100, "fall_ms": 0})
    assert r.status_code == 200 and r.json()["warning"].startswith("60 N on rope C is above 50 N")


def test_control_check_blocks_arm_on_firmware_defaults():
    """D62: i_full ≠ 20 or kff > 2 on a real board → /sync control.problems and Arm refused; the simulator only warns."""
    app = create_app(settings="")
    with TestClient(app) as c:
        hub = app.state.hub
        c.post("/api/v1/connect", json={"port": "sim"})
        c.patch("/api/v1/params", json={"arm_ms": 0})                       # sim defaults: kff 7.5, i_full 30
        ctl = c.get("/api/v1/sync").json()["control"]
        assert ctl["ok"] and len(ctl["warnings"]) == 2 and ctl["values"]["kff"] == 7.5
        hub.port = "COM9"                                                     # as a real board
        r = c.post("/api/v1/arm")
        assert r.status_code == 409 and err(r) == "board_rejected"
        assert "i_full 30" in r.json()["error"]["message"] and "kff 7.5" in r.json()["error"]["message"]
        assert not c.get("/api/v1/sync").json()["control"]["ok"]
        c.patch("/api/v1/params", json={"i_full": 20, "kff": 0.9})
        assert c.post("/api/v1/arm").status_code == 200
        assert c.get("/api/v1/sync").json()["control"]["ok"]
        hub.port = "sim"
        c.post("/api/v1/release")


def test_zero_check_flags_loaded_plates():
    """D63: plates checked as real ones (the simulator's are never empty: runner on them) → not ok, says why."""
    app = create_app(settings="")
    with TestClient(app) as c:
        assert c.post("/api/v1/vicon/zero-check", json={"nexus_zeroed": True}).status_code == 409   # no Vicon
        c.post("/api/v1/vicon/connect", json={"host": "sim"})
        app.state.hub.vicon.host = "192.168.1.60:801"                       # as Nexus
        z = c.post("/api/v1/vicon/zero-check", json={"nexus_zeroed": True}).json()
        assert not z["ok"] and z["checked"] == "plates" and "somebody or something on it" in z["message"]
        assert set(z["plates"]) == {"Left", "Right"} and z["plates"]["Left"]["max_n"] > 30
        assert c.get("/api/v1/vicon").json()["zero"]["ok"] is False
        app.state.hub.vicon.host = "sim"

