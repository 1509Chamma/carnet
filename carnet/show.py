"""Print the start of a file, so that it can be looked at without writing a program."""

import argparse

from . import fileinfo, frames, lob

DEFAULT_COUNT = 10
# One line of a recording can hold a whole order book, so only its start is printed.
LONGEST_LINE = 160
COLUMN_GAP = '  '


def _row_count(text):
    """Read a number of rows from the command line."""
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f'{text} is not a number of rows')
    return int(text)


def _aligned(names, columns):
    """Lay columns out side by side, each as wide as its widest value."""
    cells = [
        [name, *map(str, values)] for name, values in zip(names, columns, strict=True)
    ]
    widths = [max(map(len, column)) for column in cells]
    return [
        COLUMN_GAP.join(map(str.rjust, row, widths)) for row in zip(*cells, strict=True)
    ]


def _rest(total, shown):
    """Say how much of the file is not shown, in no line at all if that is nothing."""
    if total <= shown:
        return []
    return [f'... {total - shown:,} more']


def _table_start(file, count):
    """Give the names of a table's columns and its first rows."""
    columns = frames.read(file, rows=(0, count))
    total = frames.meta(file)['rows']
    return _aligned(columns, columns.values()) + _rest(total, count)


def _shortened(line):
    """Cut a line that is too long to look at."""
    if len(line) <= LONGEST_LINE:
        return line
    return line[:LONGEST_LINE] + '...'


def _recording_start(file, count):
    """Give the first lines of a recording's text."""
    lines = lob.unpack(file).splitlines()
    start = [line.decode(errors='replace') for line in lines[:count]]
    return [_shortened(line) for line in start] + _rest(len(lines), count)


def first_lines(file, count=DEFAULT_COUNT):
    """Turn the start of a file into lines of text that a person can read.

    A Carnet file is binary, so a text editor shows nothing useful. These are the lines
    that ``carnet show FILE`` prints.

    Parameters
    ----------
    file : bytes
        A file written by `carnet.write` (a table) or `carnet.pack` (a recording, which
        is the text of a market data feed as it was received).
    count : int, default 10
        How many rows of a table, or lines of a recording, to give.

    Returns
    -------
    list of str
        For a table: the names of the columns, then one line for each row, with the
        values as they were written. For a recording: its first lines, each cut after
        160 characters. If the file holds more, a last line says how much.

    Raises
    ------
    ValueError
        If the file is damaged or is not a Carnet file.

    Notes
    -----
    The whole file is decoded, whatever `count` is.

    Examples
    --------
    >>> import carnet
    >>> from carnet.show import first_lines
    >>> file = carnet.write({'price': [100.25, 100.3, 99.5], 'size': [7, 12, 0]})
    >>> first_lines(file, count=2)
    [' price  size', '100.25     7', ' 100.3    12', '... 1 more']
    """
    if fileinfo.holds_a_table(file):
        return _table_start(file, count)
    return _recording_start(file, count)


def main(arguments):
    """Run ``carnet show FILE [--rows N]``.

    Parameters
    ----------
    arguments : list of str
        What follows ``carnet show`` on the command line.
    """
    parser = argparse.ArgumentParser('carnet show', description=__doc__)
    parser.add_argument('file')
    parser.add_argument(
        '--rows',
        type=_row_count,
        default=DEFAULT_COUNT,
        metavar='N',
        help='rows of a table, or lines of a recording (default: %(default)s)',
    )
    options = parser.parse_args(arguments)
    try:
        with open(options.file, 'rb') as opened:
            lines = first_lines(opened.read(), options.rows)
    except OSError as error:
        raise SystemExit(f'{options.file}: {error.strerror}') from error
    except ValueError as error:
        raise SystemExit(f'{options.file}: {error}') from error
    print('\n'.join(lines))
