#!/usr/bin/env python3
"""Build a season's bowlResults.csv from ESPN's public postseason scoreboard.

    uv run python util/fetch_espn.py input/2026-2027            # live fetch
    uv run python util/fetch_espn.py input/2026-2027 --json f   # saved JSON

Writes <season>/bowlResults.csv (all favWon = -1) and saves the raw feed to
<season>/espn/scoreboard.json. Refuses to overwrite a file that already holds
results unless --force is given. Prints the inferred CFP bracket: check it
against the official bracket before sending the form out.
"""

import argparse
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from common import load_season, read_games, season_pools, write_games

URL = ("https://site.api.espn.com/apis/site/v2/sports/football/college-football/"
       "scoreboard?seasontype=3&year={year}&week=1&limit=300&groups=80")
ET = ZoneInfo("America/New_York")
CFP_BOWLS = ["Fiesta", "Cotton", "Peach", "Rose", "Orange", "Sugar"]


def fetch(year):
    req = urllib.request.Request(URL.format(year=year),
                                 headers={"User-Agent": "bowl-pool"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def classify(headline):
    h = headline.lower()
    if "college football playoff" not in h:
        return "BOWL"
    if "first round" in h:
        return "R1"
    if "quarterfinal" in h:
        return "QF"
    if "semifinal" in h:
        return "SF"
    if "championship" in h:
        return "NC"
    sys.exit(f"error: unrecognized CFP game: {headline}")


def host_bowl(headline):
    for b in CFP_BOWLS:
        if b.lower() in headline.lower():
            return b
    return ""


def parse_event(e):
    c = e["competitions"][0]
    headline = (c.get("notes") or [{}])[0].get("headline") or e["name"]
    teams = {}
    for t in c["competitors"]:
        tm = t["team"]
        teams[t["homeAway"]] = {
            "name": tm.get("location") or tm.get("displayName"),
            "abbr": tm.get("abbreviation", ""),
            "rank": t.get("curatedRank", {}).get("current", 99),
        }
    kickoff = datetime.strptime(e["date"], "%Y-%m-%dT%H:%MZ").replace(
        tzinfo=ZoneInfo("UTC")).astimezone(ET)
    odds = (c.get("odds") or [{}])[0]
    return {"espn_id": e["id"], "headline": headline, "round": classify(headline),
            "home": teams["home"], "away": teams["away"], "kickoff": kickoff,
            "odds": odds}


def favorite_and_spread(ev):
    """Return (fav, dog, spread) using ESPN's per-team favorite flags."""
    home, away, o = ev["home"], ev["away"], ev["odds"]
    spread = abs(float(o.get("spread") or 0))
    if o.get("awayTeamOdds", {}).get("favorite"):
        return away["name"], home["name"], spread
    if o.get("homeTeamOdds", {}).get("favorite") or spread == 0:
        return home["name"], away["name"], spread  # pick'em lists home first
    sys.exit(f"error: no favorite flagged for {ev['headline']} ({o.get('details')})")


def bowl_points(ev, pts):
    day = ev["kickoff"].strftime("%Y-%m-%d")
    lo, hi = pts["new_years_window"]
    return pts["new_years"] if lo <= day <= hi else pts["default"]


def build_games(events, season):
    pts = season["points"]
    evs = sorted((parse_event(e) for e in events), key=lambda v: v["kickoff"])
    r1 = [v for v in evs if v["round"] == "R1"]
    qf = [v for v in evs if v["round"] == "QF"]
    if len(r1) != 4 or len(qf) != 4:
        sys.exit(f"error: expected 4 first-round and 4 QF games, got {len(r1)} and {len(qf)}")

    # Seeds: QF hosts (bye teams) are 1-4 and R1 hosts are 5-8, each ordered by
    # ESPN's ranking. Standard bracket: seed s (1-4) meets the winner of the
    # R1 game hosted by seed 9-s; semis pair seeds {1,4} and {2,3}.
    qf.sort(key=lambda v: v["home"]["rank"])
    r1_by_seed = sorted(r1, key=lambda v: v["home"]["rank"])
    feeder = {id(q): r1_by_seed[3 - s] for s, q in enumerate(qf)}  # seed s+1 vs host 8-s

    games = []
    for ev in evs:
        if ev["round"] in ("SF", "NC"):
            continue  # added after the bracket below
        g = {"id": 0, "spread": 0, "favWon": -1, "espn_id": ev["espn_id"],
             "round": ev["round"], "feeds": [],
             "kickoff": ev["kickoff"].strftime("%Y-%m-%d %H:%M")}
        if ev["round"] == "BOWL":
            fav, dog, spread = favorite_and_spread(ev)
            g.update(bowl=ev["headline"], fav=fav, dog=dog, spread=spread,
                     points=bowl_points(ev, pts))
        elif ev["round"] == "R1":
            fav, dog, spread = favorite_and_spread(ev)
            g.update(bowl=f"CFP First Round (at {ev['home']['name']})", fav=fav,
                     dog=dog, spread=spread, points=pts["cfp_first_round"])
        else:  # QF: the bye team is the listed favorite; spread 0 (bracket pick)
            f = feeder[id(ev)]
            g.update(bowl=f"CFP Quarterfinal ({host_bowl(ev['headline'])})",
                     fav=ev["home"]["name"],
                     dog=f"{f['home']['name']}/{f['away']['name']}",
                     points=pts["cfp_quarterfinal"], _feeder=f["espn_id"],
                     _qf_seed=qf.index(ev) + 1)
        g["_ev"] = ev
        games.append(g)

    for i, g in enumerate(games, 1):
        g["id"] = i
    by_espn = {g["espn_id"]: g for g in games}
    qf_by_seed = {}
    for g in games:
        if g["round"] == "QF":
            g["feeds"] = [by_espn[g.pop("_feeder")]["id"]]
            qf_by_seed[g.pop("_qf_seed")] = g

    # Semis: ESPN lists Orange/Sugar with TBD teams, and which half each hosts
    # is unknown until the QFs finish, so name the rows by their feeder bowls
    # and leave espn_id blank; util/update_results.py fills it in.
    sf_evs = sorted((v for v in evs if v["round"] == "SF"), key=lambda v: v["kickoff"])
    nc_ev = next(v for v in evs if v["round"] == "NC")
    halves = [(qf_by_seed[1], qf_by_seed[4]), (qf_by_seed[2], qf_by_seed[3])]
    semis = []
    for (a, b), ev in zip(halves, sf_evs):
        name = lambda q: q["bowl"].split("(")[1].rstrip(")")
        semis.append({"id": len(games) + 1, "round": "SF", "spread": 0,
                      "bowl": f"CFP Semifinal ({name(a)}/{name(b)} winners)",
                      "fav": f"{name(a)} winner", "dog": f"{name(b)} winner",
                      "points": pts["cfp_semifinal"], "favWon": -1,
                      "kickoff": ev["kickoff"].strftime("%Y-%m-%d %H:%M"),
                      "espn_id": "", "feeds": [a["id"], b["id"]]})
        games.append(semis[-1])
    games.append({"id": len(games) + 1, "round": "NC", "spread": 0,
                  "bowl": "CFP National Championship",
                  "fav": f"{semis[0]['fav'].split()[0]}/{semis[0]['dog'].split()[0]} winner",
                  "dog": f"{semis[1]['fav'].split()[0]}/{semis[1]['dog'].split()[0]} winner",
                  "points": pts["cfp_championship"], "favWon": -1,
                  "kickoff": nc_ev["kickoff"].strftime("%Y-%m-%d %H:%M"),
                  "espn_id": nc_ev["espn_id"], "feeds": [s["id"] for s in semis]})
    for g in games:
        g.pop("_ev", None)
    return games


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("season_dir")
    ap.add_argument("--json", help="read a saved scoreboard JSON instead of fetching")
    ap.add_argument("--force", action="store_true",
                    help="overwrite bowlResults.csv even if it holds results")
    args = ap.parse_args()

    season_dir = Path(args.season_dir)
    season = load_season(season_dir)
    out = season_dir / "bowlResults.csv"
    picked = [d for d in [season_dir, *season_pools(season_dir)] if (d / "bowlPickStrings.csv").exists()]
    if picked and not args.force:
        sys.exit("error: picks are in, so spreads are locked; edit bowlResults.csv by hand "
                 "(or use --force if you really mean to rebuild it)")
    if out.exists() and not args.force:
        if any(g["favWon"] not in ("-1", "") for g in read_games(out)):
            sys.exit(f"error: {out} already has results; use --force to overwrite")

    if args.json:
        data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    else:
        data = fetch(season["espn"]["year"])
        (season_dir / "espn").mkdir(exist_ok=True)
        (season_dir / "espn" / "scoreboard.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8")

    games = build_games(data["events"], season)
    write_games(out, games)

    n = {r: sum(g["round"] == r for g in games) for r in ("BOWL", "R1", "QF", "SF", "NC")}
    print(f"wrote {out}: {len(games)} games {n}")
    print("\nCFP bracket (verify against the official bracket):")
    for g in games:
        if g["round"] != "BOWL":
            feeds = f"  <- games {g['feeds']}" if g["feeds"] else ""
            print(f"  {g['id']:>2} {g['bowl']:<40} {g['fav']} vs {g['dog']}{feeds}")
    print("\n2-point bowls:", ", ".join(g["bowl"] for g in games
                                         if g["round"] == "BOWL" and int(g["points"]) > 1))


if __name__ == "__main__":
    main()
