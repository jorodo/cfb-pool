#!/usr/bin/env python3
"""
Score the active bowl pools and write the site: reStructuredText (.txt) plus
HTML for every page, CSV downloads, and plots.

    uv run python main.py              # active pools -> srv/
    uv run python main.py -d srv/test  # -> srv/test/
    uv run python main.py --all        # every pool, completed seasons too

From 2026-27 a season can hold several pools, and a pool several prizes:

    srv/2026-2027/                     the season: links to its pools
    srv/2026-2027/family/              the pool: its prizes and their leaders
    srv/2026-2027/family/bowls/        one prize's standings, results, picks, plots
    srv/2026-2027/family/cfp/
    srv/2026-2027/family/combined/

Each prize scores a subset of the season's games (see [[prize]] in the
season's season.toml), so its pages are built from filtered copies of the
pool's input files.

A pool marked `unlisted = true` in its season.toml is built like any other
but left off the front page, and its pages ask search engines not to index
them. Anyone with the link can still open it.
"""

import argparse
import csv
import datetime
import shutil
import sys
import tempfile
from pathlib import Path

from docutils.core import publish_file

import bowl_pool

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'util'))
from common import (games_dir, load_season, prize_game_ids, prize_has_bonus,  # noqa: E402
                    read_games, read_tiebreak_answers, resolve_after_game, season_pools)
CSS = ROOT / 'bowlpool.css'

# Every pool or season, oldest first; the front page lists them newest first
# (except unlisted ones). Completed ones are only rebuilt with --all.
# 2026-2027 is a season with pools (input/2026-2027/family/, .../delinquents/).
BOWL_POOLS = ['2014-2015', '2015-2016', '2016-2017', '2017-2018', '2021-2022',
              '2022-2023', '2022-2023_Bonus', '2023-2024', '2025-2026_Non-CFP',
              '2025-2026_CFP', '2025-2026', '2026-2027']
COMPLETED_POOLS = ['2014-2015', '2015-2016', '2016-2017', '2017-2018', '2021-2022',
                   '2022-2023', '2022-2023_Bonus', '2023-2024', '2025-2026_Non-CFP',
                   '2025-2026_CFP', '2025-2026']

# Names to bold and plot for pools whose season.toml has no `highlight` list.
HIGHLIGHTS = ["Vibe-free since '73", "Sherrone Moore's Bad Day",
              'Battered Austin Syndrome', 'Down', 'The New Mendoza Line']

NBINS = 20
PERFORM_ANALYSIS = True

NOINDEX = '<meta name="robots" content="noindex, nofollow" />\n'


def rst_to_html(txt_path, noindex=False):
    """Render one .txt page to .html with the phone-friendly stylesheet."""
    txt_path = Path(txt_path)
    html_path = txt_path.with_suffix('.html')
    publish_file(source_path=str(txt_path),
                 destination_path=str(html_path),
                 writer_name='html5',
                 settings_overrides={
                     'stylesheet_path': 'minimal.css,plain.css,%s' % CSS,
                     'embed_stylesheet': True,
                     'input_encoding': 'utf-8',
                     'output_encoding': 'utf-8',
                     'report_level': 3,      # show errors only, not info/warnings
                     'traceback': True,
                 })
    if noindex:
        html = html_path.read_text(encoding='utf-8')
        html_path.write_text(html.replace('<head>\n', '<head>\n' + NOINDEX, 1),
                             encoding='utf-8', newline='')


def stamp():
    return datetime.datetime.today().strftime('%Y-%m-%d %H:%M:%S')


def write_pool_index(B, title, settings, output_dir, final=False, shares=None):
    """The landing page of a pool (or of one prize): status, pot, links, plots."""
    path = Path(output_dir) / 'index.txt'
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('**%s**\n\n' % title)
        if final:
            f.write('| *Final standings*\n')
        else:
            f.write('| *Last updated:  %s*\n' % stamp())
            f.write('| *Last bowl scored:  %s*\n' % B.lastBowlScored())
            f.write('| *Games scored:  %d of %d*\n' % (B._nResults, B._nBowls))
        fee = settings.get('entry_fee')
        shares = shares if shares is not None else settings.get('payouts')
        if fee and shares and len(shares) == 1:
            pot, _ = B.computePayouts(fee, shares)
            f.write('| *Prize:  %s (%d%% of the %s pot)*\n' % (
                bowl_pool._money(pot * shares[0]), round(100 * shares[0]),
                bowl_pool._money(pot)))
        elif fee and shares:
            pot, _ = B.computePayouts(fee, shares)
            f.write('| *Pot:  %s (%d entries × $%s) · paid %s*\n' % (
                bowl_pool._money(pot), B._nTeams, fee,
                ' / '.join('%d%%' % round(100 * x) for x in shares)))
        f.write('\n')
        f.write('- `Rankings <rankings.html>`_ (`csv <rankings.csv>`__)'
                ' — tap a name to see that entry\'s picks\n')
        f.write('- `Results <results.html>`_ (`csv <results.csv>`__)\n')
        f.write('- `Picks <picks.html>`_ (`csv <picks.csv>`__)\n')
        f.write('\n')
        if PERFORM_ANALYSIS:
            for name, png in [('Points trajectories', 'pointsTrajectories.png'),
                              ('Rankings trajectories', 'rankingsTrajectories.png'),
                              ('Score distribution', 'scoresHistogram.png')]:
                f.write('%s\n%s\n\n.. image:: %s\n   :alt: %s\n   :target: %s\n\n'
                        % (name, '~' * len(name), png, name, png))
    return path


