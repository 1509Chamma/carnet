"""The whole-number columns of the sections HBT1, XTR1 and LIN1."""

import ctypes

import numpy as np
import pytest

import carnet
from carnet import _cpu, level_blocks

LOWEST, HIGHEST = np.iinfo(np.int64).min, np.iinfo(np.int64).max
RANDOM = np.random.default_rng(1)
COLUMNS = {
    'empty': [],
    'one number': [5],
    'counting up': list(range(1000)),
    'around the ends of the groups': [0, 63, 64, -64, -65, 8191, 8192, -8192, -8193],
    'all of int64': [LOWEST, HIGHEST, 0, HIGHEST, LOWEST, LOWEST, -1, HIGHEST],
    'random': RANDOM.integers(LOWEST, HIGHEST, 2000).tolist(),
}
NUMBERS = 40  # the longest column that is tried
SPARE = 16  # bytes behind the room of the writer


def groups_by_the_rule(differences):
    """The bytes that docs/SPEC.md section 9 asks for, written to be read."""
    raw = bytearray()
    for difference in differences:
        coded = 2 * difference
        if difference < 0:
            coded = -coded - 1
        while coded >= 128:
            raw.append(128 + coded % 128)
            coded //= 128
        raw.append(coded)
    return np.frombuffer(bytes(raw), np.uint8)


def differences_of(values):
    wrapped = np.diff(np.array(values, np.int64), prepend=np.int64(0))
    return wrapped.tolist()


def write_totals(numbers, room):
    """What the C writer returns, and what it puts into some bytes of 170.

    The last ones are not room for it, so they have to stay as they are.
    """
    numbers = np.array(numbers, np.int64)
    out = np.full(room + SPARE, 170, np.uint8)
    length = level_blocks.L.carnet_write_totals(
        numbers.ctypes.data_as(ctypes.c_void_p),
        ctypes.c_int64(len(numbers)),
        out.ctypes.data_as(ctypes.c_void_p),
        ctypes.c_int64(room),
    )
    assert out[room:].tolist() == [170] * SPARE
    return length, out


def nanoseconds(count):
    """Numbers from 0 to 999. Half are below 64, so that they take one byte."""
    return RANDOM.integers(0, RANDOM.choice([64, 1000], count))


@pytest.fixture(params=['_liblevel_blocks', '_liblevel_blocks_x86v3'])
def read_nanoseconds(request):
    """The reader from the library without AVX2 and from the one with it."""
    path = _cpu._find(_cpu.HERE, request.param)
    if path is None or (request.param.endswith('v3') and not _cpu.supports_v3()):
        pytest.skip('not for this processor')
    c_reader = ctypes.CDLL(str(path)).carnet_read_nanoseconds
    c_reader.restype = ctypes.c_int64
    return lambda raw, count: level_blocks._read_numbers(
        c_reader, raw, count, np.uint16
    )


def read_totals(raw, count):
    c_reader = level_blocks.L.carnet_read_totals
    return level_blocks._read_numbers(c_reader, raw, count, np.int64)


@pytest.mark.parametrize('name', COLUMNS)
def test_totals_by_the_rule(name):
    raw = groups_by_the_rule(differences_of(COLUMNS[name]))
    assert read_totals(raw, len(COLUMNS[name])).tolist() == COLUMNS[name]


@pytest.mark.parametrize('name', COLUMNS)
def test_the_writer_follows_the_rule(name):
    raw = groups_by_the_rule(differences_of(COLUMNS[name]))
    length, out = write_totals(COLUMNS[name], len(raw))
    assert out[:length].tolist() == raw.tolist()


def test_the_writer_stops_where_its_room_ends():
    for room in range(len(groups_by_the_rule([1, 999, -70000]))):
        assert write_totals([1, 1000, -69000], room)[0] == -1


@pytest.mark.parametrize('name', COLUMNS)
def test_a_packed_column_comes_back(name):
    packed = level_blocks._pack_cols({'a': COLUMNS[name]}, ('a',))
    back = level_blocks._unpack_cols(packed, ('a',))['a']
    assert back.tolist() == COLUMNS[name]


def test_nanoseconds_of_any_count(read_nanoseconds):
    for count in range(NUMBERS):
        expected = nanoseconds(count)
        found = read_nanoseconds(groups_by_the_rule(expected.tolist()), count)
        assert found.tolist() == expected.tolist()


@pytest.mark.parametrize('wrong', [-1, 1000, 8191, 8192, HIGHEST])
def test_a_number_that_is_no_nanosecond(read_nanoseconds, wrong):
    for place in range(NUMBERS):
        numbers = nanoseconds(NUMBERS).tolist()
        numbers[place] = wrong
        with pytest.raises(ValueError, match='damaged section'):
            read_nanoseconds(groups_by_the_rule(numbers), NUMBERS)


def test_nanoseconds_with_bytes_missing_or_left(read_nanoseconds):
    raw = groups_by_the_rule([999] * NUMBERS)
    more = np.append(raw, np.uint8(0))
    for damaged, count in [
        (raw[:-1], NUMBERS),
        (more, NUMBERS),
        (raw, NUMBERS - 1),
        (raw, NUMBERS + 1),
    ]:
        with pytest.raises(ValueError, match='damaged section'):
            read_nanoseconds(damaged, count)


def test_totals_with_bytes_missing_or_left():
    raw = groups_by_the_rule([1, 999, -70000])
    too_long = np.array([128] * 10 + [0], np.uint8)
    for damaged, count in [
        (raw[:-1], 3),
        (raw, 2),
        (raw, 4),
        (raw[:0], 1),
        (too_long, 1),
        (raw, 2**32 - 1),
    ]:
        with pytest.raises(ValueError, match='damaged section'):
            read_totals(damaged, count)


def test_a_table_whose_exchange_times_have_nanoseconds():
    message = np.repeat(np.arange(500), 2)
    table = {
        'ts_recv': 10**18 + message * 1000,
        'ts_exch': 10**18 + message * 1000 - nanoseconds(500)[message],
        'msg': message * 3,
        'side': np.tile([1, -1], 500),
        'price': np.tile([100, 101], 500),
        'size': np.arange(1000),
    }
    found = carnet.read(carnet.write(table))
    for name in table:
        assert np.array_equal(found[name], table[name])
