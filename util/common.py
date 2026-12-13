"""Shared helpers for the season-setup utilities (fetch, form, parse, results).

bowlResults.csv has no header row. Columns 1-7 are what bowl_pool.py reads;
the rest are used only by the utilities:

    1 id          game number, 1..N in kickoff order
    2 bowl        display name
    3 spread      points; 0 for CFP games whose teams are not known at pick time
    4 fav         favorite (for QF: the bye team; later rounds: placeholder until set)
    5 dog         underdog (or placeholder such as "BYU/Indiana")
    6 points      base points for a correct pick
    7 favWon      1 favorite won, 0 underdog won, -1 not played
    8 kickoff     Eastern time, "YYYY-MM-DD HH:MM"
    9 espn_id     ESPN event id (blank for semis until the bracket is set)
   10 round       BOWL, R1, QF, SF, NC
   11 feeds       game ids feeding this CFP game, "|"-separated
"""

import csv
import tomllib
from pathlib import Path

COLUMNS = ["id", "bowl", "spread", "fav", "dog", "points", "favWon",
           "kickoff", "espn_id", "round", "feeds"]
CFP_ROUNDS = ("R1", "QF", "SF", "NC")


def _own_toml(folder):
    path = Path(folder) / "season.toml"
    if not path.exists():
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_season(folder):
    """Settings for a season folder or a pool folder.

    A pool (one of several groups playing the same season) is a subfolder
    of the season, input/2026-2027/family/, whose season.toml names the
    season, `season = "2026-2027"`. The season's settings are the defaults
    and the pool's keys override them (title, entry_fee, payouts, payment,
    unlisted, highlight, ...).
    """
    own = _own_toml(folder)
    if "season" not in own:
        return own
    return {**_own_toml(games_dir(folder)), **own}


def games_dir(folder):
    """The folder holding bowlResults.csv, dogScoreBonus.csv, bonusResults.csv
    and tiebreakResults.csv.

    A pool shares these with its season, so a result entered once counts in
    every pool. The season is the pool's parent folder (or, for an older
    layout, a sibling folder of that name).
    """
    folder = Path(folder)
    own = _own_toml(folder)
    if "season" not in own:
        return folder
    return folder.parent if folder.parent.name == own["season"] else folder.parent / own["season"]


def season_pools(season_dir):
    """The pool folders that play this season (subfolders naming it in season.toml)."""
    season_dir = Path(season_dir)
    if not season_dir.is_dir():
        return []
    return sorted(d for d in season_dir.iterdir()
                  if d.is_dir() and _own_toml(d).get("season") == season_dir.name)


# ---- prizes and tiebreakers ----------------------------------------------
#
# A season can award separate prizes on subsets of the games, each with its
# own standings page: e.g. "bowls" (the non-playoff bowls), "cfp" (the
# playoff) and "combined" (everything). Sure things are bowl picks, so they
# count wherever their bowl does; each bonus question names its prize.

def prize_game_ids(games, prize):
    """Ids of the games a prize scores: prize["games"] is BOWL, CFP or ALL."""
    which = prize.get("games", "ALL")
    if which == "BOWL":
        return [g["id"] for g in games if g["round"] == "BOWL"]
    if which == "CFP":
        return [g["id"] for g in games if g["round"] in CFP_ROUNDS]
    return [g["id"] for g in games]


def prize_has_bonus(prize, bonus):
    """Does this bonus question count toward this prize? Combined counts all."""
    return prize.get("games", "ALL") == "ALL" or bonus.get("prize") == prize["id"]


def prize_lines(season):
    """One plain-text line per prize: what it counts."""
    bonus = season.get("bonus", [])
    out = []
    for p in season.get("prize", []):
        ids = [b["id"] for b in bonus if prize_has_bonus(p, b)]
        which = p.get("games", "ALL")
        if which == "BOWL":
            what = f"the non-playoff bowls, your {season['sure_things']} sure things"
        elif which == "CFP":
            what = "the playoff games"
        else:
            what = "everything: every game, sure thing and bonus question"
            ids = []
        if ids:
            what += f", and bonus questions {', '.join(ids)}"
        out.append(f"{p['title']}: {what}.")
    return out