def write_preview(input_dir, name, settings, output_dir):
    """Before picks are in: the season's games, spreads, and points."""
    path = Path(output_dir) / 'index.txt'
    with open(games_dir(input_dir) / 'bowlResults.csv', encoding='utf-8-sig', newline='') as f:
        games = [r for r in csv.reader(f) if r]
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('**%s**\n\n' % settings.get('title', '%s Bowl Pool' % name))
        if settings.get('picks_due'):
            f.write('| *Picks due:  %s*\n' % settings['picks_due'])
        f.write('| *%d games; the standings appear here once picks are in.*\n\n' % len(games))
        f.write('.. csv-table::\n   :header: "#", "Game", "Kickoff (ET)", "Favorite", '
                '"Spread", "Underdog", "Pts"\n   :class: wide\n\n')
        for g in games:
            kickoff = g[7] if len(g) > 7 else ''
            f.write('   %s\n' % ', '.join(bowl_pool._q(x) for x in
                                         (g[0], g[1], kickoff, g[3], g[2], g[4], g[5])))
    rst_to_html(path, noindex=settings.get('unlisted', False))
    print('%-24s no picks yet; wrote the games preview -> %s' % (name, output_dir))


def score(input_dir, output_dir, name, title, settings, files=None, final=False,
          shares=None, tiebreak=None, keep_ids=False, verbose=False):
    """Score one set of input files and write its pages. Returns the BowlPool."""
    output_dir.mkdir(parents=True, exist_ok=True)
    B = bowl_pool.BowlPool(str(input_dir), str(output_dir), [], **(files or {}))
    B._final = final
    B._keepIds = keep_ids
    B._tiebreak = tiebreak
    wanted = settings.get('highlight', HIGHLIGHTS)
    highlights = [t for t in wanted if t in B._teamList]
    B._highlightList = highlights
    shares = shares if shares is not None else settings.get('payouts')

    B.computeResults()
    B.writeScoreTotals(entryFee=settings.get('entry_fee'), payoutShares=shares)
    B.writeScoreTotalsCSVFile()
    B.writePicksTable()
    B.writePicksCSVFile()
    B.writeResultsTable()
    B.writeResultsCSVFile()
    B.writeEntrantPages()
    if PERFORM_ANALYSIS and B._nResults:
        B.plotScoresHistogram(NBINS)
        # Plot the highlighted entries, or the current top 10 if none are set.
        B.plotTrajectories(highlights or [t for t, _ in B._sortedScoresList[:10]])
    elif PERFORM_ANALYSIS:
        B.plotPlaceholders()
    if verbose:
        for team in highlights:
            B.printPicks(team)
    if B._stbArray.any():   # the CFP prize has no sure things to check
        B.checkSTBowls()

    write_pool_index(B, title, settings, output_dir, final=final, shares=shares)
    for txt in [output_dir / 'index.txt', output_dir / 'rankings.txt',
                output_dir / 'results.txt', output_dir / 'picks.txt',
                *sorted((output_dir / 'entrants').glob('*.txt'))]:
        rst_to_html(txt, noindex=settings.get('unlisted', False))
    print('%-24s %3d entries, %2d of %d games scored -> %s'
          % (name, B._nTeams, B._nResults, B._nBowls, output_dir))
    return B


def _rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return [r for r in csv.reader(f)]


def _write(path, rows):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        csv.writer(f, lineterminator='\n').writerows(rows)


