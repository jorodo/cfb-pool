# CLAUDE.md — bowl pool

A college football bowl pool, run most winters since 2014. Entrants pick every
bowl and CFP game. Underdogs pay more the bigger the spread
(`input/<season>/dogScoreBonus.csv`), there are 3 sure things (+1 each), and
there are bonus questions. The output is a static RST/HTML site published to
jrd.spinodal.org (GitHub Pages). The author publishes from a Linux box. This
Windows copy is for development and previews.

## Read first

- `README`: the season workflow, start to finish.
- `util/common.py`: the column layout of `bowlResults.csv`. It has no header row.
  `bowl_pool.py` reads columns 1-7; the utilities use 8-11.
- `input/<season>/season.toml`: points, entry fee, payouts, deadline, bonus
  questions, prizes, tiebreakers. From 2026-27 a season has pools as
  subfolders (`input/2026-2027/family/`, `.../delinquents/`), each a
  season.toml naming the season plus its own form, sheet, picks and pages.
  Games, results, bonus and tiebreaker answers live once, in the season
  folder (`common.games_dir`). Each `[[prize]]` (bowls, cfp, combined) gets its
  own standings, built by `main.py` from filtered copies of the pool's inputs.

## Build

```sh
export PATH=/c/cygwin64/bin:$PATH && make test    # preview -> srv/test/
make check                                        # tests; run after any change
```

- Python 3 runs through `uv` (`pyproject.toml`). Python 2 and `rst2html` are
  not needed: `main.py` renders HTML with docutils' html5 writer and embeds
  `bowlpool.css`.
- Claude's Bash tool is Git Bash, which has no `make`, so put Cygwin's make
  on the PATH as above. The author uses plain `make` on Linux.
- Do not run `make all` or `make test-site` here: they copy to the Pages
  repo on the Linux box.
- `make clean` only removes `srv/test/`. `srv/<season>/` holds the published
  pages of past seasons. `make site` skips completed seasons; `make past`
  rebuilds them (layout changes only; `make check` pins their scores).
- TeX Live is in Cygwin: `make sheets` builds the instruction PDFs with
  `/c/cygwin64/bin` on the PATH (it calls `pdftex -fmt=pdflatex`).
- Shell quirk: an `rtk` hook rewrites `grep`/`head`/`find`. Use the Grep/Glob
  tools, or `command -p grep`.

## Rules

- **Scores must not change by accident.** `make check` rescores every past
  pool and compares it with `tests/expected/` (2025-26: the original Python 2
  output; earlier seasons: equal to the published scores and ranks). Any scoring change has to be deliberate, with the
  expected files updated in the same commit.
- **Spreads lock when the form goes out.** Never rerun `make fetch` after picks
  are in (it refuses without `--force`). Edit `bowlResults.csv` by hand only to
  fix a team name or a cancelled game.
- **Pick strings are the source of truth.** `bowlPickStrings.csv` holds team
  names. The 0/1 fav/dog value is derived from it against the current fav/dog,
  which is how bracket picks made before a matchup existed score correctly.
  `bowlPicks.csv` is written only for older tools.
- **Names and emails stay private.** Form responses and `entrants.csv` live in
  `input/<pool>/private/`, which is git-ignored (`input/**/private/`). Only entry names are
  published.
- The form and the parser share their question titles through `util/common.py`
  (`game_title`, `bonus_title`, `sure_thing_title`, `bracket_title`,
  `tiebreak_title`). Change
  them together, then rebuild the form. The playoff is a bracket built from
  branching sections (`bracket_sections`); the parser rejects any entry whose
  picks are not a consistent bracket.
- **Unlisted pools** (`unlisted = true`) are off the season page and noindex,
  not private: the URL is the only protection.
- **The Family pool never mentions money** (no fee; Lewis and John fund the
  donations privately). Keep fee and payout wording conditional on
  `entry_fee`.
- Keep the site simple: RST in, HTML out, one stylesheet, no JavaScript. Check
  pages at a phone width (390 px) after layout changes.
