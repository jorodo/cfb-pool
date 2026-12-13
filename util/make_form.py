#!/usr/bin/env python3
"""Write a Google Apps Script that builds a pool's pick form.

    uv run python util/make_form.py input/2026-2027_Family

Give it a pool folder (or a season folder that is its own pool). Writes
<pool>/form/make_form.gs; each pool gets its own form. To build it, open
https://script.google.com, start a new project, paste the file over the
starter code, save, and run `buildForm`. Approve the permission prompt
(the script creates a form in your Drive). The execution log then prints
the form's edit link and its public link.

Every pick is a fixed choice (radio buttons; checkboxes for sure things,
with Google enforcing exactly N), so the responses CSV always matches the
team names in bowlResults.csv. The playoff is asked as a bracket: branching
sections offer only teams the entrant has advanced (see common.py). Rerun
this script, and rebuild the form, after any change to bowlResults.csv or
season.toml.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from common import (CHARITY_TITLE, ENTRY_TITLE, NAME_TITLE, bonus_title,
                    bracket_sections,bracket_steps, bracket_title, dog_multiplier,
                    fmt_spread, game_title, games_dir, load_season, money_line, pick_choices,
                    prize_lines, read_dog_bonus, read_games, sure_thing_title, tiebreak_title)

ROUND_NAMES = {"R1": "first round", "QF": "quarterfinal", "SF": "semifinal",
               "NC": "championship"}


def when(g):
    """'Tue Dec 15, 5:30 pm' (Eastern), without zero padding on any platform."""
    t = datetime.strptime(g["kickoff"], "%Y-%m-%d %H:%M")
    hour = t.hour % 12 or 12
    return f"{t:%a %b} {t.day}, {hour}:{t:%M} {'am' if t.hour < 12 else 'pm'}"


def pts(x):
    x = float(x)
    return str(int(x)) if x == int(x) else f"{x:g}"


def help_text(g, table):
    base = float(g["points"])
    unit = "pt" if base == 1 else "pts"
    if g["round"] in ("BOWL", "R1") and float(g["spread"]) > 0:
        m = dog_multiplier(g["spread"], table)
        return (f"{g['fav']} −{fmt_spread(g['spread'])} vs. {g['dog']} · {when(g)} · "
                f"{g['fav']} pays {pts(base)} {unit}, {g['dog']} pays {pts(base * m)}")
    if g["round"] in ("BOWL", "R1"):
        return f"{g['fav']} vs. {g['dog']} (pick 'em) · {when(g)} · {pts(base)} {unit}"
    return f"{when(g)} · {pts(base)} pts"


def rules(season, games, table):
    p = season["points"]
    lo, hi = p["new_years_window"]
    nyd = datetime.strptime(lo, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ") + \
        "–" + datetime.strptime(hi, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
    bands = ", ".join(
        f"{'<' + fmt_spread(hi_) if lo_ == 0 else (fmt_spread(lo_) + '+' if hi_ == float('inf') else fmt_spread(lo_) + '–' + fmt_spread(hi_))}: ×{pts(m)}"
        for lo_, hi_, m in table)
    lines = [
        f"Picks due {season['picks_due']}. {season.get('payment', '')}".strip(),
        "",
        f"Pick the winner of every game ({len(games)} total).",
        f"• A correct pick on the favorite earns the game's points: {p['default']} per bowl, "
        f"{p['new_years']} for bowls {nyd}, and {p['cfp_first_round']}/{p['cfp_quarterfinal']}/"
        f"{p['cfp_semifinal']}/{p['cfp_championship']} for the playoff first round/"
        "quarterfinals/semifinals/championship.",
        f"• A correct underdog pick earns more, by spread: {bands}.",
        f"• Choose {season['sure_things']} sure things among the non-playoff bowls: "
        "+1 each if that pick wins.",
        "• Playoff: pick the whole bracket now, one page at a time. Each page offers only the "
        "teams you have advanced. Games after the first round have no spread.",
    ]
    if season.get("prize"):
        lines += ["", "Prizes:"] + [f"• {line}" for line in prize_lines(season)]
    for t in season.get("tiebreaker", []):
        users = [x["title"] for x in season.get("prize", []) if x.get("tiebreaker") == t["id"]]
        lines.append(f"• Tiebreaker for {' and '.join(users) or 'ties'}: {t['question'][:1].lower() + t['question'][1:]}"
                     " (closest guess wins).")
    lines.append("")
    money = money_line(season)
    lines.append((money + " " if money else "") + "You can edit your picks until the deadline "
                 "using the link in your confirmation email.")
    return "\n".join(lines)


def bracket_payload(games, table):
    """The playoff as branching sections (see common.bracket_sections)."""
    steps = bracket_steps(games)
    by_id = {g["id"]: g for g in games}
    out = []
    for s in bracket_sections(games):
        step = steps[s["step"]]
        help_lines = [f"{by_id[gid]['bowl']}: {help_text(by_id[gid], table)}" for gid in step]
        if s["step"] == 0:
            help_lines = ["Pick the bracket in order. Each page offers only the teams you have "
                          "advanced; to change an earlier round, go Back."] + help_lines
        out.append({"key": s["key"], "step": s["step"],
                    "title": f"College Football Playoff ({s['step'] + 1} of {len(steps)})",
                    "help": "\n".join(help_lines),
                    "question": bracket_title(games, step),
                    "choices": [{"label": label, "next": nxt} for label, _, nxt in s["options"]]})
    return out


def bonus_help(season, b):
    unit = "pt" if float(b["points"]) == 1 else "pts"
    prize = next((x["title"] for x in season.get("prize", []) if x["id"] == b.get("prize")), None)
    return f"{pts(b['points'])} {unit}" + (f" · counts toward {prize} and Combined" if prize else "")


def build_payload(season_dir):
    season = load_season(season_dir)
    games = read_games(games_dir(season_dir) / "bowlResults.csv")
    table = read_dog_bonus(games_dir(season_dir))
    bracket = bracket_payload(games, table) if bracket_steps(games) else []
    sections = [("Bowl games", "Non-playoff bowls in kickoff order (Eastern time).",
                 [g for g in games if g["round"] == "BOWL"])]
    if not bracket:  # no bracket feeds: one question per playoff game, every possible team
        sections.append(("College Football Playoff", "Each later-round game lists every team "
                         "that could get there; a pick on a team that is eliminated earns 0.",
                         [g for g in games if g["round"] != "BOWL"]))
    payload = {
        "title": f"{season['title']} Picks",
        "description": rules(season, games, table),
        "sections": [{"title": t, "help": h, "questions": [
            {"title": game_title(g), "help": help_text(g, table),
             "choices": pick_choices(games, g["id"])} for g in gs]}
            for t, h, gs in sections],
        "sureThings": {"title": sure_thing_title(season["sure_things"]),
                       "count": season["sure_things"],
                       "help": "Your pick in each of these bowls earns +1 if it wins.",
                       "choices": [game_title(g) for g in games if g["round"] == "BOWL"]},
        "bonus": [{"title": bonus_title(b), "help": bonus_help(season, b),
                   "choices": b["choices"]} for b in season.get("bonus", [])],
        "tiebreakers": [{"title": tiebreak_title(t),
                         "help": "A whole number. Used only to break a tie on points: the "
                                 "closest guess wins."} for t in season.get("tiebreaker", [])],
        "bracket": bracket,
        "about": [
            {"title": ENTRY_TITLE, "help": "Shown on the public leaderboard. Pick something fun; "
                                           "use a different name for each entry."},
            {"title": NAME_TITLE, "help": "Private: used only to sort out payouts."
             if season.get("entry_fee") else "Private: so we know whose entry this is."},
            {"title": CHARITY_TITLE, "help": "If this entry wins a prize, the donation goes to "
                                             "this charity. Private: not shown on the site."},
        ],
    }
    return payload


GS_TEMPLATE = """\
// Builds the bowl pool pick form. GENERATED by util/make_form.py from
// bowlResults.csv and season.toml: rerun that script instead of editing.
//
// Use: script.google.com > New project > paste this file > Save > Run buildForm.
// The execution log prints the edit link and the link to send to entrants.

