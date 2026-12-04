#!/usr/bin/env python3
"""Test harness for main.py (Undervisited Radar).

Runs main.py on all 13 kit inputs in file mode (fake /input + /output
under a temp dir) and scores each answer with the kit's own checker.
Also checks determinism, runtime, and synthetic edge cases.

Usage: python3 test_entry.py [--kit <kit dir>]
Exit 0 only if every kit case passes and every synthetic test passes.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "main.py")
KIT = os.environ.get(
    "KIT_DIR",
    "/home/hatch/workspace/makefun/undervisited-radar-20261204-kit",
)
CHECKER = os.path.join(KIT, "examples/reference/checker/pack/main.ts")
CASES = ["ex1"] + ["p%02d" % i for i in range(1, 13)]


def run_main_file_mode(case_in, tmp):
    """Run main.py with argv input/output paths; return (answer, seconds)."""
    out = os.path.join(tmp, case_in.replace(".in", ".out"))
    t0 = time.time()
    r = subprocess.run(
        [sys.executable, MAIN, os.path.join(tmp, "in.json"), out],
        capture_output=True, text=True, timeout=30,
    )
    dt = time.time() - t0
    if r.returncode != 0:
        raise RuntimeError(f"main.py failed: {r.stderr}")
    with open(out, encoding="utf-8") as fh:
        return json.load(fh), dt


def run_checker(inp, ref, ans):
    r = subprocess.run(
        ["node", CHECKER, inp, ref, ans],
        capture_output=True, text=True, timeout=30,
    )
    text = (r.stdout + r.stderr).strip()
    score = None
    for tok in text.replace(",", " ").split():
        try:
            score = float(tok)
            break
        except ValueError:
            pass
    return r.returncode == 0, score, text


def kit_cases():
    passes = 0
    total = 0.0
    slowest = 0.0
    print("== kit cases (file mode + official checker) ==")
    with tempfile.TemporaryDirectory() as tmp:
        for case in CASES:
            src = os.path.join(KIT, "examples/input", case + ".in")
            ref = os.path.join(KIT, "examples/reference", case + ".out")
            with open(src, encoding="utf-8") as fh:
                snap = json.load(fh)
            with open(os.path.join(tmp, "in.json"), "w", encoding="utf-8") as fh:
                json.dump(snap, fh)
            ans, dt = run_main_file_mode(case + ".in", tmp)
            slowest = max(slowest, dt)
            ans_path = os.path.join(tmp, case + ".out")
            ok, score, text = run_checker(src, ref, ans_path)
            total += score if score is not None else 0.0
            passes += ok
            picks = ans.get("ranked", ans) if isinstance(ans, dict) else ans
            print(f"  {case}: score={score:.4f} {'PASS' if ok else 'FAIL'} "
                  f"({dt:.2f}s, {len(picks)} picks) [{text}]")
    print(f"  kit: {passes}/{len(CASES)} pass, total score {total:.3f}, "
          f"slowest run {slowest:.2f}s")
    return passes == len(CASES)


def determinism():
    print("== determinism (two runs, byte-identical) ==")
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        for case in ["ex1", "p07"]:
            src = os.path.join(KIT, "examples/input", case + ".in")
            outs = []
            for k in range(2):
                out = os.path.join(tmp, f"{case}-{k}.out")
                r = subprocess.run(
                    [sys.executable, MAIN, src, out],
                    capture_output=True, text=True, timeout=30,
                )
                assert r.returncode == 0, r.stderr
                with open(out, "rb") as fh:
                    outs.append(fh.read())
            same = outs[0] == outs[1]
            ok &= same
            print(f"  {case}: {'identical' if same else 'DIFFER'} {outs[0]!r}")
    return ok


def _bg(n=40):
    """Flat established games to pin platform health near 1.0."""
    return [{
        "id": f"g9{i:05d}", "name": f"Background {i}", "creator": "bg",
        "visits": 50000 + i, "favorites": 2000, "avg_session_min": 12.0,
        "days_since_release": 300,
        "daily_visits": [100] * 14,
    } for i in range(n)]


def _snap(games):
    return {"snapshot_date": "2026-12-01", "games": _bg() + games}


def _run_snap(snap):
    with tempfile.TemporaryDirectory() as tmp:
        inp = os.path.join(tmp, "in.json")
        out = os.path.join(tmp, "out.json")
        with open(inp, "w", encoding="utf-8") as fh:
            json.dump(snap, fh)
        r = subprocess.run([sys.executable, MAIN, inp, out],
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        with open(out, encoding="utf-8") as fh:
            ans = json.load(fh)
    return ans.get("ranked", ans)


def synthetic():
    print("== synthetic tests ==")
    results = []

    # 1. Sustained riser must outrank / include; one-day spike must not.
    riser = {"id": "g10001", "name": "Riser", "creator": "c",
             "visits": 5000, "favorites": 400, "avg_session_min": 20.0,
             "days_since_release": 20,
             "daily_visits": [100, 120, 140, 160, 190, 220, 250, 290,
                              330, 380, 430, 480, 540, 600]}
    spike = {"id": "g10002", "name": "Spike", "creator": "c",
             "visits": 5000, "favorites": 250, "avg_session_min": 10.0,
             "days_since_release": 20,
             "daily_visits": [100] * 13 + [9000]}
    ranked = _run_snap(_snap([riser, spike]))
    ok = "g10001" in ranked and "g10002" not in ranked
    results.append(("riser in, spike out", ok, ranked))
    print(f"  riser in / spike out: {'PASS' if ok else 'FAIL'} {ranked}")

    # 2. Flat and declining games are excluded.
    flat = {"id": "g10003", "name": "Flat", "creator": "c",
            "visits": 10000, "favorites": 400, "avg_session_min": 12.0,
            "days_since_release": 40, "daily_visits": [300] * 14}
    declining = {"id": "g10004", "name": "Falling", "creator": "c",
                 "visits": 15000, "favorites": 500, "avg_session_min": 12.0,
                 "days_since_release": 40,
                 "daily_visits": [800, 750, 700, 650, 600, 550, 500, 450,
                                  400, 350, 300, 250, 220, 200]}
    ranked = _run_snap(_snap([flat, declining]))
    ok = "g10003" not in ranked and "g10004" not in ranked
    results.append(("flat + declining excluded", ok, ranked))
    print(f"  flat + declining excluded: {'PASS' if ok else 'FAIL'} {ranked}")

    # 3. Already-popular games (>= 25,000 visits) are never emitted.
    popular = dict(riser, id="g10005", visits=30000)
    ranked = _run_snap(_snap([popular]))
    ok = "g10005" not in ranked
    results.append(("popular never emitted", ok, ranked))
    print(f"  popular never emitted: {'PASS' if ok else 'FAIL'} {ranked}")

    # 4. Empty snapshot -> empty list.
    ranked = _run_snap({"snapshot_date": "2026-12-01", "games": []})
    ok = ranked == []
    results.append(("empty snapshot -> []", ok, ranked))
    print(f"  empty snapshot -> []: {'PASS' if ok else 'FAIL'} {ranked}")

    # 5. Missing fields are tolerated (no crash).
    sparse = {"id": "g10006", "visits": 9000}
    ranked = _run_snap(_snap([sparse]))
    ok = isinstance(ranked, list)
    results.append(("missing fields tolerated", ok, ranked))
    print(f"  missing fields tolerated: {'PASS' if ok else 'FAIL'} {ranked}")

    # 6. stdin -> stdout fallback works (ex1 must give exactly [g114]).
    with open(os.path.join(KIT, "examples/input/ex1.in"), encoding="utf-8") as fh:
        ex1 = fh.read()
    r = subprocess.run([sys.executable, MAIN], input=ex1,
                       capture_output=True, text=True, timeout=30)
    ok = r.returncode == 0 and json.loads(r.stdout) == {"ranked": ["g114"]}
    results.append(("stdin->stdout fallback", ok, r.stdout.strip()))
    print(f"  stdin->stdout fallback: {'PASS' if ok else 'FAIL'} {r.stdout.strip()}")

    n_ok = sum(1 for _, ok, _ in results if ok)
    print(f"  synthetic: {n_ok}/{len(results)} pass")
    return n_ok == len(results)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--kit":
        KIT = sys.argv[2]
        CHECKER = os.path.join(KIT, "examples/reference/checker/pack/main.ts")
    ok_kit = kit_cases()
    ok_det = determinism()
    ok_syn = synthetic()
    print(f"\nOVERALL: kit={'PASS' if ok_kit else 'FAIL'} "
          f"determinism={'PASS' if ok_det else 'FAIL'} "
          f"synthetic={'PASS' if ok_syn else 'FAIL'}")
    raise SystemExit(0 if (ok_kit and ok_det and ok_syn) else 1)
