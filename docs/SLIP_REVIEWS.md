# Slip postmortems (Slips tab)

Nick's ask (12/16): "in slips we need to install something, so each real bet I send you, we analyze the bet, what went wrong what went right, and learn from it."

Analysis only. Nothing here changes picks, BOTN, Nick's Notes, stakes or War Room picks.

## How Kong adds a new slip Nick sends

1. Add one object to **`data/nick_slips.json`** under `"slips"` (keep the existing ones). Fields:

| field | meaning |
|---|---|
| `id` | unique, e.g. `"fd-2026-12-20-A"` |
| `label` | short title shown on the card |
| `date` | game date, `YYYY-MM-DD` (used to find the ESPN scoreboard) |
| `season`, `week` | NFL season and week (snaps, usage baseline, pick archive for closing lines) |
| `book` | `"FanDuel"` or `"DraftKings"` |
| `type` | `single`, `parlay`, `sgp`, `sgp+` |
| `stake`, `fee`, `charged` | stake, Bet Protect fee, total cash charged |
| `to_pay` | total payout if it wins (stake included) |
| `bonus` | `true` for a bonus/free bet |
| `legs_complete` | `false` if the screenshot cut legs off |
| `logged_from`, `note` | where it came from, anything odd |
| `legs` | list of legs (below) |

Leg fields:
- `player`: full name as ESPN lists it (e.g. `"Kenneth Walker III"`). `logged_as` is optional.
- `game`: `"AWAY@HOME"`, e.g. `"KC@CIN"`.
- `market`: `rec_yds`, `receptions`, `rush_yds`, `rush_att`, `pass_yds`, `pass_td`, `completions`, `anytime_td`, `rush_rec_yds`, `interceptions`.
- `side`: `over` / `under` (`yes` for anytime TD).
- Alt legs (`10+`): `"threshold": 10`. Standard lines: `"line": 1.5`.
- `price`: American odds of the leg **if the slip shows it**. Log it whenever visible, otherwise CLV stays n/a.
- Same-game combo inside a ticket: `{"group": "sgp", "label": "SGP IND @ PHI +272", "game": "IND@PHI", "price": 272, "parts": [leg, leg]}`. The group counts as one leg, like the sportsbook.

2. After the games are final, run:

```bash
# pick archives (closing lines + sim projections) live on gh-pages
git fetch origin gh-pages && mkdir -p /tmp/hubdata && git archive FETCH_HEAD data | tar -x -C /tmp/hubdata --strip-components=1
python3 scripts/slip_review.py --hub-data /tmp/hubdata
```

It writes `data/slip_reviews.json`, `pwa/data/slip_reviews.json` and `data/slip_lessons.json`. Commit `data/nick_slips.json`, `data/slip_reviews.json` and `data/slip_lessons.json` to the branch (through the GitHub connector), merge, then publish. The publish workflows copy `data/slip_reviews.json` into `pwa/data/`.

3. Also keep `/workspace/kong-bets/nick_bets_log.md` updated as before.

## What the postmortem contains

- Each leg: result vs the line, hit/miss margin, targets or carries vs the player's season average (and projected carries for RBs), snap share vs his recent games, game script (score, team plays), weather and roof for outdoor games, in-game injury notes, hub sim projection, closing main line from the last pre-kick capture, CLV when the leg price is known.
- Lesson tags: volume miss, role cut, script flip, targets no catches, efficiency miss, short of the number, near miss, barely cashed, beat the close but lost, bad price, weather hit, injury exit, alt above the closing line, variance.
- Slip summary: verdict, right/wrong legs, process grade (e.g. "bad bet: long ladder"), lessons.
- Aggregate "What we're learning": record, net $ and units ($5 = 1u), leg hit rate, CLV, recurring lessons.

## Sources (never invented)

ESPN final box scores and scores; nflverse snap counts, weekly player stats, play-by-play (weather, roof, injury notes); hub `pick-archive-2026-wNN.json` (last capture before kickoff). A leg whose game is not final stays `pending`.

## Feed for the War Room learning loop

`data/slip_lessons.json` is a compact per-selection list (slip, week, player, market, result, margin, tags, clv_pts) plus tag counts and each slip's process grade, for `hub/war_learning.py` on the `learn-upgrade` branch to read. It is read-only input; nothing consumes it yet.
