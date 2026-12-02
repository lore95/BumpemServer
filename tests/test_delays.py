"""Plate delay test (D65): a weight on a force plate, tied to the rope; the delay report finds when the plate sees the pull."""
import csv
import json

from bumpem import delays

SENT = 100.0          # server sends the pulse (PC clock, s)
START_MS = 2000       # board start (board clock); board 0 ms = PC 98.0 s
ROPE_S = 100.030      # rope force rises (PC)
PLATE_S = 100.035     # the weight gets lighter (real time); Vicon stamps it 8 ms later
LAT_MS = 8.0


def write(tmp_path, plate=True, walking=False):
    ev, fr, vi = tmp_path / "events_x.csv", tmp_path / "force_x.csv", tmp_path / "vicon_x.csv"
    with ev.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_ms", "kind", "args", "pc_s"])
        cmd = {"pulse_id": 1, "amps": {"A": 20}, "delay_ms": 0, "rise_ms": 20, "dur_ms": 300, "fall_ms": 20, "sent_pc": SENT}
        w.writerow([START_MS - 3, "CMD", json.dumps(cmd), SENT])
        w.writerow([START_MS, "PSTART", "1", SENT + 0.003])
    with fr.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(delays_header())
        for ms in range(1000, 3000, 10):
            pc = 98.0 + ms / 1000
            a = 24.0 if pc >= ROPE_S else 4.0
            w.writerow([ms, "ARMED", 1 if START_MS <= ms <= START_MS + 300 else 0, 4 if ms < START_MS else 24, a, 0]
                       + [4, 4, 0] * 3 + [f"{pc:.4f}"])
    with vi.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["host_s", "frame", "sub", "board_ms", "Fz_Left", "Fz_Right", "pc_s", "latency_ms"])
        for k in range(99000, 101000):                      # 1 kHz, real time k / 1000 s
            real = k / 1000
            left = 98.0 - (14.0 if plate and real >= PLATE_S else 0.0) + (0.3 if k % 2 else -0.3)
            if walking:                                      # a person on the plate: 0 / 700 N every 0.35 s
                left = 700.0 if (k // 350) % 2 else 0.0
            w.writerow([real + 0.01, k // 10, k % 10, "", f"{left:.2f}", "0.10", f"{real + LAT_MS / 1000:.4f}", LAT_MS])
    return ev, fr, vi


def delays_header():
    return ["time_ms", "state", "pulse_id"] + [f"{k}_{c}" for c in "ABCD" for k in ("target", "measured", "dac")] + ["pc_s"]


def test_plate_delay(tmp_path):
    rep = delays.analyze(*write(tmp_path))
    r = rep["pulses"][0]
    assert r["plate"] == "Left" and r["plate_n"] == -14.3        # lighter: the rope lifts it
    assert abs(r["plate_ms"] - 35) <= 1                          # Vicon latency taken off
    assert abs(r["rope_plate_ms"] - 5) <= 10                     # rope start known to one board sample
    assert "plate (server sends" in rep["text"]


def test_no_weight_no_plate(tmp_path):
    rep = delays.analyze(*write(tmp_path, plate=False))
    assert "plate_ms" not in rep["pulses"][0] and "plate ms" not in rep["text"]


def test_person_walking_is_not_a_weight(tmp_path):
    rep = delays.analyze(*write(tmp_path, walking=True))
    assert "plate_ms" not in rep["pulses"][0]


def _rope(level=4.0, amp=30.0, ramp=50.0, delay=12.0, noise=1.0, seed=1):
    """Board samples every 10 ms: rest `level` ± noise, then a ramp starting `delay` ms after the board start (t = 0)."""
    import random
    rnd = random.Random(seed)
    out = []
    for ti in range(-200, 400, 10):
        f = level + (0 if ti < delay else min(amp, amp * (ti - delay) / ramp))
        out.append((ti, f + rnd.uniform(-noise, noise), 0.0, 100 + ti / 1000))
    return [a for a in out if a[0] >= 0], level


def test_start_traced_back_on_a_fast_ramp():
    """D67: the 2 N moment between two samples, from the clear rise; truth = delay + ramp × 2 / amp."""
    after, level = _rope(ramp=50, delay=12)
    t0, pc, how = delays._start(after, level, 30, 50)
    assert how == "rise" and abs(t0 - (12 + 50 * 2 / 30)) < 2.5 and abs(pc - (100 + t0 / 1000)) < 1e-6


def test_start_slow_ramp_uses_the_crossing():
    after, level = _rope(ramp=150, delay=12)
    t0, _, how = delays._start(after, level, 30, 150)
    assert how == "crossing" and t0 % 10 == 0 and 20 <= t0 <= 40
