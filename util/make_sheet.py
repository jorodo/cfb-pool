#!/usr/bin/env python3
"""Write a pool's instruction sheet: how scoring works, the prizes, and every game.

    uv run python util/make_sheet.py input/2026-2027/family

Writes <pool>/sheet/instructions.tex and, when pdflatex is on the PATH,
builds instructions.pdf next to it (twice, so the long table settles).
Everything comes from the season's bowlResults.csv, dogScoreBonus.csv and
season.toml plus the pool's season.toml (title, fee, payouts, prize_note,
form_url), so rerun it after any change there.
"""

import argparse
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from common import (CFP_ROUNDS, dog_multiplier, fmt_spread, games_dir, load_season,
                    prize_has_bonus, read_dog_bonus, read_games)

ROUND = {"R1": "CFP first round", "QF": "CFP quarterfinal", "SF": "CFP semifinal",
         "NC": "CFP championship"}


def tex(text):
    """Escape plain text for LaTeX."""
    out = []
    for c in str(text):
        out.append({"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
                    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
                    "^": r"\textasciicircum{}", "\\": r"\textbackslash{}",
                    "’": "'", "ʻ": "'", "–": "--", "—": "---", "×": r"$\times$",
                    "−": "--"}.get(c, c))
    return "".join(out)


def pts(x):
    x = float(x)
    return str(int(x)) if x == int(x) else f"{x:g}"


def kickoff(g):
    """'Tue Dec 15, 5:30 pm' (Eastern)."""
    if not g["kickoff"]:
        return ""
    t = datetime.strptime(g["kickoff"], "%Y-%m-%d %H:%M")
    hour = t.hour % 12 or 12
    return f"{t:%a %b} {t.day}, {hour}:{t:%M} {'am' if t.hour < 12 else 'pm'}"


def band(lo, hi):
    if lo == 0:
        return f"under {fmt_spread(hi)}"
    if hi == float("inf"):
        return f"{fmt_spread(lo)} or more"
    return f"{fmt_spread(lo)} to under {fmt_spread(hi)}"


def totals(games, table, season):
    """The point totals Lewis asked for, as (label, value) rows."""
    bowls = [g for g in games if g["round"] == "BOWL"]
    cfp = [g for g in games if g["round"] in CFP_ROUNDS]
    fav = sum(float(g["points"]) for g in bowls)
    dog = sum(float(g["points"]) * dog_multiplier(g["spread"], table) for g in bowls)
    r1 = [g for g in cfp if g["round"] == "R1"]
    later = sum(float(g["points"]) for g in cfp if g["round"] != "R1")
    cfp_fav = sum(float(g["points"]) for g in r1) + later
    cfp_dog = sum(float(g["points"]) * dog_multiplier(g["spread"], table) for g in r1) + later
    bonus = season.get("bonus", [])
    prizes = {p["id"]: p for p in season.get("prize", [])}
    def extra(pid):
        return sum(float(b["points"]) for b in bonus if pid in prizes and
                   prize_has_bonus(prizes[pid], b) and b.get("prize") == pid)
    st = season["sure_things"]
    return [
        (f"Non-playoff bowls ({len(bowls)}), if every favorite you pick wins", pts(fav)),
        (f"Non-playoff bowls ({len(bowls)}), if every underdog you pick wins", pts(dog)),
        (f"Playoff ({len(cfp)} games), perfect bracket, first-round favorites win",
         pts(cfp_fav)),
        (f"Playoff ({len(cfp)} games), perfect bracket, first-round underdogs win",
         pts(cfp_dog)),
        (f"Sure things ({st} $\\times$ +1)", pts(st)),
        (f"Bonus questions ({len(bonus)})", pts(sum(float(b['points']) for b in bonus))),
        ("Most possible, every pick right", pts(dog + cfp_dog + st +
                                                 sum(float(b['points']) for b in bonus))),
    ], {"bowls": (fav + st + extra("bowls"), dog + st + extra("bowls")),
        "cfp": (cfp_fav + extra("cfp"), cfp_dog + extra("cfp"))}


