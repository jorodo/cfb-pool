#!/usr/bin/env python3
"""Checks for the bowl pool code. Run from the repo root: `make check`.

1. Regression: rescoring every past pool reproduces the rankings and
   results in tests/expected/. For 2025-26 those are the original Python 2
   output; for earlier seasons they match the published pages (same scores
   and ranks; only spacing, quoting and the order of tied entries differ).
2. Season round trip, in a scratch copy of input/2026-2027 with one unlisted
   pool: build the form payload, fill it with random responses that follow
   the branching bracket, parse them, check that bad responses (including an
   impossible bracket) are rejected and nothing is written, score some games,
   and render the site.
"""

import csv
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "util"))
from common import bracket_errors, load_season, read_games  # noqa: E402
from make_form import build_payload  # noqa: E402

SEASON = "2026-2027"
POOL = SEASON + "_Test"
FAILS = []


def check(ok, what):
    print(("  ok    " if ok else "  FAIL  ") + what)
    if not ok:
        FAILS.append(what)


def run(*cmd):
    return subprocess.run([sys.executable, *map(str, cmd)], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")


def strip_stamp(path):
    return [l for l in Path(path).read_text(encoding="utf-8").splitlines()
            if not l.startswith("Last updated")]


def regression(tmp):
    print("regression vs. Python 2 output")
    pools = [p.name for p in sorted((ROOT / "tests" / "expected").iterdir())]
    r = run("main.py", "-d", tmp / "srv", *[a for p in pools for a in ("-p", p)])
    check(r.returncode == 0, "main.py runs on " + ", ".join(pools) + r.stderr[-500:])
    for p in pools:
        for f in ("rankings.csv", "results.csv"):
            check(strip_stamp(tmp / "srv" / p / f) == strip_stamp(ROOT / "tests" / "expected" / p / f),
                  f"{p}/{f} matches")


def fake_responses(payload, n, rng):
    """Responses as Google exports them: one column per form question, so the
    bracket question of every branching section gets its own column (same
    title), filled only for the sections on the entrant's path."""
    st_title = payload["sureThings"]["title"]
    qs = [q for s in payload["sections"] for q in s["questions"]]
    bracket = payload["bracket"]
    header = ["Timestamp", "Email Address", "Entry name", "Your name"] + \
        [q["title"] for q in qs] + [st_title] + [b["title"] for b in payload["bonus"]] + \
        [s["question"] for s in bracket]
    first = len(header) - len(bracket)
    where = {s["key"]: first + k for k, s in enumerate(bracket)}
    by_key = {s["key"]: s for s in bracket}
    rows = [header]
    for k in range(n):
        sts = sorted(rng.sample(payload["sureThings"]["choices"], payload["sureThings"]["count"]),
                     key=lambda t: int(t.split(".")[0]))
        path = [""] * len(bracket)
        key = bracket[0]["key"] if bracket else None
        while key:
            c = rng.choice(by_key[key]["choices"])
            path[where[key] - first] = c["label"]
            key = c["next"]
        rows.append([f"2026/12/1{k % 5} 3:13:06 PM EST", f"p{k}@example.com",
                     f"Entry, \"{k}\"" if k == 0 else f"Entry {k:02d}", f"Person {k}"]
                    + [rng.choice(q["choices"]) for q in qs] + [", ".join(sts)]
                    + [rng.choice(b["choices"]) for b in payload["bonus"]] + path)
    return rows


def write_rows(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def season_round_trip(tmp):
    print("season round trip (scratch copy of input/%s, pool %s)" % (SEASON, POOL))
    inp = tmp / "input" / SEASON
    inp.mkdir(parents=True)
    for f in ("bowlResults.csv", "season.toml", "dogScoreBonus.csv"):
        shutil.copy(ROOT / "input" / SEASON / f, inp / f)
    pool = tmp / "input" / POOL
    pool.mkdir()
    (pool / "season.toml").write_text(
        f'season = "{SEASON}"\ntitle = "Test pool"\nentry_fee = 5\nunlisted = true\n',
        encoding="utf-8")
    rng = random.Random(2026)
    payload = build_payload(pool)
    check(payload["title"] == "Test pool Picks" and len(payload["bracket"]) == 91,
          "pool form: own title, season's games, 91 bracket sections")
    games = read_games(inp / "bowlResults.csv")
    choices_ok = True
    for sec in payload["bracket"]:
        for c in sec["choices"]:
            nxt = [x for x in payload["bracket"] if x["key"] == c["next"]]
            choices_ok &= c["next"] is None or len(nxt) == 1
    check(choices_ok, "every bracket choice leads to one section or to the end")
    rows = fake_responses(payload, 12, rng)

    header = rows[0]
    st_col = header.index(payload["sureThings"]["title"])
    bad = [list(r) for r in rows]
    bad[3][4] = "Not A Team"                       # invalid pick
    bad[4][st_col] = bad[4][st_col].split(", ")[0]  # 1 sure thing
    # Row 5: swap in a semifinal answer from a section for other quarterfinal
    # winners, as if the form had let them pick a team they knocked out.
    first = len(header) - len(payload["bracket"])
    sf = [k for k, sec in enumerate(payload["bracket"]) if sec["step"] == 2]
    mine = next(k for k in sf if bad[5][first + k])
    def winner(label):
        return label.split(" over ")[0]
    alive = {winner(c["label"]) for c in payload["bracket"][mine]["choices"]}
    bad[5][first + mine] = next(c["label"] for k in sf for c in payload["bracket"][k]["choices"]
                                if winner(c["label"]) not in alive)
    write_rows(pool / "bad.csv", bad)
    r = run("util/parse_form.py", pool, pool / "bad.csv")
    check(r.returncode != 0 and "Not A Team" in r.stderr and "exactly 3" in r.stderr,
          "bad responses are rejected with clear errors")
    check("row 6" in r.stderr and "bracket" in r.stderr, "an impossible bracket is rejected")
    check(not (pool / "bowlPickStrings.csv").exists(), "nothing written on error")

    write_rows(pool / "responses.csv", rows)
    r = run("util/parse_form.py", pool, pool / "responses.csv")
    check(r.returncode == 0, "good responses parse " + r.stderr[-300:])
    with open(pool / "bowlPickStrings.csv", encoding="utf-8") as f:
        picks = list(csv.reader(f))
    check(len(picks[0]) == 12 and 'Entry, "0"' in picks[0], "12 entries, odd names survive")
    check(len(picks) == len(games) + 1, "one pick row per game")
    ok = True
    for j in range(len(picks[0])):
        mine = {g["id"]: picks[1 + i][j] for i, g in enumerate(games)}
        ok &= not bracket_errors(games, mine)
    check(ok, "every parsed entry is a consistent bracket")

    r = run("util/fetch_espn.py", inp, "--json", pool / "bad.csv")
    check(r.returncode != 0 and "locked" in r.stderr, "fetch_espn refuses once picks are in")

    # A fake ESPN feed: the first 12 games final, then the Fiesta QF (fed by
    # the Miami/Texas Tech first-round game) final too.
    def event(g, home, away, win):
        return {"id": g["espn_id"], "name": g["bowl"],
                "status": {"type": {"completed": win is not None}},
                "competitions": [{"notes": [{"headline": g["bowl"]}], "competitors": [
                    {"homeAway": "home", "team": {"location": home}, "winner": win == home},
                    {"homeAway": "away", "team": {"location": away}, "winner": win == away}]}]}
    feed = [event(g, g["fav"], g["dog"], rng.choice([g["fav"], g["dog"]])) for g in games[:12]]
    winners = {g["id"]: e["competitions"][0]["competitors"][0 if e["competitions"][0]
               ["competitors"][0]["winner"] else 1]["team"]["location"] for g, e in zip(games, feed)}
    qf = next(g for g in games if g["round"] == "QF" and g["feeds"][0] <= 12)
    feed.append(event(qf, qf["fav"], winners[qf["feeds"][0]], qf["fav"]))
    (inp / "espn.json").write_text(json.dumps({"events": feed}), encoding="utf-8")
    r = run("util/update_results.py", inp, "--json", inp / "espn.json")
    check(r.returncode == 0 and "13 of 47 games final" in r.stdout,
          "update_results scores 13 games " + r.stdout[-300:] + r.stderr[-300:])
    after = {g["id"]: g for g in read_games(inp / "bowlResults.csv")}
    check(after[qf["id"]]["dog"] == winners[qf["feeds"][0]] and after[qf["id"]]["favWon"] == "1",
          "quarterfinal filled in from its first-round winner")
    check(all(after[g["id"]]["spread"] == str(g["spread"]) for g in games), "spreads untouched")
    with open(inp / "bonusResults.csv", encoding="utf-8") as f:
        check(len(list(csv.reader(f))) == len(load_season(inp)["bonus"]), "bonusResults.csv created")

    r = run("main.py", "-i", tmp / "input", "-d", tmp / "srv", "-p", POOL)
    check(r.returncode == 0, "main.py scores the pool " + r.stderr[-800:])
    out = tmp / "srv" / POOL
    for f in ("index.html", "rankings.html", "results.html", "picks.html"):
        check((out / f).exists(), f + " written")
    check(len(list((out / "entrants").glob("*.html"))) == 12, "12 entrant pages")
    html = (out / "rankings.html").read_text(encoding="utf-8")
    check('name="viewport"' in html and "table.wide" in html, "viewport tag and stylesheet embedded")
    check("Prize" in html and "$" in html, "prize column shown")
    check('name="robots" content="noindex' in html, "unlisted pool pages are noindex")
    front = (tmp / "srv" / "index.txt").read_text(encoding="utf-8")
    check("2025-2026" in front and POOL not in front, "unlisted pool left off the front page")


def main():
    keep = os.environ.get("BOWLPOOL_KEEP")  # set to a folder to keep the demo site
    if keep:
        shutil.rmtree(keep, ignore_errors=True)
        Path(keep).mkdir(parents=True)
        regression(Path(keep))
        season_round_trip(Path(keep))
    else:
        with tempfile.TemporaryDirectory() as t:
            regression(Path(t))
            season_round_trip(Path(t))
    print("\n%s" % ("all checks passed" if not FAILS else "%d check(s) FAILED" % len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
