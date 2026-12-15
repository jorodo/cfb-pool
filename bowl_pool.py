#!/usr/bin/env python3

import os
import sys
import numpy as np
import csv
import datetime
from operator import itemgetter
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt


def _readText(path):
    """Read a UTF-8 input file (BOM tolerated, CRLF normalized).

    A few early seasons were saved from Excel as Windows-1252; read those as is.
    """
    try:
        with open(path, encoding='utf-8-sig') as f:
            return f.read()
    except UnicodeDecodeError:
        with open(path, encoding='cp1252') as f:
            return f.read()


def _readRows(path, header=False):
    """Read a CSV file into lists of stripped cells, skipping blank rows."""
    rows = []
    for row in csv.reader(_readText(path).splitlines()):
        if any(c.strip() for c in row) or (header and not rows):
            rows.append([c.strip() for c in row])
    return rows


def _q(text):
    """Quote a cell for an RST csv-table."""
    return '"%s"'%str(text).replace('"', '""')


def _csvq(text):
    """Quote a cell for a plain CSV file only when needed."""
    text = str(text)
    return '"%s"'%text.replace('"', '""') if any(c in text for c in ',"\n') else text


def _rstEscape(text):
    """Backslash-escape characters that RST would read as inline markup."""
    for c in '\\`*_|<>[]':
        text = text.replace(c, '\\' + c)
    return text


def _norm(answer):
    """Normalize a bonus answer for comparison ('Yes ' == 'YES').

    A lone 'T' (true) counts as 'Y': a few 2014-15 entrants answered the
    Y/N questions that way, and the published scores accepted it.
    """
    a = ' '.join(str(answer).split()).casefold()
    return 'y' if a == 't' else a


def _slug(name, taken):
    base = ''.join(c if c.isalnum() else '-' for c in name.lower()).strip('-') or 'entry'
    while '--' in base:
        base = base.replace('--', '-')
    slug, n = base, 2
    while slug in taken:
        slug, n = '%s-%d'%(base, n), n + 1
    taken.add(slug)
    return slug


def _fmtPts(x):
    """42.0 -> '42', 40.5 -> '40.5'."""
    x = float(x)
    return '%d'%x if x == int(x) else '%g'%x


def _money(x):
    return '$%d'%round(x) if abs(x - round(x)) < 0.005 else '$%.2f'%x


def _isPlaceholder(team):
    """True for not-yet-known CFP teams such as 'BYU/Indiana' or 'Peach winner'."""
    t = team.strip().lower()
    return '/' in t or 'winner' in t or t in ('', 'tbd')


def _openOut(path):
    """Open an output file as UTF-8 with LF line endings on every platform."""
    return open(path, 'w', encoding='utf-8', newline='')