def derive_prize_inputs(pool_dir, shared, settings, prize, out):
    """Write the pool's input files filtered to one prize's games and bonus
    questions into `out`, in the layout BowlPool reads."""
    games = read_games(shared / 'bowlResults.csv')
    ids = prize_game_ids(games, prize)
    keep = [k for k, g in enumerate(games) if g['id'] in ids]
    pos = {gid: n + 1 for n, gid in enumerate(ids)}   # season game id -> row in the subset
    _write(out / 'bowlResults.csv',
           [[g[c] for c in ('id', 'bowl', 'spread', 'fav', 'dog', 'points', 'favWon')]
            for k, g in enumerate(games) if k in keep])
    for name in ('bowlPickStrings.csv', 'bowlPicks.csv', 'bowlPicksSureThing.csv'):
        if (pool_dir / name).exists():
            rows = [r for r in _rows(pool_dir / name) if any(c.strip() for c in r)]
            _write(out / name, [rows[0]] + [rows[1 + k] for k in keep])
    bonus = settings.get('bonus', [])
    wanted = [k for k, b in enumerate(bonus) if prize_has_bonus(prize, b)]
    results = [r for r in _rows(shared / 'bonusResults.csv') if r and r[0].strip()]
    picks = [r for r in _rows(pool_dir / 'bonusPicks.csv') if r]
    ok_ids = {bonus[k]['id'] for k in wanted}
    sub_results, sub_picks = [], [picks[0]]
    for k, r in enumerate(results):
        if r[0].strip() in ok_ids:
            after = resolve_after_game(games, r[4].strip()) if len(r) > 4 else max(ids)
            r = r[:4] + [pos.get(after, len(ids))]
            sub_results.append(r)
            sub_picks.append(picks[1 + k])
    _write(out / 'bonusResults.csv', sub_results)
    _write(out / 'bonusPicks.csv', sub_picks)
    shutil.copy(shared / 'dogScoreBonus.csv', out / 'dogScoreBonus.csv')


def tiebreak_for(pool_dir, shared, settings, prize):
    """(question, answer, {entry: guess}) for a prize's tiebreaker, or None."""
    tid = prize.get('tiebreaker')
    tbs = settings.get('tiebreaker', [])
    if not tid or not (pool_dir / 'tiebreakPicks.csv').exists():
        return None
    k = next(n for n, t in enumerate(tbs) if t['id'] == tid)
    rows = [r for r in _rows(pool_dir / 'tiebreakPicks.csv') if r]
    names, guesses = rows[0], rows[1 + k]
    guess = {n: float(g) for n, g in zip(names, guesses) if g.strip()}
    return tbs[k]['question'], read_tiebreak_answers(shared).get(tid), guess


def run_pool(name, srvdir, verbose, input_root=ROOT / 'input', final=False):
    """Score one pool. Returns [(prize title, folder, BowlPool)] for the index pages."""
    input_dir = Path(input_root) / name
    if not input_dir.is_dir():
        sys.exit('error: could not find input directory, %s' % input_dir)
    output_dir = Path(srvdir) / name
    output_dir.mkdir(parents=True, exist_ok=True)

    settings = load_season(input_dir)
    title = settings.get('title', '%s Bowl Pool' % name)
    if not (input_dir / 'bowlPickStrings.csv').exists() and \
            not (input_dir / 'bowlPicks.csv').exists():
        write_preview(input_dir, name, settings, output_dir)
        return []
    shared = games_dir(input_dir)  # a pool scores against its season's games
    if not settings.get('prize'):
        B = score(input_dir, output_dir, name, title, settings, final=final, verbose=verbose,
                  files={'bowlResultsFileName': str(shared / 'bowlResults.csv'),
                         'bonusResultsFileName': str(shared / 'bonusResults.csv'),
                         'dogScoreFileName': str(shared / 'dogScoreBonus.csv')})
        return [(title, '.', B)]

    out = []
    payouts = settings.get('payouts') or {}
    for prize in settings['prize']:
        with tempfile.TemporaryDirectory() as tmp:
            derive_prize_inputs(input_dir, shared, settings, prize, Path(tmp))
            share = payouts.get(prize['id']) if isinstance(payouts, dict) else None
            B = score(Path(tmp), output_dir / prize['id'], '%s/%s' % (name, prize['id']),
                      '%s: %s' % (title, prize['title']), settings, final=final,
                      shares=[share] if share else [],
                      tiebreak=tiebreak_for(input_dir, shared, settings, prize),
                      keep_ids=True, verbose=verbose)
        out.append((prize['title'], prize['id'], B))
    write_prize_index(title, settings, output_dir, out, final)
    return out


def leaders(B):
    """'Name (42.5)' for the entries ranked first, or '' before any game is final."""
    if not B._nResults:
        return ''
    top = [t for t, _ in B._sortedScoresList if B._rankingsList[B._getTeamIndex(t)] == 1]
    pts = bowl_pool._fmtPts(B._sortedScoresList[0][1])
    return ', '.join(top) + ' (%s)' % pts


