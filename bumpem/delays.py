"""Delay report from one recording (docs/API.md "Recording" → Delay report, DECISIONS D51). Plain csv: no pandas.

Per pulse (CMD row + the board's PSTART): command_ms = board start − server send − requested delay (USB + firmware);
rise_ms = board start → perturbation start: the rope force 2 N above its level of the 100 ms before the board start
(D66), traced back along the clear rise (D67: body movement and the 10 ms samples do not set it); lag_ms = measured force reaches half the amplitude after the
target does; ratio = plateau measured / target amplitude (pull strength). Study pulls (PERT): timing_error_ms = rope force
start − intended start (touch-down on the PC clock − Vicon latency + phase) → recommended System delay =
the one used + median timing error. Plate delay test (D65, a weight on a force plate tied to the rope): plate_ms = server
sent → the plate's Fz leaves its baseline (real time: sample pc_s − Vicon latency), minus the requested delay.
"""
from __future__ import annotations

import bisect
import csv
import json
import statistics
from pathlib import Path
from typing import Any

MIN_RISE_N = 2.0           # perturbation start: rope force this much above its level just before the board start (D66)
BASE_MS = 300              # noise and plateau baseline window before the board's start
START_BASE_MS = 100        # the level the 2 N start is counted from: the body moves the rope, so only just before
RISE_LO_N, RISE_LO_PCT, RISE_HI_PCT = 10.0, 0.25, 0.40   # the clear rise the start is traced back along (D67)
RISE_MIN_N_MS = 0.4        # traced back only on ramps of at least 0.4 N/ms (4 N per 10 ms sample, well above the rope's noise);
                           # slower ramps: first crossing (checked against the plate, 2026-12-02: traced SD 2.3 / 4.9 ms vs
                           # crossing 3.5 / 6.5 ms at 20 / 50 ms ramps; at 150 ms traced was worse, 18.6 vs 15.1)
PLATE_MIN_N, PLATE_SD, PLATE_RUN = 2.0, 5, 5    # plate start: Fz off its baseline by max(5 SD, 2 N), 5 samples in a row (1 kHz: 5 ms)
PLATE_STILL_N = 15.0       # a plate counts only if its baseline spans less than this: a weight standing still, not a person walking


def _f(x: str) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _load(events: Path, force: Path, vicon: Path | None):
    with events.open(newline="") as f:
        ev = list(csv.DictReader(f))
    with force.open(newline="") as f:
        fr = [r for r in csv.DictReader(f)]
    t = [int(r["time_ms"]) for r in fr]
    lat, plates = [], {"t": [], "fz": {}}
    if vicon and vicon.is_file():
        with vicon.open(newline="") as f:
            rd = csv.DictReader(f)
            cols = [c for c in rd.fieldnames or [] if c.startswith("Fz_")]
            plates["fz"] = {c[3:]: [] for c in cols}
            for r in rd:
                v, pc = _f(r.get("latency_ms", "")), _f(r.get("pc_s", ""))
                if v is not None:
                    lat.append(v)
                if pc is None:                    # before the Vicon clock fit: no real time for it
                    continue
                plates["t"].append(pc - (v or 0) / 1000)
                for c in cols:
                    plates["fz"][c[3:]].append(_f(r[c]))
    return ev, fr, t, (statistics.median(lat) if lat else None), plates


