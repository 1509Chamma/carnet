"""The check of a new price-level file, which reads it back block by block."""

import numpy as np
import pytest

import carnet
from carnet import level_blocks

MESSAGES = 1500
SPACING_NS = 2 * 10**9
BLOCKS = 5  # 1,500 messages two seconds apart are 50 minutes, and a block holds ten


@pytest.fixture
def table():
    """Exchange times with nanoseconds, and message numbers with gaps.

    Both are kept beside the blocks, in one column each for the whole file.
    """
    random = np.random.default_rng(4)
    recv_ns = 10**18 + np.arange(MESSAGES) * SPACING_NS
    return {
        'ts_recv': recv_ns,
        'ts_exch': recv_ns - random.integers(1, 10**6, MESSAGES),
        'msg': np.cumsum(random.integers(1, 4, MESSAGES)),
        'side': random.choice([-1, 1], MESSAGES),
        'price': random.integers(990, 1010, MESSAGES),
        'size': random.integers(0, 50, MESSAGES),
    }


def test_the_columns_beside_the_blocks_are_read_once(table, monkeypatch):
    read_extra = level_blocks.read_extra
    calls = []

    def counted(*args, **options):
        calls.append(args)
        return read_extra(*args, **options)

    monkeypatch.setattr(level_blocks, 'read_extra', counted)
    file = carnet.write(table)
    assert len(level_blocks._index(file)[0]) == BLOCKS
    assert len(calls) == 1


@pytest.mark.parametrize('name', ['exch_rem', 'msg_id'])
@pytest.mark.parametrize('message', [0, MESSAGES // 2, MESSAGES - 1])
def test_a_wrong_number_in_any_block_is_noticed(table, monkeypatch, name, message):
    read_extra = level_blocks.read_extra

    def with_an_error(*args, **options):
        columns = read_extra(*args, **options)
        columns[name][message] ^= 1
        return columns

    monkeypatch.setattr(level_blocks, 'read_extra', with_an_error)
    with pytest.raises(RuntimeError, match='does not read back exactly'):
        carnet.write(table)
