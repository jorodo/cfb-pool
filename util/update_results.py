#!/usr/bin/env python3
"""Fill in game results (and CFP matchups) in bowlResults.csv from ESPN.

    uv run python util/update_results.py input/2026-2027            # live
    uv run python util/update_results.py input/2026-2027 --json f   # saved JSON
    uv run python util/update_results.py input/2026-2027 --dry-run

For each finished game, sets favWon (1 favorite won, 0 underdog won). As the
playoff advances, fills in each later CFP game's teams from the earlier
results, so bracket picks score against who actually played:
quarterfinal underdog = first-round winner; semifinal and championship
teams = the winners of their feeder games.

Spreads and point values are never changed (they are locked when the form
goes out). A result already entered by hand is kept; if ESPN disagrees,
that is reported instead. Bonus answers stay manual: edit bonusResults.csv.
"""

import argparse
import json
import sys
from pathlib import Path

from common import load_season, read_games, write_games
from fetch_espn import fetch, host_bowl


def winner(g):
    return {"1": g["fav"], "0": g["dog"]}.get(str(g["favWon"]))


def event_summary(e):
    c = e["competitions"][0]
    names = {t["team"].get("location") or t["team"].get("displayName") for t in c["competitors"]}
    win = [t["team"].get("location") or t["team"].get("displayName")
           for t in c["competitors"] if t.get("winner")]
    headline = (c.get("notes") or [{}])[0].get("headline") or e.get("name", "")
    done = e.get("status", {}).get("type", {}).get("completed", False)
    return {"id": e["id"], "teams": names, "winner": win[0] if (done and win) else None,
            "headline": headline}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("season_dir")
    ap.add_argument("--json", help="read a saved scoreboard JSON instead of fetching")
    ap.add_argument("--dry-run", action="store_true", help="report changes, write nothing")
    args = ap.parse_args()

    season_dir = Path(args.season_dir)
    path = season_dir / "bowlResults.csv"
    games = read_games(path)
    if args.json:
        data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    else:
        data = fetch(load_season(season_dir)["espn"]["year"])
    events = {e["id"]: event_summary(e) for e in data["events"]}
    by_id = {g["id"]: g for g in games}
    changes, problems = [], []

    def set_team(g, side, team):
        if g[side] != team:
            changes.append(f"game {g['id']}: {side} {g[side]!r} -> {team!r}")
            g[side] = team

    for g in games:  # kickoff order, so feeder games are settled first
        if g["round"] == "QF":
            w = winner(by_id[g["feeds"][0]])
            if w:
                set_team(g, "dog", w)
        elif g["round"] in ("SF", "NC"):
            a, b = (winner(by_id[f]) for f in g["feeds"])
            if a and b:
                set_team(g, "fav", a)
                set_team(g, "dog", b)
                if not g["espn_id"]:
                    match = [e for e in events.values() if e["teams"] == {a, b}]
                    if match:
                        g["espn_id"] = match[0]["id"]
                        host = host_bowl(match[0]["headline"])
                        if host:
                            g["bowl"] = f"CFP Semifinal ({host})"
                        changes.append(f"game {g['id']}: matched ESPN event {g['espn_id']} ({g['bowl']})")

        ev = events.get(g["espn_id"])
        if not ev or not ev["winner"]:
            continue
        if ev["winner"] not in (g["fav"], g["dog"]):
            problems.append(f"game {g['id']} {g['bowl']}: ESPN winner {ev['winner']!r} is "
                            f"neither {g['fav']!r} nor {g['dog']!r}; fix the team names")
            continue
        fav_won = "1" if ev["winner"] == g["fav"] else "0"
        if str(g["favWon"]) in ("-1", ""):
            g["favWon"] = fav_won
            changes.append(f"game {g['id']} {g['bowl']}: {ev['winner']} won")
        elif str(g["favWon"]) != fav_won:
            problems.append(f"game {g['id']} {g['bowl']}: file says favWon={g['favWon']}, "
                            f"ESPN says {ev['winner']} won; kept the file's value")

    for c in changes:
        print(c)
    for p in problems:
        print("warning:", p)
    bowls = [g for g in games if g["round"] == "BOWL" and str(g["favWon"]) in ("0", "1")]
    print(f"{sum(str(g['favWon']) in ('0', '1') for g in games)} of {len(games)} games final; "
          f"underdogs won {sum(str(g['favWon']) == '0' for g in bowls)} of {len(bowls)} bowls")
    if changes and not args.dry_run:
        write_games(path, games)
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