def _plate(sent: float, p: dict, plates: dict) -> dict[str, Any]:
    """Plate delay test: the first sample after `sent` where a plate's Fz leaves its baseline; the plate that changes most."""
    t, best = plates["t"], None
    if not t:
        return {}
    end = sent + (p.get("delay_ms", 0) + p.get("dur_ms", 0) + 500) / 1000
    i0 = bisect.bisect_left(t, sent - BASE_MS / 1000)
    i1, i2 = bisect.bisect_left(t, sent), bisect.bisect_right(t, end)
    for name, fz in plates["fz"].items():
        base = [x for x in fz[i0:i1] if x is not None]
        win = [(t[i], x) for i, x in zip(range(i1, i2), fz[i1:i2]) if x is not None]
        if len(base) < 20 or not win:
            continue
        if max(base) - min(base) > PLATE_STILL_N:
            continue
        mu, sd = statistics.fmean(base), statistics.pstdev(base)
        thr = max(PLATE_SD * sd, PLATE_MIN_N)
        peak = max((x - mu for _, x in win), key=abs)
        onset = next((win[k][0] for k in range(len(win) - PLATE_RUN + 1)
                      if all(abs(win[k + j][1] - mu) > thr for j in range(PLATE_RUN))), None)
        if onset is not None and (best is None or abs(peak) > abs(best["plate_n"])):
            best = {"plate": name, "plate_n": round(peak, 1), "plate_onset": onset}
    return best or {}


