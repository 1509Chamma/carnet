"""Compare two versions of carnet: how large their files are and what they need.

    python tools/performance/compare.py KIND --before PYTHON --after PYTHON

Each PYTHON is the interpreter of an environment that has one version installed. Both
versions get the same tables and take turns on the same machine, so whatever slows the
machine down slows both. The report is Markdown.

A small loss is a warning. A large one ends with an error, unless the text of the pull
request has a line that says why it is right::

    Performance: the version before lost every tenth row, and this one does not
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import NamedTuple

import numpy as np
import tables
import watch

ROWS = (1_000, 50_000, 1_000_000)
ROWS_OF_SLOW_KINDS = {'extras': (1_000, 50_000, 200_000)}  # columns with gaps are slow
ROUNDS = 5  # of both versions, each with up to four runs of every operation,
FEWEST_ROUNDS = 2
LONGEST_SERIES = 30  # or fewer, once they have taken so many seconds
REASON = 'performance:'
SHORTEST_REASON = 20  # characters
MILLISECONDS = 1000
MEGABYTE = 1e6
HERE = Path(__file__).parent


class Limit(NamedTuple):
    """When more of something is worth a word.

    Attributes
    ----------
    warning, failure : float
        So much more, as a share, is a warning or a failure.
    unseen : float
        A difference below this is never either: too small to matter or to measure.
    """

    warning: float
    failure: float
    unseen: float


LIMITS = {
    'size': Limit(warning=0.001, failure=0.02, unseen=16),  # bytes
    # A file is written once and read many times, so reading may lose less.
    'write time': Limit(warning=0.15, failure=0.30, unseen=0.0005),  # seconds
    'read time': Limit(warning=0.10, failure=0.25, unseen=0.0005),
    'memory': Limit(warning=0.15, failure=0.30, unseen=4e6),  # bytes
}


class Row(NamedTuple):
    """One line of the report: something that was measured with both versions."""

    rows: int
    what: str
    measure: str
    before: list
    after: list

    @property
    def change(self):
        """How much more the new version needs, as a share."""
        return statistics.median(self.after) / statistics.median(self.before) - 1

    @property
    def verdict(self):
        """Say ``ok``, ``warning`` or ``failure``."""
        kind = self.measure
        if kind == 'time':
            kind = f'{self.what.split()[0]} time'
        limit = LIMITS[kind]
        more = statistics.median(self.after) - statistics.median(self.before)
        if more < limit.unseen or self.change < limit.warning:
            return 'ok'
        if self.change < limit.failure:
            return 'warning'
        return 'failure'


def _measured(python, table):
    """Run `measure.py` once and give what it found, by operation and measure."""
    command = [python, str(HERE / 'measure.py'), table]
    printed = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True)
    found = {}
    for line in map(json.loads, printed.stdout.splitlines()):
        if 'size' in line:
            found['file', 'size'] = [line['size']]
            continue
        found[line['operation'], 'time'] = line['times']
        found[line['operation'], 'memory'] = [max(line['memory'], 1)]
    return found


def _take_turns(pythons, table):
    """Measure both versions in turns, so that both meet the same disturbances."""
    found = [{}, {}]
    begin = time.monotonic()
    for turn in range(ROUNDS):
        if turn >= FEWEST_ROUNDS and time.monotonic() > begin + LONGEST_SERIES:
            break
        order = [0, 1]
        if turn % 2:
            order = [1, 0]
        for version in order:
            for key, values in _measured(pythons[version], table).items():
                found[version].setdefault(key, []).extend(values)
    return found


def _compared(pythons, table, rows):
    """Give the lines of the report for one table.

    If a time looks much worse, everything is measured again and both series count
    together. Bad luck does not come twice as easily as once.
    """
    before, after = _take_turns(pythons, table)
    lines = [Row(rows, *key, before[key], after[key]) for key in before]
    if all(line.verdict != 'failure' or line.measure == 'size' for line in lines):
        return lines
    more_before, more_after = _take_turns(pythons, table)
    return [
        Row(rows, *key, before[key] + more_before[key], after[key] + more_after[key])
        for key in before
    ]


def _shown(values, measure, rows):
    """Write the middle of some values, and for times how far they spread."""
    middle = statistics.median(values)
    if measure == 'size':
        return f'{8 * middle / rows:.2f} bits a row'
    if measure == 'memory':
        return f'{middle / MEGABYTE:.1f} MB'
    low, high = np.percentile(values, [5, 95]) * MILLISECONDS
    return f'{middle * MILLISECONDS:.2f} ms ({low:.2f} to {high:.2f})'


def _table_of(lines):
    """Write the lines of the report as a table."""
    sign = {'ok': '', 'warning': '⚠️ warning', 'failure': '❌ much worse'}
    text = [
        '| Rows | What | Before | After | Change | |',
        '|---:|---|---|---|---:|---|',
    ]
    for line in lines:
        what = f'{line.what}, {line.measure}'
        before = _shown(line.before, line.measure, line.rows)
        after = _shown(line.after, line.measure, line.rows)
        text.append(
            f'| {line.rows:,} | {what} | {before} | {after} '
            f'| {line.change:+.1%} | {sign[line.verdict]} |'
        )
    return text


def _usage_of(pythons, table):
    """Watch both versions on one table and write what they use over time."""
    text = [
        '| Operation | Version | Cores, over time | 5% / middle / 95% | most '
        '| Memory, over time | most | Disk, mean |',
        '|---|---|---|---|---:|---|---:|---:|',
    ]
    for name, python in zip(('before', 'after'), pythons, strict=True):
        command = [python, str(HERE / 'measure.py'), table, 'watched']
        looks, operations = watch.watch(command)
        for ran in operations:
            used = watch.usage(looks, ran['from'], ran['to'])
            low, middle, high = np.percentile(used['cores'], [5, 50, 95])
            text.append(
                f'| {ran["operation"]} | {name} | `{watch.curve(used["cores"])}` '
                f'| {low:.1f} / {middle:.1f} / {high:.1f} | {max(used["cores"]):.1f} '
                f'| `{watch.curve(used["memory"])}` | {max(used["memory"]):.0f} MB '
                f'| {statistics.fmean(used["disk"]):.0f} MB/s |'
            )
    return [text[0], text[1], *sorted(text[2:])]


def reason_in(text):
    """Find the reason for a loss in the text of a pull request.

    Parameters
    ----------
    text : str
        The text.

    Returns
    -------
    str or None
        What stands behind ``Performance:`` on a line of its own, if it is long enough
        to be a reason.

    Examples
    --------
    >>> reason_in('Performance: checks every row now, which costs time')
    'checks every row now, which costs time'
    """
    for line in text.splitlines():
        if not line.strip().lower().startswith(REASON):
            continue
        reason = line.strip()[len(REASON) :].strip()
        if len(reason) >= SHORTEST_REASON:
            return reason
    return None


def _text_of_pull_request():
    """Ask GitHub for the text as it is now, so that a changed one counts at once."""
    address = os.environ.get('PULL_REQUEST')
    if not address:
        return ''
    request = urllib.request.Request(address)
    request.add_header('Authorization', f'Bearer {os.environ["GH_TOKEN"]}')
    with urllib.request.urlopen(request) as answer:
        return json.load(answer)['body'] or ''


def _conclusion(lines):
    """Give the last words of the report, and whether the check fails."""
    verdicts = {line.verdict for line in lines}
    if verdicts == {'ok'}:
        return 'Nothing got worse.', False
    if 'failure' not in verdicts:
        return 'Something got a little worse. This is a warning.', False
    if not os.environ.get('PULL_REQUEST'):
        return 'Something got much worse. Only a pull request can fail.', False
    reason = reason_in(_text_of_pull_request())
    if reason:
        return f'Something got much worse. The reason given: {reason}', False
    return (
        'Something got much worse. If that is right, add a line `Performance: ` with '
        'the reason to the text of the pull request and run this job again.'
    ), True


def _save(kind, lines, words, path):
    """Write the results for `comment.py`."""
    results = [
        {
            'rows': line.rows,
            'what': line.what,
            'measure': line.measure,
            'before': _shown(line.before, line.measure, line.rows),
            'after': _shown(line.after, line.measure, line.rows),
            'change': line.change,
            'verdict': line.verdict,
        }
        for line in lines
    ]
    Path(path).write_text(json.dumps({'kind': kind, 'words': words, 'lines': results}))


def main():
    """Compare the two versions and print the report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('kind', choices=tables.KINDS)
    parser.add_argument('--before', required=True, metavar='PYTHON')
    parser.add_argument('--after', required=True, metavar='PYTHON')
    parser.add_argument('--results', metavar='FILE', help='also write them as JSON')
    options = parser.parse_args()
    pythons = (options.before, options.after)
    lines = []
    with tempfile.TemporaryDirectory() as folder:
        for rows in ROWS_OF_SLOW_KINDS.get(options.kind, ROWS):
            path = os.path.join(folder, f'{rows}.npz')
            np.savez(path, **tables.make(options.kind, rows))
            lines += _compared(pythons, path, rows)
        used = _usage_of(pythons, path)
    words, fails = _conclusion(lines)
    if options.results:
        _save(options.kind, lines, words, options.results)
    title = f'## Performance: {options.kind}'
    print('\n'.join([title, '', words, '', *_table_of(lines), '', *used]))
    sys.exit(fails)


if __name__ == '__main__':
    main()
