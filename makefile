#
# Makefile for bowl_pool
# John R. Dowdle
# Dec 30 2014; Python 3 + season tools, December 2026
#
# Python runs through uv (pyproject.toml pins numpy, matplotlib, docutils);
# override with `make PY=python3` on a machine with those installed.
# main.py renders the HTML itself (docutils), so rst2html is not needed.
#
#   make test               score active pools  -> srv/test/   (preview)
#   make site               score active pools  -> srv/
#   make past               rebuild every pool, completed seasons too -> srv/
#   make all                site, then copy srv/ to the GitHub Pages repo
#   make check              regression + season round-trip tests
#
# Season workflow. A season (SEASON) holds the games and results; each pool
# (POOL, e.g. 2026-2027/family) has its own form, picks and standings:
#   make fetch              ESPN bowls + spreads -> input/$(SEASON)/bowlResults.csv
#   make form  POOL=...     Google Form script   -> input/$(POOL)/form/make_form.gs
#   make forms              the form script for every pool of the season
#   make sheets             instruction sheet (.tex, and .pdf if pdflatex) -> input/$(POOL)/sheet/
#   make picks POOL=...     form responses CSV   -> pick files (RESPONSES=path)
#   make results            ESPN winners + CFP matchups -> bowlResults.csv
#

PY ?= $(if $(shell command -v uv 2>/dev/null),uv run python,python3)
SEASON = 2026-2027
SEASONDIR = input/$(SEASON)
POOLS = $(SEASON)/family $(SEASON)/delinquents
POOL = $(SEASON)/family
RESPONSES = input/$(POOL)/private/responses.csv
SITE = ~/code/jrd.spinodal.org/jorodo.github.io/bowl_pool

all: site
	cp -r srv/* $(SITE)/

site:
	$(PY) main.py

past:
	$(PY) main.py --all

test:
	$(PY) main.py -d srv/test

test-site: test
	cp -r srv/test/* $(SITE)/test/

check:
	$(PY) tests/run_tests.py

fetch:
	$(PY) util/fetch_espn.py $(SEASONDIR)

form:
	$(PY) util/make_form.py input/$(POOL)

forms:
	for p in $(POOLS); do $(PY) util/make_form.py input/$$p || exit 1; done

sheets:
	for p in $(POOLS); do $(PY) util/make_sheet.py input/$$p || exit 1; done

picks:
	$(PY) util/parse_form.py input/$(POOL) $(RESPONSES)

results:
	$(PY) util/update_results.py $(SEASONDIR)

# Only the preview output: srv/ holds every past season's published pages.
clean:
	rm -rf srv/test

.PHONY: all site past test test-site check fetch form forms sheets picks results clean