def _pulses(ev: list[dict]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for r in ev:
        kind, args, pc = r["kind"], r["args"], _f(r.get("pc_s", ""))
        if kind == "CMD":
            d = json.loads(args)
            pid = d.get("pulse_id")
            if pid is None:
                continue
            amps = d.get("amps") or ({d["test_pull"]: d["force_n"]} if "test_pull" in d else {})
            out.setdefault(pid, {}).update(pid=pid, amps=amps, delay_ms=float(d.get("delay_ms", 0) or 0),
                                           phase1_ms=float(d.get("phase1_ms", d.get("rise_ms", 50)) or 0),
                                           dur_ms=float(d.get("dur_ms", 0) or 0),
                                           phase2_ms=float(d.get("phase2_ms", d.get("fall_ms", 50)) or 0),
                                           sent_pc=d.get("sent_pc"), cmd_pc=pc)
        elif kind == "PSTART":
            pid = int(args.split()[0])
            out.setdefault(pid, {}).update(start_ms=int(r["time_ms"]), start_pc=pc)
        elif kind == "PERT":
            d = json.loads(args)
            out.setdefault(d["pulse_id"], {}).update(pert=d)
    return out


def _start(after: list[tuple], level: float, amp: float, ramp_ms: float = 0.0) -> tuple[float | None, float | None, str | None]:
    """Perturbation start (D66, D67): a straight line fitted to the clear rise (the samples from the last one at or below
    `lo` to the first one above `hi`), traced back to level + 2 N; returns (board time, PC time, method). No clear rise
    (a weak pull) or a slow ramp: the first of 3 samples above 2 N."""
    if ramp_ms > 0 and amp / ramp_ms < RISE_MIN_N_MS:
        return _crossing(after, level)
    lo = min(RISE_LO_N, RISE_LO_PCT * amp)
    hi = max(lo + 3, RISE_HI_PCT * amp)
    k2 = next((k for k, a in enumerate(after) if a[1] - level > hi), None)
    k1 = None if k2 is None else next((k for k in range(k2 - 1, -1, -1) if after[k][1] - level <= lo), None)
    if k1 is not None and k2 - k1 >= 1:            # k1: the last sample before the rise (not an earlier body wobble)
        pts = after[k1:k2 + 1]
        n, mt = len(pts), statistics.fmean(a[0] for a in pts)
        mf = statistics.fmean(a[1] for a in pts)
        sxx = sum((a[0] - mt) ** 2 for a in pts)
        slope = sum((a[0] - mt) * (a[1] - mf) for a in pts) / sxx if sxx else 0.0
        if slope > 0 and n >= 2:
            t0 = mt + (level + MIN_RISE_N - mf) / slope
            pcs = [(a[0], a[3]) for a in pts if a[3] is not None]
            pc = None
            if len(pcs) >= 2:                      # board time → PC time along the same samples
                (ta, pa), (tb, pb) = pcs[0], pcs[-1]
                pc = pa + (t0 - ta) * (pb - pa) / (tb - ta) if tb != ta else pa
            return t0, pc, "rise"
    return _crossing(after, level)


def _crossing(after: list[tuple], level: float) -> tuple[float | None, float | None, str | None]:
    for k in range(len(after) - 2):
        if all(after[k + j][1] - level > MIN_RISE_N for j in range(3)):
            return after[k][0], after[k][3], "crossing"
    return None, None, None


def _measure(p: dict, fr: list[dict], t: list[int]) -> dict[str, Any]:
    """Rise, lag and ratio on the main module of one pulse (board clock: 10 ms per telemetry sample)."""
    if "start_ms" not in p or not p.get("amps"):
        return {}
    m, amp = max(p["amps"].items(), key=lambda kv: kv[1])
    s0 = p["start_ms"]
    base = [float(r[f"measured_{m}"]) for r, ti in zip(fr, t) if s0 - BASE_MS <= ti < s0]
    tbase = [float(r[f"target_{m}"]) for r, ti in zip(fr, t) if s0 - BASE_MS <= ti < s0]
    if len(base) < 5:
        return {"module": m, "amp_n": amp}
    mu, sd, tmu = statistics.fmean(base), statistics.pstdev(base), statistics.fmean(tbase)
    after = [(ti, float(r[f"measured_{m}"]), float(r[f"target_{m}"]), _f(r.get("pc_s", "")))
             for r, ti in zip(fr, t) if s0 <= ti <= s0 + p.get("dur_ms", 0) + 500]
    lvl = [float(r[f"measured_{m}"]) for r, ti in zip(fr, t) if s0 - START_BASE_MS <= ti < s0]
    onset, onset_pc, method = _start(after, statistics.fmean(lvl) if lvl else mu, amp, p.get("phase1_ms", 0))
    half_t = next((ti for ti, _, tg, _ in after if tg - tmu >= amp / 2), None)
    half_m = next((ti for ti, ms, _, _ in after if ms - mu >= amp / 2), None)
    lo, hi = s0 + p.get("phase1_ms", 0) + 50, s0 + p.get("dur_ms", 0) - p.get("phase2_ms", 0)
    plateau = [ms - mu for ti, ms, _, _ in after if lo <= ti <= hi]
    return {"module": m, "amp_n": round(amp, 1), "base_n": round(mu, 2), "noise_sd_n": round(sd, 2),
            "rise_ms": None if onset is None else round(onset - s0, 1), "onset_pc": onset_pc, "start_method": method,
            "lag_ms": None if half_t is None or half_m is None else half_m - half_t,
            "ratio": round(statistics.fmean(plateau) / amp, 2) if plateau and amp > 0 else None}


def analyze(events: Path, force: Path, vicon: Path | None = None) -> dict[str, Any]:
    ev, fr, t, vlat, plates = _load(Path(events), Path(force), Path(vicon) if vicon else None)
    rows, errors, used_latency, fixed = [], [], None, True
    for pid, p in sorted(_pulses(ev).items()):
        r: dict[str, Any] = {"pulse_id": pid, "delay_ms": p.get("delay_ms")}
        if "start_ms" not in p:                   # STOP / Release before it began, or the recording ended first
            r["note"] = "not started in this recording"
        sent = p.get("sent_pc") if p.get("sent_pc") is not None else p.get("cmd_pc")
        if sent is not None and p.get("start_pc") is not None:
            r["command_ms"] = round((p["start_pc"] - sent) * 1000 - (p.get("delay_ms") or 0), 1)
        r.update(_measure(p, fr, t))
        pl = _plate(sent, p, plates) if sent is not None else {}
        if pl:
            r.update(plate_ms=round((pl["plate_onset"] - sent) * 1000 - (p.get("delay_ms") or 0), 1),
                     plate=pl["plate"], plate_n=pl["plate_n"])
            if r.get("onset_pc") is not None:
                r["rope_plate_ms"] = round((pl["plate_onset"] - r["onset_pc"]) * 1000, 1)
        d = p.get("pert")
        if d and d.get("td_pc") is not None and r.get("onset_pc") is not None:
            intended = d["td_pc"] - (vlat or 0) / 1000 + d["phase_ms"] / 1000
            r["timing_error_ms"] = round((r["onset_pc"] - intended) * 1000, 1)
            errors.append(r["timing_error_ms"])
            fixed = "fixed_ms" in d                # D66: the compensation's fixed part; before: the whole System delay
            used_latency = d["fixed_ms"] if fixed else (d.get("latency_ms") or 0)
        r.pop("onset_pc", None)
        rows.append(r)
    rec = round(used_latency + statistics.median(errors), 1) if errors else None
    key = "recommended_fixed_ms" if fixed else "recommended_latency_ms"
    return {"pulses": rows, "vicon_latency_ms": vlat, key: rec, "text": _text(rows, vlat, rec, events, fixed)}


def _text(rows: list[dict], vlat: float | None, rec: float | None, events: Path, fixed: bool = True) -> str:
    def col(k):
        v = [r[k] for r in rows if r.get(k) is not None]
        return f"median {statistics.median(v):.1f}, min {min(v):.1f}, max {max(v):.1f} (n {len(v)})" if v else "–"
    plate = any(r.get("plate_ms") is not None for r in rows)
    out = [f"Delay report: {Path(events).name}", "",
           f"{'pulse':>5} {'tower':>5} {'amp N':>6} {'command ms':>10} {'rise ms':>7} {'lag ms':>6} {'ratio':>5} {'timing err ms':>13}"
           + (f" {'plate ms':>8} {'plate N':>7}" if plate else "")]
    for r in rows:
        f = lambda k, fmt="{:.1f}": "–" if r.get(k) is None else fmt.format(r[k])   # noqa: E731
        out.append(f"{r['pulse_id']:>5} {r.get('module', '–'):>5} {f('amp_n'):>6} {f('command_ms'):>10} {f('rise_ms', '{:.0f}'):>7} "
                   f"{f('lag_ms', '{:.0f}'):>6} {f('ratio', '{:.2f}'):>5} {f('timing_error_ms'):>13}"
                   + (f" {f('plate_ms'):>8} {f('plate_n'):>7}" if plate else "")
                   + (f"   {r['note']}" if r.get("note") else ""))
    out += ["", f"command (server → board start, minus the requested delay): {col('command_ms')} ms",
            f"rise (board start → rope force leaves its baseline):        {col('rise_ms')} ms",
            f"lag (measured reaches half the amplitude after the target): {col('lag_ms')} ms",
            f"ratio (plateau measured / target amplitude):                {col('ratio')}",
            f"Vicon latency (its own estimate, median):                   {'–' if vlat is None else f'{vlat:.1f} ms'}"]
    if plate:
        out += [f"plate (server sends → the weight on the plate moves):       {col('plate_ms')} ms",
                f"rope sensor start → plate start:                            {col('rope_plate_ms')} ms (rope start known to 10 ms)"]
    if rec is not None and fixed:
        out += [f"study timing error (rope force start − intended):          {col('timing_error_ms')} ms (positive = late)",
                f"→ recommended Fixed delay: {rec:.0f} ms (enter it next to Start on BumpemActivation; the Vicon latency "
                "and the ramp are added by the server, D66)"]
    elif rec is not None:
        out += [f"study timing error (rope force start − intended):          {col('timing_error_ms')} ms",
                f"→ recommended System delay: {rec:.0f} ms (recording from before D66)"]
    else:
        out.append("No study pulls with touch-down times: run a block on BumpemActivation to check the Fixed delay.")
    out += ["", "Times on the board clock (10 ms per sample) and the station-PC clock (pc_s). Bring this file to Claude."]
    return "\n".join(out) + "\n"
