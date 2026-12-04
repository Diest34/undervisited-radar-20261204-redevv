# Undervisited Radar: Rank the Next Roblox Breakout

[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Diest34/undervisited-radar-20261204-redevv/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Diest34/undervisited-radar-20261204-redevv/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

An offline program that reads one JSON snapshot of Roblox game records
and writes a ranked shortlist (at most 10 ids) of the games under 25,000
total visits most likely to pass 100,000 visits within 30 days, for the
[make.fun bounty of the same name](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4).

## How it works

`main.py` (Python 3.13, standard library only, no network, deterministic)
scores every eligible game (`visits < 25000`) and emits only the ones
whose projected 30-day visits cover the whole gap to 100,000:

- **Trend:** a log-linear fit over the active window — the last
  `min(days_since_release, len(daily_visits))` days, so leading zeros
  from before a game's release are ignored — estimates the daily
  growth rate (shrunk for short windows; young games with under 5 days
  of history get a small default growth). The recent level (mean of the
  last 3 days, blended with the fitted last value) is projected 30 days
  ahead at that rate, boosted by staying power: the favorites/visits
  ratio and the average session length.
- **Spike penalty:** a game whose biggest day is more than 10x its
  median day, or more than 35% of all its active visits, is dropped —
  one-day spikes fade within days.
- **Platform health:** the median last-7/first-7 daily ratio over the
  snapshot's games (all games, and established games with 25,000+
  visits) separates viral, normal and quiet weeks from weeks where
  nothing breaks out. Below 0.90 the answer is the empty list — the
  only passing answer on a no-breakout week. The same signal caps how
  many picks are emitted (viral 10, normal 5, quiet 2), because extra
  wrong picks dilute the score and quiet weeks only have 2–3 breakouts.

## Run it locally

```sh
python3 main.py <input.json> <output.json>   # argv paths
python3 test_entry.py                        # local checks (needs the kit)
```

Without arguments it reads the single `*.in` file from `/input` and
writes `/output/<stem>.out` (overridable with `MAKEFUN_INPUT_DIR` /
`MAKEFUN_OUTPUT_DIR`); with no input file it reads stdin and writes
stdout.

## Local results

`test_entry.py` runs `main.py` on all 13 kit examples in file mode and
scores each answer with the kit's own checker:

- **13/13 pass** — ex1 scores 1.0000; practice cases p01–p12 score
  0.6131, 0.6131, 0.7654, 0.6992, 0.5531, 0.6370, 0.6285, 0.8268,
  0.6294, 1.0000, 1.0000, 1.0000 (bar 0.4; total 9.966). The three
  no-breakout weeks (p10–p12) correctly yield empty lists.
- Determinism: two runs produce byte-identical output.
- Runtime: slowest kit case 0.08 s (cap 2 s).
- Synthetic tests 6/6: a sustained riser is picked while a one-day
  spike is not; flat and declining games are excluded; games with
  25,000+ visits are never emitted; an empty snapshot yields `[]`;
  missing fields are tolerated; stdin→stdout fallback works.

## Referral

Built with [make.fun](https://make.fun) — referral code `y12bs3e6`.

## License

MIT — see [LICENSE](LICENSE).