def money_line(season):
    """The entry fee and how the pot is split, or '' for a pool without a fee."""
    fee = season.get("entry_fee")
    if not fee:
        return ""
    pay = season.get("payouts") or {}
    if isinstance(pay, dict):
        split = ", ".join(f"{p['title']} {round(100 * pay.get(p['id'], 0))}%"
                          for p in season.get("prize", []))
        return (f"${fee} per entry. The pot is split among the prize winners: {split}. "
                "If the tiebreaker is tied too, the tied entries split that prize.")
    shares = " / ".join(f"{round(100 * x)}%" for x in pay)
    return f"${fee} per entry; the pot pays the top {len(pay)} ({shares}), ties split."


def tiebreak_title(t):
    return f"{t['id']}. Tiebreaker: {t['question']}"


def read_tiebreak_answers(season_dir):
    """{tiebreaker id: number or None} from tiebreakResults.csv (id, question, answer)."""
    path = Path(season_dir) / "tiebreakResults.csv"
    out = {}
    if path.exists():
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.reader(f):
                if r and r[0].strip():
                    a = r[2].strip() if len(r) > 2 else ""
                    out[r[0].strip()] = float(a) if a not in ("", "None") else None
    return out


def read_games(path):
    games = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if not row or not row[0].strip():
                continue
            row = [c.strip() for c in row] + [""] * (len(COLUMNS) - len(row))
            g = dict(zip(COLUMNS, row))
            g["id"] = int(g["id"])
            g["round"] = g["round"] or "BOWL"
            g["feeds"] = [int(x) for x in g["feeds"].split("|") if x]
            games.append(g)
    return games


def write_games(path, games):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for g in games:
            row = dict(g, feeds="|".join(str(x) for x in g["feeds"]),
                       spread=fmt_spread(g["spread"]))
            w.writerow([row[c] for c in COLUMNS])


def fmt_spread(x):
    x = float(x)
    return str(int(x)) if x == int(x) else str(x)


def possible_teams(games, gid):
    """Every team that could play in game `gid`, following the bracket feeds."""
    by_id = {g["id"]: g for g in games}
    g = by_id[gid]
    if g["round"] in ("BOWL", "R1"):
        return [g["fav"], g["dog"]]
    teams = [g["fav"]] if g["round"] == "QF" else []
    for f in g["feeds"]:
        teams += possible_teams(games, f)
    return teams


def pick_choices(games, gid):
    """The team names an entrant may pick for game `gid`."""
    return possible_teams(games, gid)


# ---- the playoff bracket on the form ------------------------------------
#
# Google Forms cannot filter one question's choices by an earlier answer, but
# it can send each answer to a different section. So the playoff is asked in
# steps, and each step gets one section per combination of earlier picks that
# it depends on, listing only the teams the entrant has advanced. A first-round
# game is asked together with the quarterfinal it feeds, and the last
# semifinal together with the title game, which keeps the form to about 90
# sections while each entrant sees 6 playoff pages.

def participants(g, winners):
    """The two teams in game `g`, given the picked winners of its feeder games."""
    if g["round"] in ("BOWL", "R1"):
        return [g["fav"], g["dog"]]
    return ([g["fav"]] if g["round"] == "QF" else []) + [winners[f] for f in g["feeds"]]


def bracket_steps(games):
    """The playoff as form steps, each a list of game ids, in bracket order.

    Returns [] when the season has no title game with feeds (no bracket).
    """
    by_id = {g["id"]: g for g in games}
    finals = [g for g in games if g["round"] == "NC" and g["feeds"]]
    if not finals:
        return []
    steps = []

    def walk(gid):
        g = by_id[gid]
        if g["round"] == "QF":
            steps.append([*g["feeds"], gid])
        elif g["round"] == "R1":
            steps.append([gid])
        else:
            for f in g["feeds"]:
                walk(f)
            steps.append([gid])

    walk(finals[0]["id"])
    if len(steps) >= 2 and by_id[steps[-2][-1]]["round"] == "SF":
        steps[-2:] = [steps[-2] + steps[-1]]
    asked = sorted(gid for s in steps for gid in s)
    cfp = sorted(g["id"] for g in games if g["round"] in CFP_ROUNDS)
    if asked != cfp:
        raise ValueError(f"bracket feeds do not cover the playoff games: {asked} vs {cfp}")
    return steps


def bracket_title(games, step):
    """Question title for a bracket step, e.g. '8 + 40. CFP First Round (at Texas) +
    CFP Quarterfinal (Rose)'. The leading ids map a response column back to its games."""
    by_id = {g["id"]: g for g in games}
    return (" + ".join(str(gid) for gid in step) + ". "
            + " + ".join(by_id[gid]["bowl"] for gid in step))