def write_prize_index(title, settings, output_dir, prizes, final):
    """A pool's page: one link per prize, with what it counts and who leads."""
    path = Path(output_dir) / 'index.txt'
    B0 = prizes[0][2]
    fee, payouts = settings.get('entry_fee'), settings.get('payouts') or {}
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('**%s**\n\n' % title)
        f.write('| *%s*\n' % ('Final standings' if final else 'Last updated:  %s' % stamp()))
        f.write('| *%d entries*\n' % B0._nTeams)
        if fee and isinstance(payouts, dict):
            pot = fee * B0._nTeams
            f.write('| *Pot:  %s (%d entries × $%s) · %s*\n' % (
                bowl_pool._money(pot), B0._nTeams, fee, ' · '.join(
                    '%s %d%%' % (p['title'], round(100 * payouts.get(p['id'], 0)))
                    for p in settings['prize'])))
        f.write('\n.. csv-table::\n   :header: "Prize", "Counts", "Games scored", "Leader"\n'
                '   :class: rankings\n\n')
        for (ptitle, folder, B), prize in zip(prizes, settings['prize']):
            counts = {'BOWL': 'Non-playoff bowls, sure things, bowl bonus questions',
                      'CFP': 'Playoff games, CFP bonus questions',
                      'ALL': 'Everything'}[prize.get('games', 'ALL')]
            f.write('   %s\n' % ', '.join(bowl_pool._q(x) for x in (
                '`%s <%s/index.html>`__' % (ptitle, folder), counts,
                '%d of %d' % (B._nResults, B._nBowls), bowl_pool._rstEscape(leaders(B)))))
    rst_to_html(path, noindex=settings.get('unlisted', False))


def run_season(name, srvdir, verbose, input_root, final):
    """A season with pools: score each pool, then write the season's page."""
    season_dir = Path(input_root) / name
    settings = load_season(season_dir)
    pools = season_pools(season_dir)
    rows = []
    for pool in pools:
        prizes = run_pool('%s/%s' % (name, pool.name), srvdir, verbose, input_root, final)
        pset = load_season(pool)
        if pset.get('unlisted'):
            continue
        rows.append((pset.get('title', pool.name), pool.name, prizes))
    out = Path(srvdir) / name
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'index.txt'
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('**%s**\n\n' % settings.get('title', name))
        if not final:
            f.write('| *Last updated:  %s*\n\n' % stamp())
        for title, folder, prizes in rows:
            f.write('- `%s <%s/index.html>`__\n' % (bowl_pool._rstEscape(title), folder))
            for ptitle, sub, B in prizes:
                if sub == '.':
                    continue
                lead = leaders(B)
                f.write('\n  - `%s <%s/%s/index.html>`__%s\n'
                        % (ptitle, folder, sub,
                           (' — leader: %s' % bowl_pool._rstEscape(lead)) if lead else ''))
            f.write('\n')
    rst_to_html(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-d', dest='srvdir', default='srv', help='output directory (default srv)')
    ap.add_argument('-p', '--pool', action='append',
                    help='run only this pool or season (repeatable), e.g. 2026-2027 or '
                         '2026-2027/family; default: all active pools')
    ap.add_argument('--all', action='store_true',
                    help='rebuild every pool, completed seasons included')
    ap.add_argument('-i', dest='input_root', default=str(ROOT / 'input'),
                    help='directory holding the season input folders (default input/)')
    ap.add_argument('-v', '--verbose', action='store_true',
                    help='print the highlighted entries\' picks')
    args = ap.parse_args()

    srvdir = Path(args.srvdir)
    srvdir.mkdir(parents=True, exist_ok=True)
    index = srvdir / 'index.txt'
    with open(index, 'w', encoding='utf-8', newline='') as f:
        f.write('**Bowl Pools**\n\n')
        for name in reversed(BOWL_POOLS):  # newest first
            if load_season(Path(args.input_root) / name).get('unlisted'):
                continue
            f.write('- `%s <%s/>`_\n' % (name, name))
        f.write('\n')
    rst_to_html(index)

    active = [p for p in BOWL_POOLS if p not in COMPLETED_POOLS]
    for name in args.pool or (BOWL_POOLS if args.all else active):
        final = name.split('/')[0] in COMPLETED_POOLS
        if season_pools(Path(args.input_root) / name):
            run_season(name, srvdir, args.verbose, args.input_root, final)
        else:
            run_pool(name, srvdir, args.verbose, args.input_root, final)


if __name__ == '__main__':
    main()
