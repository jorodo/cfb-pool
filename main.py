#!/usr/bin/env python3
"""
Score the active bowl pools and write the site: reStructuredText (.txt) plus
HTML for every page, CSV downloads, and plots.

    uv run python main.py              # active pools -> srv/
    uv run python main.py -d srv/test  # -> srv/test/
    uv run python main.py --all        # every pool, completed seasons too

A pool marked `unlisted = true` in its season.toml is built like any other
but left off the front page, and its pages ask search engines not to index
them. Anyone with the link can still open it.
"""

import argparse
import datetime
import os
import sys
from pathlib import Path

from docutils.core import publish_file

import bowl_pool

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'util'))
from common import games_dir, load_season  # noqa: E402
CSS = ROOT / 'bowlpool.css'

# Every pool, oldest first; the front page lists them newest first (except
# unlisted ones). Completed pools are only rebuilt with --all. This season's
# pools share input/2026-2027/ (games, results, bonus answers).
BOWL_POOLS = ['2014-2015', '2015-2016', '2016-2017', '2017-2018', '2021-2022',
              '2022-2023', '2022-2023_Bonus', '2023-2024', '2025-2026_Non-CFP',
              '2025-2026_CFP', '2025-2026',
              '2026-2027_Family', '2026-2027_Dow', '2026-2027_Friends']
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


def write_pool_index(B, name, settings, output_dir, final=False):
    """The pool's landing page: status, pot, links, and the plots inline."""
    path = Path(output_dir) / 'index.txt'
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('**%s**\n\n' % settings.get('title', '%s Bowl Pool' % name))
        if final:
            f.write('| *Final standings*\n')
        else:
            f.write('| *Last updated:  %s*\n'
                    % datetime.datetime.today().strftime('%Y-%m-%d %H:%M:%S'))
            f.write('| *Last bowl scored:  %s*\n' % B.lastBowlScored())
            f.write('| *Games scored:  %d of %d*\n' % (B._nResults, B._nBowls))
        fee, shares = settings.get('entry_fee'), settings.get('payouts')
        if fee and shares:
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
        if PERFORM_ANALYSIS and B._nResults:
            for title, png in [('Points trajectories', 'pointsTrajectories.png'),
                               ('Rankings trajectories', 'rankingsTrajectories.png'),
                               ('Score distribution', 'scoresHistogram.png')]:
                f.write('%s\n%s\n\n.. image:: %s\n   :alt: %s\n   :target: %s\n\n'
                        % (title, '~' * len(title), png, title, png))
    return path


def write_preview(input_dir, name, settings, output_dir):
    """Before picks are in: the season's games, spreads, and points."""
    import csv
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
    print('%-18s no picks yet; wrote the games preview -> %s' % (name, output_dir))


def run_pool(name, srvdir, verbose, input_root=ROOT / 'input'):
    input_dir = Path(input_root) / name
    if not input_dir.is_dir():
        sys.exit('error: could not find input directory, %s' % input_dir)
    output_dir = Path(srvdir) / name
    output_dir.mkdir(parents=True, exist_ok=True)

    settings = load_season(input_dir)
    if not (input_dir / 'bowlPickStrings.csv').exists() and \
            not (input_dir / 'bowlPicks.csv').exists():
        write_preview(input_dir, name, settings, output_dir)
        return
    shared = games_dir(input_dir)  # a pool scores against its season's games
    B = bowl_pool.BowlPool(str(input_dir), str(output_dir), [],
                           bowlResultsFileName=str(shared / 'bowlResults.csv'),
                           bonusResultsFileName=str(shared / 'bonusResults.csv'),
                           dogScoreFileName=str(shared / 'dogScoreBonus.csv'))
    B._final = name in COMPLETED_POOLS
    wanted = settings.get('highlight', HIGHLIGHTS)
    highlights = [t for t in wanted if t in B._teamList]
    B._highlightList = highlights

    B.computeResults()
    B.writeScoreTotals(entryFee=settings.get('entry_fee'),
                       payoutShares=settings.get('payouts'))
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
    if verbose:
        for team in highlights:
            B.printPicks(team)
    B.checkSTBowls()

    write_pool_index(B, name, settings, output_dir, final=B._final)
    for txt in [output_dir / 'index.txt', output_dir / 'rankings.txt',
                output_dir / 'results.txt', output_dir / 'picks.txt',
                *sorted((output_dir / 'entrants').glob('*.txt'))]:
        rst_to_html(txt, noindex=settings.get('unlisted', False))
    print('%-18s %3d entries, %2d of %d games scored -> %s'
          % (name, B._nTeams, B._nResults, B._nBowls, output_dir))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-d', dest='srvdir', default='srv', help='output directory (default srv)')
    ap.add_argument('-p', '--pool', action='append',
                    help='run only this pool (repeatable); default: all active pools')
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
        run_pool(name, srvdir, args.verbose, args.input_root)


if __name__ == '__main__':
    main()