def step_options(games, step, state):
    """(label, {game id: winner}) for every consistent way to pick this step,
    given `state`, the picked winners of earlier games it depends on."""
    by_id = {g["id"]: g for g in games}
    opts = [({}, [])]
    for gid in step:
        nxt = []
        for won, words in opts:
            teams = participants(by_id[gid], {**state, **won})
            for t in teams:
                other = " / ".join(x for x in teams if x != t)
                nxt.append(({**won, gid: t}, words + [f"{t} over {other}"]))
        opts = nxt
    return [(", then ".join(words), won) for won, words in opts]


def bracket_sections(games):
    """Every section the branching form needs, in the order to create them.

    Each is {"key", "step" (index), "state", "options": [(label, winners,
    next_key or None)]}. A section's key encodes the step and the earlier
    picks it depends on; next_key None means the bracket is done.
    """
    steps = bracket_steps(games)
    by_id = {g["id"]: g for g in games}
    later_feeds = [{f for s in steps[k + 1:] for gid in s for f in by_id[gid]["feeds"]}
                   for k in range(len(steps))]

    def key(k, state):
        return f"{k}:" + "|".join(f"{gid}={t}" for gid, t in sorted(state.items()))

    sections, frontier = [], [{}]
    for k, step in enumerate(steps):
        nxt, seen = [], set()
        for state in frontier:
            options = []
            for label, won in step_options(games, step, state):
                carry = {gid: t for gid, t in {**state, **won}.items() if gid in later_feeds[k]}
                if k + 1 < len(steps):
                    options.append((label, won, key(k + 1, carry)))
                    if key(k + 1, carry) not in seen:
                        seen.add(key(k + 1, carry))
                        nxt.append(carry)
                else:
                    options.append((label, won, None))
            sections.append({"key": key(k, state), "step": k, "state": state,
                             "options": options})
        frontier = nxt
    return sections


def bracket_labels(games):
    """For each step: {choice label: {game id: winner}} over all its sections."""
    out = [{} for _ in bracket_steps(games)]
    for s in bracket_sections(games):
        for label, won, _ in s["options"]:
            out[s["step"]][label] = won
    return out


def bracket_errors(games, picks):
    """Problems with a full set of picks ({game id: team}) as a bracket."""
    errors = []
    for g in games:
        if g["round"] not in CFP_ROUNDS:
            continue
        teams = participants(g, picks)
        if picks.get(g["id"]) not in teams:
            errors.append(f"game {g['id']} pick {picks.get(g['id'])!r} is not one of the teams "
                          f"you advanced into it, {teams}")
    return errors


def read_dog_bonus(season_dir):
    """Rows of (low, high, multiplier) from dogScoreBonus.csv."""
    rows = []
    with open(Path(season_dir) / "dogScoreBonus.csv", encoding="utf-8-sig") as f:
        for r in csv.reader(f):
            if r:
                rows.append((float(r[0]), float(r[1]), float(r[2])))
    return rows


def dog_multiplier(spread, table):
    for lo, hi, m in table:
        if lo <= float(spread) < hi:
            return m
    raise ValueError(f"spread {spread} not covered by dogScoreBonus.csv")


# Form question titles. The leading "<id>." is how parse_form.py maps a
# response column back to its game, so the form and parser must agree.
def game_title(g):
    return f"{g['id']}. {g['bowl']}"


def bonus_title(b):
    return f"{b['id']}. {b['question']}"


def sure_thing_title(n):
    return f"Sure things: pick exactly {n} bowls"


ENTRY_TITLE = "Entry name"
NAME_TITLE = "Your name"
CHARITY_TITLE = "Preferred charity"


def resolve_after_game(games, key):
    """Map a season.toml `after_game` value to a game id."""
    if isinstance(key, int):
        return key
    if isinstance(key, str) and key.isdigit():
        return int(key)
    if key == "last-bowl":
        return max(g["id"] for g in games if g["round"] == "BOWL")
    if key == "last-cfp-first-round":
        return max(g["id"] for g in games if g["round"] == "R1")
    if key == "championship":
        return max(g["id"] for g in games if g["round"] == "NC")
    raise ValueError(f"unknown after_game: {key!r}")
