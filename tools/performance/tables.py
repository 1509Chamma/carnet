"""Made-up tables to measure with. The same call always gives the same table.

A long table is many short stretches, one after the other. A stretch is made row by row
in Python, which is slow, so the cores of the machine share them.
"""

from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

from carnet.benchmarks import data
from carnet.tests import make_samples

STRETCH_ROWS = 25_000
MESSAGES_PER_STRETCH = 10_000  # more than enough for the rows, at about three a message
MINUTE = 60 * 1_000_000_000
# Each stretch begins so much later than the one before. Orders have quiet hours.
LEVELS_APART, ORDERS_APART = 20 * MINUTE, 12 * 60 * MINUTE
MESSAGES_APART = 1_000_000
ORDER_NUMBERS_APART = 1_000_000_000
# Gaps between the messages of a busy stock: half are short bursts, half are pauses.
BURST_GAP, PAUSE_GAP = 20_000, 40_000_000
SHARE_WITH_TRADE = 0.03


def _crypto(number):
    """Make a stretch of a crypto feed: messages of a few rows each."""
    table = data.synthetic_levels(MESSAGES_PER_STRETCH, seed=number)
    table = {name: column[:STRETCH_ROWS] for name, column in table.items()}
    table['ts_recv'] += number * LEVELS_APART
    table['ts_exch'] += number * LEVELS_APART
    table['msg'] += number * MESSAGES_APART
    return table


def _stock(number):
    """Make a stretch of a stock feed: one row a message, times to the nanosecond."""
    table = _crypto(number)
    random = np.random.default_rng(number)
    rows = len(table['price'])
    mean_gaps = np.where(random.random(rows) < 0.5, BURST_GAP, PAUSE_GAP)
    gaps = random.exponential(mean_gaps).astype(np.int64)
    table['ts_recv'] = table['ts_recv'][0] + np.cumsum(gaps)
    table['ts_exch'] = table['ts_recv'].copy()
    table['msg'] = number * MESSAGES_APART + np.arange(rows)
    return table


def _orders(number):
    """Make a stretch of single orders, as Nasdaq sends them."""
    events = make_samples.itch(np.random.default_rng(number), STRETCH_ROWS)
    events = events[:STRETCH_ROWS]
    table = {name: events[name].copy() for name in events.dtype.names}
    table['ts'] += np.uint64(number * ORDERS_APART)
    for name in ('ref', 'new_ref'):
        table[name][table[name] > 0] += np.uint64(number * ORDER_NUMBERS_APART)
    return table


def _extras(number):
    """Make a crypto feed with three more columns, as many recordings have them."""
    table = _crypto(number)
    random = np.random.default_rng(number)
    rows = len(table['price'])
    traded = random.random(rows) < SHARE_WITH_TRADE
    table['update'] = 5 * table['msg'] + 7_000_000_000
    table['trade'] = np.where(traded, np.cumsum(traded) + table['msg'], -1)
    table['rate'] = np.where(traded, random.normal(size=rows).round(6), np.nan)
    return table


KINDS = {'crypto': _crypto, 'stock': _stock, 'orders': _orders, 'extras': _extras}


def _stretch(kind, number):
    return KINDS[kind](number)


def make(kind, rows):
    """Make a table.

    Parameters
    ----------
    kind : str
        ``crypto``, ``stock``, ``orders`` or ``extras``.
    rows : int
        How many rows it has.

    Returns
    -------
    dict of str to numpy.ndarray
        Its columns.
    """
    numbers = range(-(-rows // STRETCH_ROWS))
    with ProcessPoolExecutor() as pool:
        stretches = list(pool.map(partial(_stretch, kind), numbers))
    return {
        name: np.concatenate([stretch[name] for stretch in stretches])[:rows]
        for name in stretches[0]
    }