def build(pool_dir):
    season = load_season(pool_dir)
    shared = games_dir(pool_dir)
    games = read_games(shared / "bowlResults.csv")
    table = read_dog_bonus(shared)
    p = season["points"]
    lo, hi = p["new_years_window"]
    nyd = (datetime.strptime(lo, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ") + "--"
           + datetime.strptime(hi, "%Y-%m-%d").strftime("%b %d").replace(" 0", " "))
    rows, sub = totals(games, table, season)
    prizes = season.get("prize", [])
    bonus = season.get("bonus", [])
    tbs = season.get("tiebreaker", [])
    fee = season.get("entry_fee")
    pay = season.get("payouts") or {}
    L = []
    w = L.append

    w(r"""\documentclass[11pt]{article}
\usepackage[letterpaper,margin=0.75in]{geometry}
\usepackage[T1]{fontenc}
\usepackage{lmodern}
\usepackage{booktabs,longtable,array}
\usepackage[hidelinks]{hyperref}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0.5em}
\renewcommand{\arraystretch}{1.1}
\pagestyle{plain}
\begin{document}
""")
    w(r"{\LARGE\bfseries %s}\par" % tex(season["title"]))
    when = f"Picks are due {tex(season['picks_due'])}."
    link = season.get("form_url")
    how = (r"Enter at \url{%s}." % link) if link else "Enter with the Google Form link in the email."
    w(r"\medskip %s %s You can change your picks until the deadline with the edit link "
      r"in your confirmation email.\par" % (when, how))
    if fee:
        w(r"\textbf{Entry:} \$%s per entry. %s\par" % (pts(fee), tex(season.get("payment", ""))))

    # --- how to pick ---
    w(r"\section*{What you pick}")
    w(r"\begin{itemize}\setlength{\itemsep}{0pt}")
    w(r"\item The winner of every game: %d non-playoff bowls and the %d-game College Football "
      r"Playoff." % (sum(g["round"] == "BOWL" for g in games),
                     sum(g["round"] in CFP_ROUNDS for g in games)))
    w(r"\item \textbf{The playoff is a bracket.} Pick it all now, round by round: a team can "
      r"only win a game you have advanced it to. The form offers only those teams.")
    w(r"\item \textbf{%d sure things} among the non-playoff bowls." % season["sure_things"])
    w(r"\item %d bonus questions and %d tiebreaker%s." % (len(bonus), len(tbs),
                                                        "" if len(tbs) == 1 else "s"))
    w(r"\end{itemize}")

    # --- scoring ---
    w(r"\section*{Scoring}")
    w(r"A correct pick on the favorite earns the game's points. A correct pick on the "
      r"underdog earns the game's points times a multiplier that grows with the spread, so "
      r"long shots pay more. A wrong pick earns nothing.")
    w(r"\begin{minipage}[t]{0.48\textwidth}")
    w(r"\begin{tabular}{@{}lr@{}}\toprule Game & Points \\ \midrule")
    w(r"Non-playoff bowl & %s \\" % pts(p["default"]))
    w(r"Non-playoff bowl, %s & %s \\" % (nyd, pts(p["new_years"])))
    w(r"CFP first round & %s \\" % pts(p["cfp_first_round"]))
    w(r"CFP quarterfinal & %s \\" % pts(p["cfp_quarterfinal"]))
    w(r"CFP semifinal & %s \\" % pts(p["cfp_semifinal"]))
    w(r"CFP championship & %s \\" % pts(p["cfp_championship"]))
    w(r"\bottomrule\end{tabular}")
    w(r"\end{minipage}\hfill")
    w(r"\begin{minipage}[t]{0.48\textwidth}")
    w(r"\begin{tabular}{@{}lr@{}}\toprule Spread & Underdog pays \\ \midrule")
    for lo_, hi_, m in table:
        w(r"%s & $\times$%s \\" % (band(lo_, hi_), pts(m)))
    w(r"\bottomrule\end{tabular}")
    w(r"\end{minipage}")
    w(r"\par\medskip Example: a 1-point bowl with a 9-point spread pays 1 for the favorite "
      r"and 2 for the underdog.")
    w(r"\begin{itemize}\setlength{\itemsep}{0pt}")
    w(r"\item \textbf{Sure things:} +1 for each of your %d sure-thing picks that wins, on top "
      r"of the game's points." % season["sure_things"])
    w(r"\item \textbf{Playoff:} a pick scores only if your team plays in that game and wins "
      r"it. First-round games have spreads and pay underdog multipliers; later rounds have "
      r"no spread.")
    w(r"\end{itemize}")

    # --- prizes ---
    if prizes:
        w(r"\section*{Prizes}")
        w(r"There are three winners, each with its own standings page:")
        w(r"\begin{itemize}\setlength{\itemsep}{0pt}")
        for pz in prizes:
            ids = [b["id"] for b in bonus if prize_has_bonus(pz, b)]
            if pz.get("games") == "BOWL":
                what = (f"the non-playoff bowls, your {season['sure_things']} sure things, and "
                        f"bonus questions {', '.join(ids)}")
            elif pz.get("games") == "CFP":
                what = f"the playoff games and bonus questions {', '.join(ids)}"
            else:
                what = "everything: every game, sure thing and bonus question"
            share = (r" --- %d\%% of the pot" % round(100 * pay[pz["id"]])) \
                if fee and isinstance(pay, dict) and pz["id"] in pay else ""
            tb = next((t for t in tbs if t["id"] == pz.get("tiebreaker")), None)
            tbtext = f" Tiebreaker: {tb['id']}." if tb else ""
            w(r"\item \textbf{%s}%s: %s.%s" % (tex(pz["title"]), share, tex(what), tex(tbtext)))
        w(r"\end{itemize}")
        if fee:
            w(r"If entries are still tied after the tiebreaker, they split that prize.")
        if season.get("prize_note"):
            w(tex(season["prize_note"]))

    # --- bonus and tiebreakers ---
    w(r"\section*{Bonus questions and tiebreakers}")
    w(r"\begin{longtable}{@{}l>{\raggedright\arraybackslash}p{0.62\textwidth}rl@{}}")
    w(r"\toprule & Question & Pts & Counts toward \\ \midrule \endhead")
    names = {pz["id"]: pz["title"] for pz in prizes}
    for b in bonus:
        where = (names.get(b.get("prize"), "") + " and Combined") if b.get("prize") else "Combined"
        w(r"%s & %s & %s & %s \\" % (b["id"], tex(b["question"]), pts(b["points"]), tex(where)))
    for t in tbs:
        users = " and ".join(pz["title"] for pz in prizes if pz.get("tiebreaker") == t["id"])
        w(r"%s & %s; closest guess wins & -- & %s \\" % (t["id"], tex(t["question"]),
                                                       tex(users or "ties")))
    w(r"\bottomrule\end{longtable}")

    # --- totals ---
    w(r"\section*{Points available}")
    w(r"\begin{tabular}{@{}lr@{}}\toprule & Points \\ \midrule")
    for label, val in rows:
        w(r"%s & %s \\" % (label if "$" in label else tex(label), val))
    w(r"\bottomrule\end{tabular}")
    if prizes:
        w(r"\par\smallskip Bowls prize: %s to %s possible (game points, sure things, "
          r"bowl bonus questions). CFP prize: %s to %s possible." % (
              pts(sub["bowls"][0]), pts(sub["bowls"][1]), pts(sub["cfp"][0]), pts(sub["cfp"][1])))

    # --- the games ---
    w(r"\newpage\section*{The games}")
    w(r"Kickoff times are Eastern. Spread is the favorite's margin; Pts is what a correct "
      r"pick on the favorite / underdog earns. Playoff teams after the first round depend on "
      r"earlier results.")
    w(r"{\small\setlength{\tabcolsep}{4pt}"
      r"\begin{longtable}{@{}r>{\raggedright\arraybackslash}p{0.26\textwidth}l"
      r">{\raggedright\arraybackslash}p{0.15\textwidth}>{\raggedright\arraybackslash}"
      r"p{0.15\textwidth}rr@{}}")
    head = r"\# & Bowl & Date & Favorite & Underdog & Spread & Pts \\"
    w(r"\toprule %s \midrule \endfirsthead" % head)
    w(r"\toprule %s \midrule \endhead" % head)
    w(r"\bottomrule \endlastfoot")
    for g in games:
        base = float(g["points"])
        if g["round"] in ("BOWL", "R1"):
            pay_ = f"{pts(base)} / {pts(base * dog_multiplier(g['spread'], table))}"
            spread = fmt_spread(g["spread"]) if float(g["spread"]) else "pick"
        else:
            pay_, spread = pts(base), "--"
        name = tex(g["bowl"]) + (r" \textit{(%s)}" % ROUND[g["round"]]
                                 if g["round"] in ROUND and "CFP" not in g["bowl"] else "")
        if g["round"] in CFP_ROUNDS:  # playoff rows in bold, to find the bracket
            name = r"\textbf{%s}" % name
        w(r"%d & %s & %s & %s & %s & %s & %s \\" % (
            g["id"], name, tex(kickoff(g)), tex(g["fav"]), tex(g["dog"]), spread, pay_))
    w(r"\end{longtable}}")
    w(r"\end{document}")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pool_dir")
    args = ap.parse_args()
    pool = Path(args.pool_dir)
    out = pool / "sheet" / "instructions.tex"
    out.parent.mkdir(exist_ok=True)
    out.write_text(build(pool), encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    # pdflatex on Linux. On Windows, Cygwin's pdflatex is a symlink that Python
    # cannot run, so call its pdftex.exe with the LaTeX format instead.
    if shutil.which("pdflatex"):
        cmd = [shutil.which("pdflatex")]
    elif shutil.which("pdftex"):
        cmd = [shutil.which("pdftex"), "-progname=pdflatex", "-fmt=pdflatex"]
    else:
        print("pdflatex not found: build the PDF where TeX is installed, e.g.\n"
              f"  cd {out.parent} && pdflatex instructions.tex && pdflatex instructions.tex")
        return
    for _ in range(2):  # twice, so the long tables settle
        r = subprocess.run(cmd + ["-interaction=nonstopmode", "-halt-on-error", out.name],
                           cwd=out.parent, capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise SystemExit(r.stdout[-2000:])
    log = out.with_suffix(".log")
    if "Overfull" in log.read_text(errors="replace"):
        print(f"warning: something sticks out past the margin; see {log}")
    else:
        log.unlink()
    for ext in (".aux", ".out"):
        out.with_suffix(ext).unlink(missing_ok=True)
    print(f"wrote {out.with_suffix('.pdf')}")


if __name__ == "__main__":
    main()
