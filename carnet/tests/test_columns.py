"""Stretches of bytes and numbers whose head does not fit what follows."""

import random
from pathlib import Path

import numpy as np
import pytest

import carnet
from carnet import columns, level_blocks, lob

HEAD_OF_ORDERS = 24  # bytes in front of the columns of the per-order layout
STREAMS = 16  # and how many columns it has
CHANCE = random.Random(1)
MOSTLY_SMALL = bytes(int(abs(CHANCE.gauss(0, 3))) for _ in range(20_000))
STORED = {
    columns.AS_THEY_ARE: b'abcd',
    columns.ONE_BYTE_REPEATED: b'aaaa',
    columns.HUFFMAN: MOSTLY_SMALL,
    columns.ZSTANDARD: bytes(range(256)) * 4,
}


@pytest.mark.parametrize('way', STORED)
def test_each_way_gives_the_bytes_back(way):
    packed = columns.pack_bytes(STORED[way])
    assert columns.BYTES_HEAD.unpack_from(packed)[0] == way
    assert columns.unpack_bytes(packed, 0) == (STORED[way], len(packed))


@pytest.mark.parametrize('way', [columns.AS_THEY_ARE, columns.ZSTANDARD])
@pytest.mark.parametrize('more', [-1, 1])
def test_a_wrong_length_is_damage(way, more):
    packed = columns.pack_bytes(STORED[way])
    how, stored, length = columns.BYTES_HEAD.unpack_from(packed)
    head = columns.BYTES_HEAD.pack(how, stored, length + more)
    with pytest.raises(ValueError, match=columns.DAMAGED):
        columns.unpack_bytes(head + packed[len(head) :], 0)


@pytest.mark.parametrize('way', [columns.ONE_BYTE_REPEATED, columns.HUFFMAN])
def test_bytes_that_are_missing_are_damage(way):
    head = columns.BYTES_HEAD.pack(way, 0, 1000)
    with pytest.raises(ValueError, match=columns.DAMAGED):
        columns.unpack_bytes(head, 0)


def _split_numbers():
    """Give 2,000 numbers packed in two parts, and where their lower bits begin."""
    numbers = np.arange(1000, 3000)
    packed = columns.pack_integers(numbers)
    assert packed[4] == columns.SPLIT_IN_TWO
    at = columns.INTEGERS_HEAD.size
    length = columns.SPLIT_HEAD.unpack_from(packed, at)[1]
    return packed, len(packed) - length


def test_lower_bits_that_are_cut_off_are_damage():
    packed, begin = _split_numbers()
    for end in (begin, len(packed) - 1):
        with pytest.raises(ValueError, match=columns.DAMAGED):
            columns.unpack_integers(packed[:end], 0)


def _orders():
    events = np.load(Path(__file__).parent / 'synth_itch.npy')
    return {name: events[name] for name in events.dtype.names}


def _with_a_wrong_length(payload):
    """Add 1 to the length of the first stretch of bytes that is stored as it is."""
    at = HEAD_OF_ORDERS
    for _ in range(STREAMS):
        way = columns.INTEGERS_HEAD.unpack_from(payload, at)[1]
        head = at + columns.INTEGERS_HEAD.size
        how, stored, length = columns.BYTES_HEAD.unpack_from(payload, head)
        if way == columns.SEVEN_BIT_GROUPS and how == columns.AS_THEY_ARE and length:
            wrong = columns.BYTES_HEAD.pack(how, stored, length + 1)
            return payload[:head] + wrong + payload[head + len(wrong) :]
        _, at = columns.unpack_integers(payload, at)
    raise AssertionError('no such stretch')


def test_orders_with_a_wrong_length_are_damage():
    sections = level_blocks.sections(carnet.write(_orders(), coder='builtin'))
    sections = {name: bytes(body) for name, body in sections.items()}

    def file():
        parts = [level_blocks._section(name, sections[name]) for name in sections]
        return lob._empty_container() + b''.join(parts)

    assert len(carnet.read(file())['ts']) == 3000
    sections[b'ORDC'] = _with_a_wrong_length(sections[b'ORDC'])
    with pytest.raises(ValueError, match='damaged'):
        carnet.read(file())