const POOL = __PAYLOAD__;

function buildForm() {
  const form = FormApp.create(POOL.title);
  form.setDescription(POOL.description)
      .setCollectEmail(true)
      .setAllowResponseEdits(true)
      .setProgressBar(true)
      .setConfirmationMessage('Picks received. Use the edit link in your email to change them before the deadline.');

  POOL.about.forEach(function (q) {
    form.addTextItem().setTitle(q.title).setHelpText(q.help).setRequired(true);
  });

  POOL.sections.forEach(function (section) {
    form.addPageBreakItem().setTitle(section.title).setHelpText(section.help);
    section.questions.forEach(function (q) {
      form.addMultipleChoiceItem().setTitle(q.title).setHelpText(q.help)
          .setChoiceValues(q.choices).setRequired(true);
    });
  });

  form.addPageBreakItem().setTitle('Sure things, bonus questions and tiebreakers');
  const st = form.addCheckboxItem().setTitle(POOL.sureThings.title)
      .setHelpText(POOL.sureThings.help)
      .setChoiceValues(POOL.sureThings.choices).setRequired(true);
  st.setValidation(FormApp.createCheckboxValidation()
      .setHelpText('Pick exactly ' + POOL.sureThings.count + '.')
      .requireSelectExactly(POOL.sureThings.count).build());

  POOL.bonus.forEach(function (q) {
    form.addMultipleChoiceItem().setTitle(q.title).setHelpText(q.help)
        .setChoiceValues(q.choices).setRequired(true);
  });

  POOL.tiebreakers.forEach(function (q) {
    form.addTextItem().setTitle(q.title).setHelpText(q.help).setRequired(true)
        .setValidation(FormApp.createTextValidation()
            .setHelpText('Enter a whole number, e.g. 52.')
            .requireWholeNumber().build());
  });

  // The playoff bracket: one section per step and per combination of earlier
  // picks, so each choice offers only teams the entrant has advanced. Create
  // every section first, then point each choice at the section it leads to.
  const pages = {}, asked = [];
  POOL.bracket.forEach(function (s) {
    pages[s.key] = form.addPageBreakItem().setTitle(s.title).setHelpText(s.help);
    asked.push([s, form.addMultipleChoiceItem().setTitle(s.question).setRequired(true)]);
  });
  asked.forEach(function (pair) {
    const s = pair[0], item = pair[1];
    item.setChoices(s.choices.map(function (c) {
      return item.createChoice(c.label,
          c.next ? pages[c.next] : FormApp.PageNavigationType.SUBMIT);
    }));
  });

  Logger.log('Edit the form:   ' + form.getEditUrl());
  Logger.log('Send entrants:   ' + form.getPublishedUrl());
}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("season_dir")
    args = ap.parse_args()
    payload = build_payload(args.season_dir)
    out = Path(args.season_dir) / "form" / "make_form.gs"
    out.parent.mkdir(exist_ok=True)
    out.write_text(GS_TEMPLATE.replace(
        "__PAYLOAD__", json.dumps(payload, indent=2, ensure_ascii=False)),
        encoding="utf-8", newline="\n")
    n = sum(len(s["questions"]) for s in payload["sections"])
    print(f"wrote {out}: {n} game questions, {len(payload['bracket'])} playoff bracket "
          f"sections, {len(payload['sureThings']['choices'])} sure-thing choices, "
          f"{len(payload['bonus'])} bonus questions")


if __name__ == "__main__":
    main()
