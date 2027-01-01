"""The six ways to store a column that no order-book layout knows."""

import numpy as np
import pytest

from carnet import columns

CHANCE = np.random.default_rng(5)
LOWEST, HIGHEST = -(2**63), 2**63 - 1


def a_column_for_each_way(length):
    """Give, by name, a column with the mark and the way that suit it."""
    flags = CHANCE.random(length) < 0.1
    alike = CHANCE.normal(5000, 300, length).astype(np.int64)
    either_side = alike * CHANCE.choice([-1, 1], length)
    mixed = (2.0 ** CHANCE.uniform(0, 40, length)).astype(np.int64)
    numbers, steps = columns.AS_NUMBERS, columns.AS_STEPS
    return {
        'flags': (flags, numbers, columns.SEVEN_BIT_GROUPS),
        'numbers of one size': (either_side, numbers, columns.SPLIT_IN_TWO),
        'small and large numbers': (mixed, numbers, columns.QUARTER_OCTAVES),
        'a counter': (np.arange(length), steps, columns.SEVEN_BIT_GROUPS),
        'a clock with even steps': (alike.cumsum(), steps, columns.SPLIT_IN_TWO),
        'a clock with odd steps': (mixed.cumsum(), steps, columns.QUARTER_OCTAVES),
    }


SHORT, LONG = a_column_for_each_way(5000), a_column_for_each_way(50_000)
SPECIAL = {
    'empty': [],
    'one number': [-5],
    'all the same': [10**12] * 1000,
    'both ends of 64 bits': [LOWEST, HIGHEST, 0, -1, LOWEST, LOWEST],
    'the last with a quarter octave': [2**61 - 1, 0],
    'the first without one': [-(2**61), 0],
    'around the ends of the groups': [0, 63, 64, -64, -65, 8191, 8192, -8192],
    'a higher part of 255': [0] * 1000 + [-128],
}


def comes_back(numbers):
    packed = columns.pack_column(numbers)
    back, end = columns.unpack_column(packed, 0)
    return end == len(packed) and np.array_equal(back, numbers)


def from_the_whole_column(numbers):
    """Choose by the whole column, as it was done before."""
    steps = np.diff(numbers, prepend=np.int64(0))
    return min(
        columns.AS_NUMBERS + columns.pack_integers(columns.to_zigzag(numbers)),
        columns.AS_STEPS + columns.pack_integers(columns.to_zigzag(steps)),
        key=len,
    )


@pytest.mark.parametrize('samples', [SHORT, LONG], ids=['short', 'long'])
@pytest.mark.parametrize('name', SHORT)
def test_a_column_gets_the_way_that_suits_it(samples, name):
    column, mark, way = samples[name]
    column = column.astype(np.int64)
    packed = columns.pack_column(column)
    assert packed[:1] == mark
    assert columns.INTEGERS_HEAD.unpack_from(packed, 1)[1] == way
    assert packed == from_the_whole_column(column)
    assert comes_back(column)


@pytest.mark.parametrize('name', SPECIAL)
def test_every_way_gives_special_columns_back(name):
    column = np.array(SPECIAL[name], np.int64)
    assert comes_back(column)
    codes = columns.to_zigzag(column).astype(np.uint64)
    for way in columns._ways_for(codes):
        back, _ = columns.unpack_integers(columns._pack_in(way, codes), 0)
        assert np.array_equal(back, codes)


def test_a_column_made_to_mislead_comes_back():
    column = np.zeros(100_000, np.int64)
    seen = columns._pieces(np.arange(len(column)))
    column[seen] = SHORT['small and large numbers'][0][seen % 5000]
    assert comes_back(column)


def test_an_unknown_mark_is_damage():
    packed = columns.pack_column([1, 2, 3])
    with pytest.raises(ValueError, match=columns.DAMAGED):
        columns.unpack_column(b'\2' + packed[1:], 0)
