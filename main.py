#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one JSON snapshot of Roblox game records and writes a ranked
shortlist (at most 10 ids) of games with total visits < 25,000 that are
most likely to pass 100,000 visits within 30 days.

Method (offline, deterministic, stdlib only):
  * Eligibility: visits < 25,000, strictly.
  * Per game, the active window is the last min(days_since_release,
    len(daily_visits)) daily counts (leading zeros are pre-release days).
  * A log-linear fit on the winsorised active window estimates the daily
    growth rate (shrunk for short windows; young games with < 5 days of
    history get a small default growth). The recent level (mean of the
    last 3 winsorised days, blended with the fitted last value) is
    projected 30 days ahead at that growth rate; the projection is
    boosted by staying power (favorites/visits and avg session length)
    and compared with the gap to 100,000 visits.
  * One-day spikes are filtered out: a game whose biggest day is more
    than 10x the median day, or more than 35% of all its active visits,
    is dropped -- spikes fade within days.
  * Only games whose projected 30-day visits cover the whole gap
    (log coverage >= 0) are emitted.
  * Platform health gates everything: the median last-7/first-7 daily
    ratio over the snapshot's games (all games, and established games
    with >= 25,000 visits) separates viral / normal / quiet weeks from
    weeks where nothing breaks out. Below 0.90 the answer is the empty
    list, which is the only passing answer on a no-breakout week.
    The same health signal caps how many picks are emitted (viral 10,
    normal 5, quiet 2): extra wrong picks dilute the score, and quiet
    weeks only have 2-3 breakouts.

IO (competition.yaml overrides the brief):
  * File mode: scan /input for the single *.in file, write
    /output/<stem>.out. MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR override
    the directories. argv[1] = input path, argv[2] = output path.
  * Fallback: stdin -> stdout when /input has no .in file.