class BowlPool():
    """
    Base class for organizing the Bowl Pool info and results.

    """

    def __init__(self, input_dir, output_dir, highlightList=[],
                 bowlResultsFileName='bowlResults.csv',
                 bowlPicksFileName='bowlPicks.csv',
                 bowlPickStringsFileName='bowlPickStrings.csv',
                 STPicksFileName='bowlPicksSureThing.csv',
                 bonusResultsFileName='bonusResults.csv',
                 bonusPicksFileName='bonusPicks.csv',
                 dogScoreFileName='dogScoreBonus.csv'):
        """Initialize the bowl pool object.

        """
        self._input_dir = input_dir
        self._output_dir = output_dir
        self._bowlResultsFileName = os.path.join(input_dir,bowlResultsFileName)
        self._bowlPicksFileName = os.path.join(input_dir,bowlPicksFileName)
        self._bowlPickStringsFileName = os.path.join(input_dir,bowlPickStringsFileName)
        self._STPicksFileName = os.path.join(input_dir,STPicksFileName)
        self._bonusResultsFileName = os.path.join(input_dir,bonusResultsFileName)
        self._bonusPicksFileName = os.path.join(input_dir,bonusPicksFileName)
        self._dogScoreFileName = os.path.join(input_dir,dogScoreFileName)
        self._highlightList = highlightList
        self._final = False   # completed season: say so instead of a rebuild timestamp
        self._keepIds = False  # number games by column 1 of bowlResults.csv, not 1..n
        self._idList = []
        # Tiebreaker: (question, answer or None, {entry: guess}). Among entries
        # tied on points, the guess closest to the answer ranks first.
        self._tiebreak = None
        self._nBowls = None
        self._nBonus = None
        self._nTeams = None
        self._nResults = 0
        self._nBonusResults = 0
        self._teamList = []
        self._favPointsList = []
        self._favList = []
        self._dogList = []
        self._bowlList = []
        self._spreadList = []
        self._bonusList = []
        self._bonusBowlList = []
        self._bonusPointsList = []
        self._bonusIDList = []
        self._resultsList = []
        self._resultsIdxs = []
        self._rankingsList = []
        self._resultsVector = None
        self._bonusResultsList = []
        self._bonusResultsIdxs = []
        self._resultsArray = None
        self._picksArray = None
        self._pickStringsDict = None
        self._bonusPicksArray = None
        self._dogScoreArray = None
        self._favWinsArray = None
        self._dogWinsArray = None
        self._winsArray = None
        self._validPicksArray = None
        self._stbArray = None
        self._favPointsArray = None
        self._dogPointsArray = None
        self._pointsArray = None
        self._scoreArray = None
        self._bonusScoreArray = None
        self._scoreTotals = None
        self._sortedScoresList = []
        self._parseResultsFile()
        self._parseBonusFile()
        self._parsePicksFiles()
        self._parseSTPicksFile()
        self._parseBonusPicksFile()
        self._parseDogScoreFile()
        taken = set()
        self._slugs = {t: _slug(t, taken) for t in self._teamList}

    # ---- file parsing -------------------------------------------------

    def _parseResultsFile(self):
        """Load the bowl info and results (columns 1-7; extras are ignored)."""
        for i, line_data in enumerate(_readRows(self._bowlResultsFileName)):
            self._idList.append(line_data[0])
            self._bowlList.append(line_data[1])
            self._spreadList.append(float(line_data[2]))
            self._favList.append(line_data[3])
            self._dogList.append(line_data[4])
            self._favPointsList.append(float(line_data[5]))
            favWon = line_data[6]
            self._resultsList.append(int(favWon))
            if float(favWon) >= 0:
                self._nResults += 1
                self._resultsIdxs.append(i)
        self._nBowls = len(self._bowlList)
        self._resultsVector = np.array(self._resultsList, dtype=float)

    def _parsePicksFiles(self):
        """
        Load the picks. bowlPickStrings.csv (team names) is the source of
        truth: the fav/dog 0/1 pick is derived from it against the current
        fav/dog in bowlResults.csv, so bracket picks made before a CFP
        matchup was known score correctly once the teams are filled in.
        Seasons without a strings file fall back to the 0/1 bowlPicks.csv.
        """
        if os.path.exists(self._bowlPickStringsFileName):
            rows = _readRows(self._bowlPickStringsFileName, header=True)
            self._teamList = [t for t in rows[0] if t != '']
            self._nTeams = len(self._teamList)
            self._pickStringsDict = {t: [] for t in self._teamList}
            self._picksArray = np.zeros((self._nBowls, self._nTeams))
            for i, line_data in enumerate(rows[1:]):
                for j, pick in enumerate(line_data[:self._nTeams]):
                    self._pickStringsDict[self._teamList[j]].append(pick)
                    self._picksArray[i, j] = 1. if pick == self._favList[i] else 0.
        else:
            rows = _readRows(self._bowlPicksFileName, header=True)
            self._teamList = [t for t in rows[0] if t != '']
            self._nTeams = len(self._teamList)
            self._pickStringsDict = {t: [] for t in self._teamList}
            self._picksArray = np.zeros((self._nBowls, self._nTeams))
            for i, line_data in enumerate(rows[1:]):
                for j, pick in enumerate(line_data[:self._nTeams]):
                    self._picksArray[i, j] = float(pick)
                    name = self._favList[i] if float(pick) else self._dogList[i]
                    self._pickStringsDict[self._teamList[j]].append(name)

    def _parseSTPicksFile(self):
        self._stbArray = np.zeros((self._nBowls, self._nTeams))
        rows = _readRows(self._STPicksFileName, header=True)
        for i, line_data in enumerate(rows[1:]):
            for j, pick in enumerate(line_data[:self._nTeams]):
                self._stbArray[i,j] = float(pick)

    def _parseBonusFile(self):
        """Load the bonus questions and results."""
        rows = _readRows(self._bonusResultsFileName)
        self._nBonus = len(rows)
        for i, line_data in enumerate(rows):
            self._bonusIDList.append(line_data[0])
            self._bonusList.append(line_data[1])
            self._bonusPointsList.append(float(line_data[2]))
            bonusResult = line_data[3].strip()
            self._bonusResultsList.append(bonusResult)
            # bonusBowlList identifies the bowl game at which to apply the
            # particular bonus result (used in make trajectories). 2014-15
            # has no such column; count those answers after the last game.
            after = int(line_data[4]) if len(line_data) > 4 and line_data[4] else self._nBowls
            self._bonusBowlList.append(after - 1)
            if bonusResult != 'None':
                self._nBonusResults += 1
                self._bonusResultsIdxs.append(i)

    def _parseBonusPicksFile(self):
        rows = _readRows(self._bonusPicksFileName, header=True)
        self._bonusPicksArray = [list(r[:self._nTeams]) for r in rows[1:]]

    def _parseDogScoreFile(self):
        lines = _readText(self._dogScoreFileName).strip().split('\n')
        self._dogScoreArray = np.zeros((len(lines),3))
        
        for i, line in enumerate(lines):
            line_data = line.split(',')
            for j, value in enumerate(line_data):
                self._dogScoreArray[i,j] = float(value)

    # ---- end file parsing ---------------------------------------------

    # ---- calculate results of bowl pool -------------------------------

    def computeResults(self):
        """
        Compute the scores for each team in each bowl and store the result
        in the score matrix.


        """
        self._loadArrays()
        self._scoreArray = self._winsArray*(self._pointsArray + self._stbArray)
        self._loadBonusScoreArray()
        self._scoreTotals = self._scoreArray[self._resultsIdxs].sum(axis=0)
        self._scoreTotals = self._scoreArray[self._resultsIdxs].sum(axis=0) \
            + self._bonusScoreArray[self._bonusResultsIdxs].sum(axis=0)
        self._rankTeams()

    def _loadArrays(self):
        """
        Load the arrays needed for computing the score total.

        """
        self._resultsArray = np.array([self._resultsVector,]*self._nTeams).transpose()
        self._favWinsArray = np.zeros(self._resultsArray.shape)
        self._dogWinsArray = np.zeros(self._resultsArray.shape)
        self._winsArray = np.zeros(self._resultsArray.shape)
        self._favPointsArray = np.zeros(self._resultsArray.shape)
        self._dogPointsArray = np.zeros(self._resultsArray.shape)
        self._pointsArray = np.zeros(self._resultsArray.shape)
        self._favPointsArray = np.array([np.array(self._favPointsList),]*self._nTeams).transpose()
        self._dogPointsList = [self._scoreBowl(i, (0,0), False) for i in range(self._nBowls)]
        self._dogPointsArray = np.array([np.array(self._dogPointsList),]*self._nTeams).transpose()
        self._pointsArray = self._resultsArray*self._favPointsArray \
                             + (1-self._resultsArray)*self._dogPointsArray
        self._favWinsArray = self._resultsArray * self._picksArray
        self._dogWinsArray = (1.-self._resultsArray)*(1.-self._picksArray)
        self._loadValidPicksArray()
        self._winsArray = (self._favWinsArray + self._dogWinsArray)*self._validPicksArray

    def _loadValidPicksArray(self):
        """
        Pick is valid if the team played in the bowl game.
        
        """
        self._validPicksArray = np.ones(self._resultsArray.shape)
        for i,bowlID in enumerate(self._bowlList):
            for j,teamName in enumerate(self._teamList):
                pick = self._pickStringsDict[teamName][i]
                fav = self._favList[i]
                dog = self._dogList[i]
                if pick not in [fav,dog]:
                    self._validPicksArray[i,j] = 0
        
    def _gameId(self, i):
        return self._idList[i] if self._keepIds else i + 1

    def _tiebreakDistance(self, teamName):
        """How far the entry's tiebreaker guess is from the answer (0 if unused)."""
        if not self._tiebreak or self._tiebreak[1] is None:
            return 0.
        guess = self._tiebreak[2].get(teamName)
        return abs(guess - self._tiebreak[1]) if guess is not None else float('inf')

    def _rankTeams(self):
        results_list = []
        for j in range(self._nTeams):
            teamName = self._teamList[j]
            results_list.append((teamName,self._scoreTotals[j]))

        self._sortedScoresList = sorted(results_list, key=itemgetter(1), reverse=True)
        if self._tiebreak and self._tiebreak[1] is not None:
            self._sortedScoresList.sort(key=lambda t: (-t[1], self._tiebreakDistance(t[0])))
        rank = 1
        pvsScore = 0.
        pvsDist = 0.
        self._rankingsList = [None for i in range(self._nTeams)]
        for i in range(self._nTeams):
            teamName = self._sortedScoresList[i][0]
            teamIndex = self._getTeamIndex(teamName)
            score = self._sortedScoresList[i][1]
            dist = self._tiebreakDistance(teamName)
            if i > 0:
                if score < pvsScore or dist > pvsDist: rank = i+1
            self._rankingsList[teamIndex] = rank
            pvsScore = score
            pvsDist = dist

    def _getTrajectories(self, pointsTrajectories, rankingsTrajectories):
        resultsIdxs = self._resultsIdxs
        for i,idx in enumerate(resultsIdxs):
            self._resultsIdxs = resultsIdxs[:i+1]
            self.computeResults()
            pointsTrajectories[i,:] = self._scoreTotals.copy()
            for j in range(self._nTeams):
                teamName = self._sortedScoresList[j][0]
                teamIndex = self._getTeamIndex(teamName)
                rank = self._rankingsList[teamIndex]
                rankingsTrajectories[i,teamIndex] = rank
        self._resultsIdxs = resultsIdxs
                
    def _scoreBowl(self, bowlID, pick, favWon=None):
        """
        Return the points won for the given bowl.  Scoring function
        just follows the rules of the bowl pool.


        """
        if favWon is None: favWon = self._resultsList[bowlID]
        dogWon = not favWon
        points = 0.
        if favWon < 0: return 0.

        # the pick is whether or not the favorite won, given by pick[0]
        if favWon and pick[0]==1:
            favPoints = self._favPointsList[bowlID]
            points += favPoints
            # sure thing bowl
            if pick[1]==1: points += 1.
        elif dogWon and pick[0]==0:
            dogPoints = self._getDogPoints(bowlID)
            points += dogPoints
            # sure thing bowl
            if pick[1]==1: points += 1.

        return points

    def _getDogPoints(self,bowlID):
        """
        Return the bonus points for guessing a dog right.

        """
        spread = self._spreadList[bowlID]
        favPoints = self._favPointsList[bowlID]
        dogPoints = None
        for i in range(len(self._dogScoreArray)):
            lowerBound = self._dogScoreArray[i,0]
            upperBound = self._dogScoreArray[i,1]
            bonusFactor = self._dogScoreArray[i,2]
            if spread >= lowerBound and spread < upperBound:
                dogPoints = bonusFactor*favPoints
                
        if dogPoints is None:
            sys.stderr.write('error: could not assign dogPoints')
            sys.exit()

        return dogPoints

    def _loadBonusScoreArray(self):
        self._bonusScoreArray = np.zeros((self._nBonus, self._nTeams))
        # for i in range(self._nBonus):
        for i in self._bonusResultsIdxs:
            if self._bonusBowlList[i] in self._resultsIdxs:
                for j in range(self._nTeams):
                    if _norm(self._bonusPicksArray[i][j]) == _norm(self._bonusResultsList[i]):
                        self._bonusScoreArray[i][j] = self._bonusPointsList[i]

        return

    # ---- end calculate results ---------------------------------------

    # ---- file I/O ----------------------------------------------------

    def writeScoreTotals(self, printScoreTotals=False, entryFee=None, payoutShares=None):
        """
        Write rankings.txt: a narrow table that reads well on a phone. Each
        entry links to its own picks page (see writeEntrantPages). With an
        entry fee and payout shares, show the pot and current prize money.

        """
        outfilename=os.path.join(self._output_dir, 'rankings.txt')
        fmt = "%Y-%m-%d %H:%M:%S"
        today = datetime.datetime.today()
        maxPts = self.computeMaxPossible()
        showPrize = bool(entryFee and payoutShares) and self._nResults > 0
        fout = _openOut(outfilename)
        if self._final:
            fout.write('| *Final standings*\n')
        else:
            fout.write('| *Last updated:  %s*\n'%today.strftime(fmt))
        fout.write('| *Last bowl scored:  %s*\n'%self.lastBowlScored())
        if entryFee and payoutShares and len(payoutShares) == 1:
            pot, _ = self.computePayouts(entryFee, payoutShares)
            fout.write('| *Prize:  %s (%d%% of the %s pot, %d entries × $%s)*\n'%(
                _money(pot*payoutShares[0]), round(100*payoutShares[0]), _money(pot),
                self._nTeams, entryFee))
        elif entryFee and payoutShares:
            pot, _ = self.computePayouts(entryFee, payoutShares)
            places = ' · '.join('%s %s'%(p, _money(pot*x)) for p, x in
                                zip(['1st', '2nd', '3rd', '4th', '5th'], payoutShares))
            fout.write('| *Pot:  %s (%d entries) · %s · ties split*\n'%(
                _money(pot), self._nTeams, places))
        fout.write('\n')
        showTB = bool(self._tiebreak)
        header = '"#", "Entry", "Pts", "Max"' + (', "TB"' if showTB else '') \
            + (', "Prize"' if showPrize else '')
        fout.write('.. csv-table::\n')
        fout.write('   :header: %s\n'%header)
        fout.write('   :class: rankings\n')
        fout.write('\n')
        if showPrize:
            _, prizes = self.computePayouts(entryFee, payoutShares)
        for i in range(self._nTeams):
            teamName = self._sortedScoresList[i][0]
            score = self._sortedScoresList[i][1]
            j = self._getTeamIndex(teamName)
            rank = self._rankingsList[j]
            if printScoreTotals: print('%s. %s %s'%(rank, teamName, score))
            link = '`%s <entrants/%s.html>`__'%(_rstEscape(teamName), self._slugs[teamName])
            if teamName in self._highlightList:
                rankCell, ptsCell = '**%s**'%rank, '**%s**'%_fmtPts(score)
            else:
                rankCell, ptsCell = str(rank), _fmtPts(score)
            row = [rankCell, link, ptsCell, _fmtPts(maxPts[j])]
            if showTB:
                guess = self._tiebreak[2].get(teamName)
                row.append(_fmtPts(guess) if guess is not None else '')
            if showPrize:
                row.append(_money(prizes[j]) if prizes[j] else '')
            fout.write('   %s\n'%', '.join(_q(x) for x in row))
        fout.write('\n')
        fout.write('*Max* is the most points an entry can still finish with.\n')
        if showTB:
            question, answer = self._tiebreak[0], self._tiebreak[1]
            fout.write('\n*TB* is the tiebreaker guess: %s. %s\n'%(
                _rstEscape(question),
                'Answer: %s; among entries tied on points, the closest guess ranks first.'
                %_fmtPts(answer) if answer is not None else
                'Among entries tied on points, the closest guess ranks first.'))
        fout.close()

    def writeScoreTotalsCSVFile(self):
        outfilename=os.path.join(self._output_dir, 'rankings.csv')
        fmt = "%Y-%m-%d %H:%M:%S"
        today = datetime.datetime.today()
        fout = _openOut(outfilename)
        # fout.write('| *Last updated:  %s %s*\n'%(today.strftime(fmt), ' CST'))
        fout.write('Last updated:  %s\n'%today.strftime(fmt))
        fout.write('Last bowl scored:  %s\n\n'%self.lastBowlScored())
        for i in range(self._nTeams):
            teamName = self._sortedScoresList[i][0]
            score = self._sortedScoresList[i][1]
            teamIndex = self._getTeamIndex(teamName)
            rank = self._rankingsList[teamIndex]
            fout.write('%s,%s,%s\n'%(rank, teamName, score))
        fout.close()

    def writePicksTable(self):
        outfilename=os.path.join(self._output_dir, 'picks.txt')
        emptyCell = ' '
        headerString = '"ID", "Bowl Name", "Favorite", "Underdog", "Spread"'
        for j in range(self._nTeams):
            headerString += ', %s'%_q(self._teamList[j])
        fout = _openOut(outfilename)
        fout.write('.. csv-table:: \n')
        fout.write('   :class: wide\n')
        fout.write('   :header: %s\n'%headerString)
        fout.write('\n')
        for i in range(self._nBowls):
            fout.write('   "%s", "%s", "%s", "%s", "%s"'%(self._gameId(i), self._bowlList[i],
                                                          self._favList[i],
                                                          self._dogList[i],
                                                          self._spreadList[i]))
            for j in range(self._nTeams):
                teamName = self._teamList[j]
                pick = self._pickStringsDict[teamName][i]
                fout.write(', %s'%_q(pick))
            fout.write('\n')

        for i in range(self._nBonus):
            fout.write('   "%s", "%s", "%s", "%s", "%s"'%(self._bonusIDList[i], self._bonusList[i],
                                                          emptyCell, emptyCell, emptyCell))
            for j in range(self._nTeams):
                fout.write(', %s'%_q(self._bonusPicksArray[i][j]))
            fout.write('\n')
            
        fout.write('\n')
        fout.write('\\* *Denotes sure thing bowl*\n')
        fout.write('\n')
        fout.close()

    def writePicksCSVFile(self):
        outfilename=os.path.join(self._output_dir, 'picks.csv')
        emptyCell = ' '
        headerString = '#,Bowl Name,Favorite,Underdog,Spread'
        picksMap = [self._pickStringsDict[t] for t in self._teamList]
        for j in range(self._nTeams):
            headerString += ',%s'%_csvq(self._teamList[j])
        fout = _openOut(outfilename)
        fout.write('%s\n'%headerString)
        fout.write('\n')
        for i in range(self._nBowls):
            fout.write('%s,%s,%s,%s,%s'%(self._gameId(i), self._bowlList[i],
                                         self._favList[i],
                                         self._dogList[i],
                                         self._spreadList[i]))
            for j in range(self._nTeams):
                if self._stbArray[i][j]:
                    pick = picksMap[j][i] + '*'
                else:
                    pick = picksMap[j][i]
                fout.write(',%s'%pick)
            fout.write('\n')

        for i in range(self._nBonus):
            fout.write('%s,%s,%s,%s,%s'%(self._bonusIDList[i], self._bonusList[i],
                                         emptyCell, emptyCell, emptyCell))
            for j in range(self._nTeams):
                fout.write(',%s'%self._bonusPicksArray[i][j])
            fout.write('\n')
            
        fout.write('\n')
        fout.close()

    def writeResultsTable(self):
        outfilename=os.path.join(self._output_dir, 'results.txt')
        emptyCell = ' '
        headerString = '"ID", "Bowl Name", "Favorite", "Underdog", "Spread"'
        for j in range(self._nTeams):
            headerString += ', %s'%_q(self._teamList[j])
        fout = _openOut(outfilename)
        fout.write('.. csv-table:: \n')
        fout.write('   :class: wide\n')
        fout.write('   :header: %s\n'%headerString)
        fout.write('\n')
        # for i in range(self._nResults):
        for i in self._resultsIdxs:
            fout.write('   "%s", "%s", "%s", "%s", "%s"'%(self._gameId(i), self._bowlList[i],
                                                          self._favList[i],
                                                          self._dogList[i],
                                                          self._spreadList[i]))
            for j in range(self._nTeams):
                if self._stbArray[i][j] and (self._scoreArray[i][j] > 0):
                    fout.write(', "%s\\ :sup:`*`"'%self._scoreArray[i][j])
                else:
                    fout.write(', "%s"'%self._scoreArray[i][j])
            fout.write('\n')

        # for i in range(self._nBonus):
        for i in self._bonusResultsIdxs:
            fout.write('   "%s", "%s", "%s", "%s", "%s"'%(self._bonusIDList[i], self._bonusList[i],
                                                          emptyCell, emptyCell, emptyCell))
            for j in range(self._nTeams):
                fout.write(', "%s"'%self._bonusScoreArray[i][j])
            fout.write('\n')
            
        fout.write('   "%s", "%s", "%s", "%s", "%s"'%('**Totals**', emptyCell,
                                                      emptyCell,
                                                      emptyCell,
                                                      emptyCell))
        for j in range(self._nTeams):
            fout.write(', "**%s**"'%self._scoreTotals[j])
        fout.write('\n')
        
        fout.write('\n')
        fout.write('\\* *Includes sure thing bowl bonus point*\n')
        fout.write('\n')
        fout.close()

    def writeResultsCSVFile(self):
        outfilename=os.path.join(self._output_dir, 'results.csv')
        emptyCell = ' '
        headerString = '#,Bowl Name,Favorite,Underdog,Spread'
        for j in range(self._nTeams):
            headerString += ',%s'%_csvq(self._teamList[j])
        fout = _openOut(outfilename)
        fout.write('%s\n'%headerString)
        # for i in range(self._nResults):
        for i in self._resultsIdxs:
            fout.write('%s,%s,%s,%s,%s'%(self._gameId(i), self._bowlList[i],
                                         self._favList[i],
                                         self._dogList[i],
                                         self._spreadList[i]))
            for j in range(self._nTeams):
                fout.write(',%s'%self._scoreArray[i][j])
            fout.write('\n')
    
        # for i in range(self._nBonus):
        for i in self._bonusResultsIdxs:
            fout.write('%s,%s,%s,%s,%s'%(self._bonusIDList[i], self._bonusList[i],
                                         emptyCell, emptyCell, emptyCell))
            for j in range(self._nTeams):
                fout.write(',%s'%self._bonusScoreArray[i][j])
            fout.write('\n')
            
        fout.write('%s,%s,%s,%s,%s'%('Totals', emptyCell,
                                     emptyCell,
                                     emptyCell,
                                     emptyCell))
        for j in range(self._nTeams):
            fout.write(',%s'%self._scoreTotals[j])
        fout.write('\n')
        
        fout.close()

    def computeMaxPossible(self):
        """
        Points each entry could still finish with if every live pick wins.
        A pick is dead once its team has lost a game, or when the game's
        teams are set and the pick is neither of them.

        """
        played = set(self._resultsIdxs)
        eliminated = set()
        for i in self._resultsIdxs:
            eliminated.add(self._dogList[i] if self._resultsList[i] == 1 else self._favList[i])
        maxPts = np.array(self._scoreTotals, dtype=float)
        for i in range(self._nBowls):
            if i in played:
                continue
            fav, dog = self._favList[i], self._dogList[i]
            settled = not (_isPlaceholder(fav) or _isPlaceholder(dog))
            for j, team in enumerate(self._teamList):
                pick = self._pickStringsDict[team][i]
                if pick in eliminated or (settled and pick not in (fav, dog)):
                    continue
                pts = self._dogPointsList[i] if pick == dog else self._favPointsList[i]
                maxPts[j] += pts + self._stbArray[i, j]
        for i in range(self._nBonus):
            if not (i in self._bonusResultsIdxs and self._bonusBowlList[i] in played):
                maxPts += self._bonusPointsList[i]
        return maxPts

    def computePayouts(self, entryFee, shares):
        """
        Return (pot, prizes): prizes[j] is entry j's current winnings. Tied
        entries split the combined shares of the places they occupy.

        """
        pot = entryFee*self._nTeams
        prizes = [0.]*self._nTeams
        order = [self._getTeamIndex(t) for t, _ in self._sortedScoresList]
        k = 0
        while k < len(order):
            rank = self._rankingsList[order[k]]
            group = [j for j in order if self._rankingsList[j] == rank]
            share = sum(shares[p] for p in range(k, k + len(group)) if p < len(shares))
            for j in group:
                prizes[j] = pot*share/len(group)
            k += len(group)
        return pot, prizes

    def writeEntrantPages(self):
        """
        Write entrants/<slug>.txt: one entry's picks as a 4-column list
        (game, pick, points), the view people want on a phone.

        """
        outdir = os.path.join(self._output_dir, 'entrants')
        os.makedirs(outdir, exist_ok=True)
        played = set(self._resultsIdxs)
        eliminated = set()
        for i in self._resultsIdxs:
            eliminated.add(self._dogList[i] if self._resultsList[i] == 1 else self._favList[i])
        maxPts = self.computeMaxPossible()
        for j, team in enumerate(self._teamList):
            fout = _openOut(os.path.join(outdir, self._slugs[team] + '.txt'))
            fout.write('**%s**\n\n'%_rstEscape(team))
            fout.write('| Rank %s of %d · %s pts · max %s\n'%(
                self._rankingsList[j], self._nTeams, _fmtPts(self._scoreTotals[j]),
                _fmtPts(maxPts[j])))
            fout.write('| `All rankings <../rankings.html>`__\n\n')
            fout.write('.. csv-table::\n')
            fout.write('   :header: "#", "Game", "Pick", "Pts"\n')
            fout.write('   :class: entrant\n\n')
            for i in range(self._nBowls):
                pick = self._pickStringsDict[team][i]
                if self._spreadList[i]:
                    game = '%s (%s −%s vs. %s)'%(self._bowlList[i], self._favList[i],
                                                _fmtPts(self._spreadList[i]), self._dogList[i])
                else:
                    game = '%s (%s vs. %s)'%(self._bowlList[i], self._favList[i], self._dogList[i])
                pickCell = pick + (' ★' if self._stbArray[i, j] else '')
                if i in played:
                    pts = self._scoreArray[i, j]
                    ptsCell = '✓ %s'%_fmtPts(pts) if pts > 0 else '✗'
                elif pick in eliminated:
                    ptsCell = 'out'
                else:
                    ptsCell = ''
                fout.write('   %s\n'%', '.join(_q(x) for x in (self._gameId(i), game, pickCell, ptsCell)))
            for i in range(self._nBonus):
                answer = self._bonusPicksArray[i][j]
                if i in self._bonusResultsIdxs and self._bonusBowlList[i] in played:
                    pts = self._bonusScoreArray[i][j]
                    ptsCell = '✓ %s'%_fmtPts(pts) if pts > 0 else '✗'
                else:
                    ptsCell = ''
                fout.write('   %s\n'%', '.join(_q(x) for x in (
                    self._bonusIDList[i], self._bonusList[i], answer, ptsCell)))
            fout.write('\n★ sure thing (+1 if it wins) · ✓ points won · ✗ missed · '
                       '*out*: team already eliminated\n')
            fout.close()

    # ---- end file I/O ------------------------------------------------

    # ---- utilities ---------------------------------------------------
    
    def lastBowlScored(self):
        """'Bowl (fav vs. dog)' for the latest scored game (rows are in kickoff order)."""
        if not self._resultsIdxs:
            return 'none yet'
        i = max(self._resultsIdxs)
        return '%s (%s vs. %s)'%(self._bowlList[i], self._favList[i], self._dogList[i])

    def _getTeamIndex(self, teamName):
        return self._teamList.index(teamName)

    def listBowlData(self):
        """Print out all the bowl info.

        """
        print('ID, Name, Spread, Favorite, Dog, Result')
        print('~'*40)
        for i in range(self._nBowls):
            print(i, self._bowlList[i], self._spreadList[i], self._favList[i],
                  self._dogList[i], self._resultsList[i])

    def printPicks(self, teamName, printResults=True):
        """
        Print the picks for a given team.

        """
        j = self._getTeamIndex(teamName)

        nameStr = teamName
        if printResults: nameStr += '  (%s)'%self._scoreTotals[j]
        print(nameStr)
        print('~'*20)

        for i in range(self._nBowls):
            teamstr = '(STB) ' if int(round(self._stbArray[i][j])) else ''
            teamstr += self._pickStringsDict[teamName][i]
            if self._resultsVector[i] >=0 and printResults:
                teamstr += '  (%s)'%str(self._scoreArray[i][j])
            print('%s.'%i, teamstr)

        for i in range(self._nBonus):
            bonusstr = '%s %s'%(self._bonusList[i],
                                self._bonusPicksArray[i][j])
            if self._bonusResultsList[i] != 'None' and printResults:
                bonusstr += '  (%s)'%str(self._bonusScoreArray[i][j])
            print('B%s.'%i, bonusstr)

    def checkSTBowls(self):
        """
        Print out any teams that don't have three sure thing bowls.

        """
        stbSums = self._stbArray.sum(axis=0)
        if (stbSums != 3.0).any():
            print('The following teams do not have 3 sure thing bowls:')
            for i in np.where(stbSums != 3.0)[0]:
                print(i, self._teamList[i], stbSums[i])

    # ---- end utilities -------------------------------------------------

    # ---- plots and analysis -------------------------------------------------

    def plotScoresHistogram(self, nbins=30):
        """
        Plot the distribution of team scores.

        """
        # TODO:  add points and for a list of teams
        fig = plt.figure()
        ax = fig.add_subplot(111)
        ax.hist(self._scoreTotals,bins=nbins)
        ax.set_xlabel('Total Points')
        ax.set_ylabel('Number of Teams')
        fig.savefig(os.path.join(self._output_dir,'scoresHistogram.png'))

    def plotTrajectories(self, teamList=[]):
        """
        Plot the trajectory of teams' points and rankings over the bowl games.
    
        """
                
        pointsTrajectories = np.zeros((self._nResults, self._nTeams))
        rankingsTrajectories = np.zeros((self._nResults, self._nTeams))
        self._getTrajectories(pointsTrajectories, rankingsTrajectories)

        teamIndexes = [self._getTeamIndex(x) for x in teamList]
        
        fig = plt.figure(figsize=(10,5))
        ax = fig.add_subplot(111)
        ax.set_position([0.1,0.1,0.5,0.8])
        x = np.arange(1, self._nResults+1)
        for i, index in enumerate(teamIndexes):
            teamName = teamList[i]
            ax.plot(x, pointsTrajectories[:,index], label=teamName)
        ax.set_xlabel('Bowl Game Number')
        ax.set_ylabel('Total Points')
        ax.legend(loc = 'center left', bbox_to_anchor = (1.0, 0.5))
        fig.savefig(os.path.join(self._output_dir,'pointsTrajectories.png'))
        fig.clf()
    
        fig = plt.figure(figsize=(10,5))
        ax = fig.add_subplot(111)
        ax.set_position([0.1,0.1,0.5,0.8])
        x = np.arange(1, self._nResults+1)
        for i, index in enumerate(teamIndexes):
            teamName = teamList[i]
            ax.plot(x, rankingsTrajectories[:,index], label=teamName)
        ax.set_xlabel('Bowl Game Number')
        ax.set_ylabel('Ranking')
        # minmax = ax.axis()
        # ax.axis([minmax[0],minmax[1],1,minmax[3]])
        ax.legend(loc = 'center left', bbox_to_anchor = (1.0, 0.5))
        fig.gca().invert_yaxis()
        fig.savefig(os.path.join(self._output_dir,'rankingsTrajectories.png'))
        fig.clf()
    
    def plotPlaceholders(self):
        """
        Before any game is final: the three plots as empty, labelled axes,
        so the page has its final layout. Scoring a game replaces them.

        """
        note = 'No games final yet'
        for png, size, xlabel, ylabel, xmax in [
                ('pointsTrajectories.png', (10, 5), 'Bowl Game Number', 'Total Points', self._nBowls),
                ('rankingsTrajectories.png', (10, 5), 'Bowl Game Number', 'Ranking', self._nBowls),
                ('scoresHistogram.png', None, 'Total Points', 'Number of Teams', None)]:
            fig = plt.figure(figsize=size)
            ax = fig.add_subplot(111)
            if size:
                ax.set_position([0.1, 0.1, 0.5, 0.8])
            ax.set_yticks([])
            if xmax:
                ax.set_xlim(1, xmax)
            else:
                ax.set_xticks([])
            ax.set_xlabel(xlabel)
            ax.set_ylabel(ylabel)
            ax.text(0.5, 0.5, note, transform=ax.transAxes, ha='center',
                    va='center', color='0.5', fontsize=14)
            fig.savefig(os.path.join(self._output_dir, png))
            plt.close(fig)

    # ---- end plots and analysis ---------------------------------------------

    
if __name__ == "__main__":

    input_dir = 'input/2014-2015'
    bowlPoolName = '2014-2015'
    srvdir = 'srv/test'
    output_dir = os.path.join(srvdir, bowlPoolName)
    highlightList = ['#Mama Bear', 'Admiral Akbar', 'A Real Quandre', 'Coin Toss',
                     'D-Bo', 'Eclipse', 'Gigi-Dawg', 'Mr. Gamblerer', 'Mrs. Gamblerer',
                     'Panda Bear', 'Mimi']
    B = BowlPool(input_dir, output_dir, highlightList)
    # B = BowlPool(input_dir, output_dir)
    B.computeResults()
    # B.writePicksTable()
    # B.writePicksCSVFile()
    # B.writeResultsTable()
    # B.writeResultsCSVFile()
    # B.writeScoreTotalsCSVFile()
    # B.plotTrajectories(highlightList)
    # B.listBowlData()
    B.printPicks('#blamejameis')
    # nbins = 10
    # B.plotScoresHistogram(nbins)
    B.checkSTBowls()

