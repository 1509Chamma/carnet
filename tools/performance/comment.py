"""Turn the results of `compare.py` into one comment for a pull request.

    python tools/performance/comment.py ADDRESS RESULTS.json ... > comment.md

The reviewer sees what got worse without opening the run.
"""

import json
import sys
from pathlib import Path

SIGNS = {'ok': '', 'warning': '⚠️', 'failure': '❌'}
ORDER = ['ok', 'warning', 'failure']


def _headline(lines):
    """Say the most important thing in one line."""
    worst = max((line['verdict'] for line in lines), key=ORDER.index)
    if worst == 'failure':
        return '## ❌ Performance: something got much worse'
    if worst == 'warning':
        return '## ⚠️ Performance: something got a little worse'
    return '## ✅ Performance: nothing got worse'


def _overview(results):
    """Write a table with the change of everything on the longest table of each kind."""
    longest = {
        result['kind']: max(line['rows'] for line in result['lines'])
        for result in results
    }
    cells = {}
    for result in results:
        for line in result['lines']:
            if line['rows'] == longest[result['kind']]:
                what = f'{line["what"]}, {line["measure"]}'
                cell = f'{line["change"]:+.1%} {SIGNS[line["verdict"]]}'.strip()
                cells.setdefault(what, {})[result['kind']] = cell
    kinds = [f'{kind} ({rows:,} rows)' for kind, rows in longest.items()]
    text = [f'| | {" | ".join(kinds)} |', f'|---|{"---:|" * len(kinds)}']
    for what, by_kind in cells.items():
        row = [by_kind.get(kind, '') for kind in longest]
        text.append(f'| {what} | {" | ".join(row)} |')
    return text


def _worse(results):
    """List everything that got worse, on tables of every length."""
    text = []
    for result in results:
        for line in result['lines']:
            if line['verdict'] == 'ok':
                continue
            text.append(
                f'- {SIGNS[line["verdict"]]} **{result["kind"]}, {line["rows"]:,} rows'
                f': {line["what"]}, {line["measure"]}** {line["change"]:+.1%}: '
                f'{line["before"]} before, {line["after"]} now'
            )
    return text


def comment(results, address):
    """Write the comment.

    Parameters
    ----------
    results : list of dict
        What `compare.py` has written for each kind of table.
    address : str
        The page of the run.

    Returns
    -------
    str
        Markdown.
    """
    lines = [line for result in results for line in result['lines']]
    text = [_headline(lines), '']
    worse = _worse(results)
    if worse:
        reasons = {result['words'] for result in results if 'reason' in result['words']}
        text += [*worse, '', *sorted(reasons), '']
    text += [
        'Change against the version before. A plus means more bytes, time or memory.',
        '',
        *_overview(results),
        '',
        f'Every length of table, the spread of the times and the use of the processor '
        f'over time are on [the page of the run]({address}).',
    ]
    return '\n'.join(text)


def main():
    """Print the comment for ``comment.py ADDRESS RESULTS.json ...``."""
    results = [json.loads(Path(path).read_text()) for path in sorted(sys.argv[2:])]
    print(comment(results, sys.argv[1]))


if __name__ == '__main__':
    main()