"""

import json
import math
import os
import sys

ELIGIBLE_VISITS = 25000
TARGET_VISITS = 100000
MAX_PICKS = 10
DAYS_AHEAD = 30

# Tuned on the 12 public practice snapshots (+ the brief example):
# 13/13 pass at their bars (ex1 score 1.0; practice total 9.97/13).
GATE_LOG_COVER = 0.0        # emit only if projected visits cover the gap
HEALTH_EMPTY_BELOW = 0.90   # below this, the week breaks out nothing
HEALTH_VIRAL_AT = 1.15      # at/above: up to 10 picks
HEALTH_NORMAL_AT = 1.00     # at/above: up to 5 picks; below: up to 2
CAP_VIRAL = 10
CAP_NORMAL = 5
CAP_QUIET = 2
GROWTH_CAP = 0.20           # max fitted daily log-growth
GROWTH_FLOOR = -0.05         # max fitted daily log-decline
GROWTH_CAP_FACTOR = 20.0    # cap on the 30-day growth multiplier
SHRINK = 6.0                # slope shrinkage: b *= n / (n + SHRINK)
WINSORIZE = 3.0             # cap daily values at 3x the window median
YOUNG_GROWTH = 0.03         # assumed daily growth for < 5 days of history
YOUNG_MIN_DAYS = 5
FAV_WEIGHT = 2.0            # quality boost from favorites/visits (capped)
SESS_WEIGHT = 0.15          # quality boost from avg session minutes (capped)
SPIKE_MED_MAX = 10.0        # drop if max day > 10x the median day
SPIKE_SHARE_MAX = 0.35      # drop if max day > 35% of active visits


def _median(xs):
    s = sorted(xs)
    m = len(s)
    if m == 0:
        return 0.0
    return s[m // 2] if m % 2 else (s[m // 2 - 1] + s[m // 2]) / 2


def _active_window(game):
    """Daily visits since release (leading pre-release zeros removed)."""
    daily = game.get("daily_visits") or []
    days = game.get("days_since_release") or len(daily) or 1
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = len(daily)
    n = min(max(days, 0), len(daily))
    return [float(x) for x in daily[-n:]] if n > 0 else []


def _log_fit(window):
    """Log-linear fit of daily visits vs day; returns (slope, fitted last)."""
    pts = [(i, math.log(max(v, 0.5))) for i, v in enumerate(window) if v > 0]
    if len(pts) < 3:
        return 0.0, (sum(window) / len(window) if window else 0.0)
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    den = sum((p[0] - mx) ** 2 for p in pts)
    b = sum((p[0] - mx) * (p[1] - my) for p in pts) / den if den else 0.0
    inter = my - b * mx
    return b, math.exp(inter + b * (len(window) - 1))


def _score_game(game):
    """Log coverage of the gap to 100k visits, or None if not a candidate."""
    try:
        visits = float(game.get("visits", 0))
    except (TypeError, ValueError):
        return None
    if visits >= ELIGIBLE_VISITS:
        return None
    window = _active_window(game)
    if not window:
        return None
    gap = TARGET_VISITS - visits
    if gap <= 0:
        return None
    med = _median(window)
    top = max(window)
    total = sum(window)
    # One-day spike: fades within days, must not rank.
    if med > 0 and top / med > SPIKE_MED_MAX:
        return None
    if total > 0 and top / total > SPIKE_SHARE_MAX:
        return None
    # Winsorise so a spike day cannot inflate the fit or the level.
    w = [min(x, WINSORIZE * med) if med > 0 else x for x in window]
    n = len(w)
    level = sum(w[-3:]) / min(3, n)
    if n >= YOUNG_MIN_DAYS:
        b, fitted_last = _log_fit(w)
        b = max(GROWTH_FLOOR, min(GROWTH_CAP, b))
        b *= n / (n + SHRINK)
        level = 0.5 * level + 0.5 * fitted_last
    else:
        b = YOUNG_GROWTH
    if level <= 0:
        return None
    projected = 0.0
    for t in range(1, DAYS_AHEAD + 1):
        if b > 0:
            factor = math.exp(b * t)
        else:
            factor = 1.0 + b * t
            if factor < 0:
                factor = 0.0
        projected += level * min(factor, GROWTH_CAP_FACTOR)
    try:
        fav = float(game.get("favorites", 0) or 0) / visits if visits else 0.0
    except (TypeError, ValueError):
        fav = 0.0
    try:
        sess = float(game.get("avg_session_min", 0) or 0)
    except (TypeError, ValueError):
        sess = 0.0
    quality = 1.0 + FAV_WEIGHT * min(fav, 0.15) + SESS_WEIGHT * min(sess, 40.0) / 40.0
    cover = projected * quality / gap
    if cover <= 0:
        return None
    return math.log(cover)


def _platform_health(games):
    """Median last-7/first-7 daily ratio (all games, and established ones).

    Viral weeks drift up platform-wide, normal weeks are flat, quiet
    weeks drift down, and no-breakout weeks are weaker still. Returns
    1.0 when the snapshot carries no 14-day histories (e.g. ex1).
    """
    ratios_all = []
    ratios_big = []
    for game in games:
        daily = game.get("daily_visits") or []
        if len(daily) < 14:
            continue
        early = sum(daily[:7]) / 7.0
        late = sum(daily[7:]) / 7.0
        if early > 0:
            ratios_all.append(late / early)
            try:
                if float(game.get("visits", 0)) >= ELIGIBLE_VISITS:
                    ratios_big.append(late / early)
            except (TypeError, ValueError):
                pass
    if not ratios_all:
        return 1.0
    med_all = _median(ratios_all)
    med_big = _median(ratios_big) if ratios_big else med_all
    return (med_all + med_big) / 2.0


def rank(snapshot):
    games = snapshot.get("games") or []
    health = _platform_health(games)
    if health < HEALTH_EMPTY_BELOW:
        return []
    if health >= HEALTH_VIRAL_AT:
        cap = CAP_VIRAL
    elif health >= HEALTH_NORMAL_AT:
        cap = CAP_NORMAL
    else:
        cap = CAP_QUIET
    scored = []
    for game in games:
        gid = game.get("id")
        if not isinstance(gid, str):
            continue
        s = _score_game(game)
        if s is not None and s >= GATE_LOG_COVER:
            scored.append((s, gid))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for _, gid in scored[: min(cap, MAX_PICKS)]]


def _read_input(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _find_file_input():
    """Return (input_path, output_path) for file mode, or None."""
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        names = sorted(os.listdir(in_dir))
    except OSError:
        return None
    ins = [n for n in names if n.endswith(".in")]
    if not ins:
        return None
    stem = ins[0][:-3]
    return (os.path.join(in_dir, ins[0]),
            os.path.join(out_dir, stem + ".out"))


def main(argv):
    if len(argv) >= 3:
        in_path, out_path = argv[1], argv[2]
        snapshot = _read_input(in_path)
        answer = {"ranked": rank(snapshot)}
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(answer) + "\n")
        return 0
    found = _find_file_input()
    if found is not None:
        in_path, out_path = found
        snapshot = _read_input(in_path)
        answer = {"ranked": rank(snapshot)}
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(answer) + "\n")
        return 0
    # Fallback: stdin -> stdout.
    snapshot = json.load(sys.stdin)
    sys.stdout.write(json.dumps({"ranked": rank(snapshot)}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
