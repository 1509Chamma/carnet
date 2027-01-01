"""Stretches of bytes whose head does not fit what follows."""

import random

import pytest

from carnet import columns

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
