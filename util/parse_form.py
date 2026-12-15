#!/usr/bin/env python3
"""Turn the Google Form responses CSV into the pool's input files.

    uv run python util/parse_form.py input/2026-2027_Family input/2026-2027_Family/private/responses.csv

Get the CSV from the form's Responses tab > ⋮ > Download responses (.csv).
Keep it in <season>/private/, which is git-ignored because it holds names
and emails.

Every answer is checked against bowlResults.csv and season.toml, and the
playoff picks are checked as a bracket (a team can only win a game you sent
it to). If any check fails, the errors are listed and no file is written.
Otherwise this writes, in the pool folder:

    bowlPickStrings.csv   picks by team name (what bowl_pool.py scores)
    bowlPicks.csv         the same picks as 1 = favorite, 0 = underdog
    bowlPicksSureThing.csv
    bonusPicks.csv
    tiebreakPicks.csv     each entry's tiebreaker guesses (if the season has tiebreakers)
    bonusResults.csv      only if missing, in the season folder (bonus answers go there later)
    tiebreakResults.csv   only if missing, in the season folder (tiebreaker answers go there)
    private/entrants.csv  entry name, real name, email, charity, submission time

When an entry name is submitted more than once, the latest submission is
kept. Submissions after `picks_due_iso` are reported; add --allow-late to
accept them.
"""

import argparse
import csv
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import (CHARITY_TITLE, ENTRY_TITLE, NAME_TITLE, bonus_title, bracket_errors, bracket_labels, bracket_steps, bracket_title,
                    game_title, games_dir, load_season, pick_choices, read_games,
                    resolve_after_game, sure_thing_title, tiebreak_title)

TZ = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6,
      "PST": -8, "PDT": -7, "UTC": 0, "GMT": 0}


def parse_timestamp(text):
    """Google's formats: '2026/12/14 3:13:06 PM EST' (download) or '12/14/2026 15:13:06'."""
    text = text.strip()
    m = re.match(r"^(\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}:\d{2} [AP]M)(?: (\w+))?$", text)
    if m:
        t = datetime.strptime(m.group(1), "%Y/%m/%d %I:%M:%S %p")
        offset = TZ.get(m.group(2) or "EST", -5)
        return t.replace(tzinfo=timezone(timedelta(hours=offset)))
    for fmt in ("%m/%d/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:  # sheet exports carry no zone; assume Eastern
            return datetime.strptime(text, fmt).replace(tzinfo=timezone(timedelta(hours=-5)))
        except ValueError:
            pass
    return None


def find_column(header, title):
    for k, h in enumerate(header):
        if h.strip() == title:
            return k
    return None


def find_columns(header, title):
    """Every column for a question asked in several sections (the bracket)."""
    return [k for k, h in enumerate(header) if h.strip() == title]


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("season_dir")
    ap.add_argument("responses_csv")
    ap.add_argument("--allow-late", action="store_true",
                    help="accept submissions after picks_due_iso")
    args = ap.parse_args()

    season_dir = Path(args.season_dir)
    season = load_season(season_dir)
    games = read_games(games_dir(season_dir) / "bowlResults.csv")
    steps = bracket_steps(games)
    labels = bracket_labels(games) if steps else []
    asked = [g for g in games if not steps or g["round"] == "BOWL"]
    bonus = season.get("bonus", [])
    tiebreakers = season.get("tiebreaker", [])
    n_st = season["sure_things"]
    deadline = datetime.fromisoformat(season["picks_due_iso"]) if season.get("picks_due_iso") else None

    with open(args.responses_csv, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    header, data = rows[0], rows[1:]

    errors, warnings = [], []
    col = {}
    for key, title in ([("Timestamp", "Timestamp"),
                        ("entry", ENTRY_TITLE), ("name", NAME_TITLE),
                        ("st", sure_thing_title(n_st))]
                       + [(g["id"], game_title(g)) for g in asked]
                       + [(b["id"], bonus_title(b)) for b in bonus]
                       + [(t["id"], tiebreak_title(t)) for t in tiebreakers]):
        k = find_column(header, title)
        if k is None:
            errors.append(f"missing column {title!r} (was the form rebuilt after a change?)")
        col[key] = k
    step_cols = [find_columns(header, bracket_title(games, step)) for step in steps]
    for step, cols in zip(steps, step_cols):
        if not cols:
            errors.append(f"missing column {bracket_title(games, step)!r} "
                          "(was the form rebuilt after a change?)")
    # Google names the collected email "Email Address" or, for verified
    # (signed-in) responders, "Username".
    col["email"] = next((k for k in (find_column(header, t) for t in ("Email Address", "Username"))
                         if k is not None), None)
    if col["email"] is None:
        errors.append("missing column 'Email Address' (or 'Username')")
    if errors:
        sys.exit("error:\n  " + "\n  ".join(errors))

    col["charity"] = find_column(header, CHARITY_TITLE)
    if col["charity"] is None:
        warnings.append(f"no {CHARITY_TITLE!r} column (form built before it was added); "
                        "charities left blank")

    choices = {g["id"]: pick_choices(games, g["id"]) for g in games}
    bowl_ids = {g["id"] for g in games if g["round"] == "BOWL"}
    entries = {}
    for line, r in enumerate(data, 2):
        r = r + [""] * (len(header) - len(r))
        entry = " ".join(r[col["entry"]].split())
        where = f"row {line} ({entry or 'no entry name'})"
        if not entry:
            errors.append(f"{where}: blank entry name")
            continue
        when = parse_timestamp(r[col["Timestamp"]])
        if when is None:
            warnings.append(f"{where}: could not read timestamp {r[col['Timestamp']]!r}")
        elif deadline and when > deadline:
            (warnings if args.allow_late else errors).append(
                f"{where}: submitted {when:%b %d %H:%M %Z}, after the deadline")
        picks = {}
        for g in asked:
            p = r[col[g["id"]]].strip()
            if p not in choices[g["id"]]:
                errors.append(f"{where}: game {g['id']} pick {p!r} is not one of {choices[g['id']]}")
            picks[g["id"]] = p
        bracket_ok = bool(steps)
        for step, cols, known in zip(steps, step_cols, labels):
            answers = [r[k].strip() for k in cols if r[k].strip()]
            if len(answers) != 1 or answers[0] not in known:
                errors.append(f"{where}: playoff games {step}: expected one of the bracket "
                              f"choices, got {answers}")
                bracket_ok = False
                continue
            picks.update(known[answers[0]])
        if bracket_ok:
            errors += [f"{where}: bracket: {e}" for e in bracket_errors(games, picks)]
        st_ids = [int(x) for x in re.findall(r"(?:^|, |;\s*)(\d+)\. ", r[col["st"]])]  # Google joins with ", " or ";"
        if len(set(st_ids)) != n_st or not set(st_ids) <= bowl_ids:
            errors.append(f"{where}: needs exactly {n_st} non-playoff sure things, got {st_ids}")
        answers = {}
        for b in bonus:
            a = r[col[b["id"]]].strip()
            if a not in b["choices"]:
                errors.append(f"{where}: {b['id']} answer {a!r} is not one of {b['choices']}")
            answers[b["id"]] = a
        guesses = {}
        for t in tiebreakers:
            a = r[col[t["id"]]].strip().replace(",", "")
            if not re.fullmatch(r"\d+", a):
                errors.append(f"{where}: {t['id']} tiebreaker {a!r} is not a whole number")
            guesses[t["id"]] = a
        charity = " ".join(r[col["charity"]].split()) if col["charity"] is not None else ""
        if col["charity"] is not None and not charity:
            warnings.append(f"{where}: no preferred charity")
        key = entry.casefold()
        if key in entries:
            warnings.append(f"{where}: entry name repeats row {entries[key]['line']}; keeping the later one")
            if when and entries[key]["when"] and when < entries[key]["when"]:
                continue
        entries[key] = {"line": line, "entry": entry, "when": when, "picks": picks,
                        "st": set(st_ids), "bonus": answers, "tb": guesses,
                        "name": r[col["name"]].strip(), "email": r[col["email"]].strip(),
                        "charity": charity}

    for w in warnings:
        print("warning:", w)
    if errors:
        sys.exit(f"error: {len(errors)} problem(s); nothing written\n  " + "\n  ".join(errors))

    names = sorted((e["entry"] for e in entries.values()), key=str.casefold)
    E = [entries[n.casefold()] for n in names]
    write_csv(season_dir / "bowlPickStrings.csv",
              [names] + [[e["picks"][g["id"]] for e in E] for g in games])
    write_csv(season_dir / "bowlPicks.csv",
              [names] + [[int(e["picks"][g["id"]] == g["fav"]) for e in E] for g in games])
    write_csv(season_dir / "bowlPicksSureThing.csv",
              [names] + [[int(g["id"] in e["st"]) for e in E] for g in games])
    write_csv(season_dir / "bonusPicks.csv",
              [names] + [[e["bonus"][b["id"]] for e in E] for b in bonus])
    if tiebreakers:
        write_csv(season_dir / "tiebreakPicks.csv",
                  [names] + [[e["tb"][t["id"]] for e in E] for t in tiebreakers])
        if not (games_dir(season_dir) / "tiebreakResults.csv").exists():
            write_csv(games_dir(season_dir) / "tiebreakResults.csv",
                      [[t["id"], t["question"], "None"] for t in tiebreakers])
    if not (games_dir(season_dir) / "bonusResults.csv").exists():
        write_csv(games_dir(season_dir) / "bonusResults.csv",
                  [[b["id"], b["question"], b["points"], "None",
                    resolve_after_game(games, b["after_game"])] for b in bonus])
    (season_dir / "private").mkdir(exist_ok=True)
    write_csv(season_dir / "private" / "entrants.csv",
              [["entry", "name", "email", "charity", "submitted"]]
              + [[e["entry"], e["name"], e["email"], e["charity"],
                  e["when"].isoformat() if e["when"] else ""] for e in E])
    print(f"wrote picks for {len(E)} entries to {season_dir}")


if __name__ == "__main__":
    main()
