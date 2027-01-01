"""Columns of whole numbers as bytes, and back.

`pack_bytes` and `unpack_bytes` store a stretch of bytes. `pack_integers` and
`unpack_integers` turn whole numbers into bytes first, in one of three ways. The other
functions change numbers so that they become small, which is what makes them short.
"""

import struct

import numpy as np
import zstandard

from . import level_blocks

_LIBRARY = level_blocks.L
_pointer = level_blocks.p_
_long = level_blocks.l_

DAMAGED = 'damaged section'

# What stands in front of the stored bytes. `<` is the low byte first, and then each
# letter is one number: B has 1 byte, I has 4 and Q has 8.
BYTES_HEAD = struct.Struct('<BII')  # how, bytes stored, bytes before
INTEGERS_HEAD = struct.Struct('<IB')  # how many numbers, how
SPLIT_HEAD = struct.Struct('<BI')  # low bits of each number, bytes they take together
BITS_HEAD = struct.Struct('<Q')  # how many plain bits follow
WORD = np.dtype('<u8')  # 64 plain bits, the low byte first

# How `pack_bytes` stored a stretch of bytes. The numbers are in the files.
AS_THEY_ARE = 0
HUFFMAN = 2
ONE_BYTE_REPEATED = 3
ZSTANDARD = 4

ZSTANDARD_LEVEL = 19
FEWEST_FOR_ZSTANDARD = 64  # shorter stretches do not pay for its frame
MOST_BYTES = 1 << 31
HUFFMAN_SPARE = 700  # room for the code table
READ_AHEAD = 64  # the C reader may look so many bytes past the end

# How `pack_integers` stored its numbers. The numbers are in the files.
SEVEN_BIT_GROUPS = 0
SPLIT_IN_TWO = 1
QUARTER_OCTAVES = 2

MOST_LOW_BITS = 20  # the lower part of a number that is split in two
IN_ONE_BYTE = 255  # a higher part from here on stands in a list of its own
END_OF_SPLITS = 1 << 62  # from here on the lower part has MOST_LOW_BITS
END_OF_QUARTERS = (1 << 62) - 1  # from here on a number has no quarter octave
GROUPS_IN_A_NUMBER = 10  # of seven bits, for 64 bits

# Whether `pack_column` stored its numbers or the steps between them. These are in the
# files, too.
AS_NUMBERS = b'\0'
AS_STEPS = b'\1'

PIECES = 10  # of a long column, on which the ways to store it are tried
NUMBERS_IN_A_PIECE = 3000

RECENT_VALUES = 4096  # as many are remembered by `to_recent_places`


def _one(count):
    """Give 2 to the power of each count."""
    return np.uint64(1) << np.asarray(count).astype(np.uint64)


# ---- bytes


def pack_bytes(raw):
    """Store bytes in the shortest of four ways.

    Parameters
    ----------
    raw : bytes-like
        The bytes.

    Returns
    -------
    bytes
        A head that says which way it was, then the stored bytes.
    """
    raw = bytes(raw)
    how, stored = AS_THEY_ARE, raw
    if raw:
        room = np.zeros(2 * len(raw) + HUFFMAN_SPARE, np.uint8)
        source = np.frombuffer(raw, np.uint8)
        length = _LIBRARY.huf_enc(_pointer(source), _long(len(raw)), _pointer(room))
        if length == -1:
            how, stored = ONE_BYTE_REPEATED, bytes(room[:1])
        elif 0 < length < len(raw):
            how, stored = HUFFMAN, room[:length].tobytes()
    if len(raw) > FEWEST_FOR_ZSTANDARD:
        # Long runs of the same byte: Huffman needs at least one bit for each.
        shorter = zstandard.ZstdCompressor(level=ZSTANDARD_LEVEL).compress(raw)
        if len(shorter) < len(stored):
            how, stored = ZSTANDARD, shorter
    return BYTES_HEAD.pack(how, len(stored), len(raw)) + stored


def _from_huffman(stored, length):
    """Read exactly `length` bytes, or raise an error if the stored ones run out."""
    if length > 8 * len(stored):  # each byte takes at least one bit
        raise ValueError(DAMAGED)
    room = np.zeros(length + READ_AHEAD, np.uint8)
    source = np.frombuffer(stored + bytes(READ_AHEAD), np.uint8)
    ends = _LIBRARY.huf_dec_n(
        _pointer(source), _long(len(stored)), _pointer(room), _long(length)
    )
    if ends < 0:
        raise ValueError(DAMAGED)
    return room[:length].tobytes()


def _from_zstandard(stored, length):
    try:
        # A damaged frame may claim any size. Look before memory is taken for it.
        if zstandard.frame_content_size(stored) not in (-1, length):
            raise ValueError(DAMAGED)
        reader = zstandard.ZstdDecompressor()
        return reader.decompress(stored, max_output_size=length)
    except zstandard.ZstdError:
        raise ValueError(DAMAGED) from None


def unpack_bytes(buffer, at):
    """Read what `pack_bytes` has stored.

    Parameters
    ----------
    buffer : bytes-like
        Where it stands.
    at : int
        Where it begins.

    Returns
    -------
    tuple of (bytes, int)
        The bytes, and the place behind them in the buffer.

    Raises
    ------
    ValueError
        If the bytes are damaged.
    """
    how, stored_length, length = BYTES_HEAD.unpack_from(buffer, at)
    at += BYTES_HEAD.size
    stored = bytes(buffer[at : at + stored_length])
    if len(stored) != stored_length or length > MOST_BYTES:
        raise ValueError(DAMAGED)
    if how == AS_THEY_ARE:
        raw = stored
    elif how == ONE_BYTE_REPEATED:
        raw = stored[:1] * length
    elif how == HUFFMAN:
        raw = _from_huffman(stored, length)
    elif how == ZSTANDARD:
        raw = _from_zstandard(stored, length)
    else:
        raise ValueError(DAMAGED)
    if len(raw) != length:
        raise ValueError(DAMAGED)
    return raw, at + stored_length


# ---- whole numbers in groups of seven bits


def _to_groups(numbers):
    """Write each number seven bits at a time, the low ones first.

    The highest bit of a byte says that more groups follow. The function in C writes the
    steps of a column, so it gets the column that has these numbers as its steps.
    """
    return level_blocks._number_bytes(np.cumsum(from_zigzag(numbers)))


def _from_groups(raw, count):
    """Read `count` numbers from the bytes of `_to_groups`."""
    groups = np.frombuffer(raw, np.uint8)
    last = np.flatnonzero(groups < 128)
    if len(last) != count or (count and last[-1] != len(groups) - 1):
        raise ValueError(DAMAGED)
    numbers = np.zeros(count, np.uint64)
    if not count:
        return numbers
    first = np.r_[0, last[:-1] + 1]
    for place in range(GROUPS_IN_A_NUMBER):
        at = first + place
        there = at <= last
        if not there.any():
            break
        group = (groups[at[there]] & 127).astype(np.uint64)
        numbers[there] |= group << np.uint64(7 * place)
    return numbers


# ---- whole numbers with plain bits


def _highest_bit(numbers):
    """Give the place of the highest bit of each number, which is at least 1."""
    place = np.floor(np.log2(numbers.astype(np.float64))).astype(np.int64)
    place = np.clip(place, 0, 63)
    # A float holds 53 bits, so a large number may have been rounded over a power of 2.
    place[numbers >> place.astype(np.uint64) == 0] -= 1
    place = np.clip(place, 0, 63)
    too_low = (place < 63) & (numbers >> (place + 1).astype(np.uint64) > 0)
    place[too_low] += 1
    return place


def _pack_bits(numbers, widths):
    """Write each number with as many bits as its width, low bit first."""
    begins = np.cumsum(widths) - widths
    total = 0
    if len(widths):
        total = int(begins[-1] + widths[-1])
    words = np.zeros(total // 64 + 2, np.uint64)
    word, bit = begins >> 6, (begins & 63).astype(np.uint64)
    some = widths > 0
    np.bitwise_or.at(words, word[some], numbers[some] << bit[some])
    over = some & (bit > 0)  # the rest of these may stand in the next word
    rest = numbers[over] >> (np.uint64(64) - bit[over])
    np.bitwise_or.at(words, word[over] + 1, rest)
    return words.astype(WORD).tobytes()[: (total + 7) // 8], total


def _unpack_bits(raw, widths, total):
    """Read the numbers of `_pack_bits`."""
    padding = bytes(16 + -len(raw) % 8)
    words = np.frombuffer(raw + padding, WORD)
    begins = np.cumsum(widths) - widths
    if len(widths) and int(begins[-1] + widths[-1]) != total:
        raise ValueError(DAMAGED)
    word, bit = begins >> 6, (begins & 63).astype(np.uint64)
    numbers = words[word] >> bit
    over = bit > 0
    numbers[over] |= words[word[over] + 1] << (np.uint64(64) - bit[over])
    return numbers & (_one(widths) - np.uint64(1))


# ---- the three ways to store whole numbers


def _in_quarter_octaves(numbers):
    """Store which quarter between two powers of 2 a number is in, then its other bits.

    With 1 added, a number from 8 on is 4, 5, 6 or 7 times a power of 2, and a rest.
    """
    more = numbers + np.uint64(1)
    octave = _highest_bit(more)
    widths = np.maximum(octave - 2, 0)
    quarter = np.where(
        octave >= 2,
        more >> widths.astype(np.uint64) & np.uint64(3),
        more - _one(octave),
    ).astype(np.int64)
    rests, total = _pack_bits(more & (_one(widths) - np.uint64(1)), widths)
    places = (4 * octave + quarter).astype(np.uint8).tobytes()
    return pack_bytes(places) + BITS_HEAD.pack(total) + rests


def _from_quarter_octaves(buffer, at, count):
    raw, at = unpack_bytes(buffer, at)
    total = BITS_HEAD.unpack_from(buffer, at)[0]
    at += BITS_HEAD.size
    end = at + (total + 7) // 8
    if len(raw) != count or end > len(buffer):
        raise ValueError(DAMAGED)
    places = np.frombuffer(raw, np.uint8).astype(np.int64)
    octave, quarter = places >> 2, (places & 3).astype(np.uint64)
    if (octave > 61).any():
        raise ValueError(DAMAGED)
    widths = np.maximum(octave - 2, 0)
    rests = _unpack_bits(bytes(buffer[at:end]), widths, total)
    large = (np.uint64(4) + quarter) << widths.astype(np.uint64) | rests
    more = np.where(octave >= 2, large, _one(octave) + quarter)
    return more - np.uint64(1), end


def _split_in_two(numbers):
    """Store the lower bits of each number as they are and pack the rest."""
    low_bits = MOST_LOW_BITS
    if int(numbers.max()) < END_OF_SPLITS:
        best = level_blocks.block_times.cheapest_split(numbers.astype(np.int64))
        low_bits = best.low_bits
    low = np.ascontiguousarray(numbers & np.uint64((1 << low_bits) - 1))
    room = np.zeros(8 * len(numbers) + READ_AHEAD, np.uint8)
    length = _LIBRARY.packw(
        _pointer(low), _long(len(numbers)), low_bits, _pointer(room)
    )
    high = numbers >> np.uint64(low_bits)
    in_a_byte = np.minimum(high, IN_ONE_BYTE).astype(np.uint8).tobytes()
    larger = _to_groups(high[high >= IN_ONE_BYTE])
    head = SPLIT_HEAD.pack(low_bits, length)
    lows = room[:length].tobytes()
    return head + pack_bytes(in_a_byte) + pack_bytes(larger) + lows


def _from_two_parts(buffer, at, count):
    low_bits, length = SPLIT_HEAD.unpack_from(buffer, at)
    at += SPLIT_HEAD.size
    in_a_byte, at = unpack_bytes(buffer, at)
    larger, at = unpack_bytes(buffer, at)
    if len(in_a_byte) != count or low_bits > MOST_LOW_BITS:
        raise ValueError(DAMAGED)
    if at + length > len(buffer):
        raise ValueError(DAMAGED)
    high = np.frombuffer(in_a_byte, np.uint8).astype(np.uint64)
    is_larger = high >= IN_ONE_BYTE
    high[is_larger] = _from_groups(larger, int(is_larger.sum()))
    raw = bytes(buffer[at : at + length]) + bytes(8)
    lows = np.frombuffer(raw, np.uint8).astype(np.uint64)
    begins = np.arange(count, dtype=np.int64) * low_bits
    byte = begins >> 3
    if count and byte[-1] + 3 >= len(lows):
        raise ValueError(DAMAGED)
    four_bytes = np.zeros(count, np.uint64)
    for i in range(4):
        four_bytes |= lows[byte + i] << np.uint64(8 * i)
    low = four_bytes >> (begins & 7).astype(np.uint64)
    low &= np.uint64((1 << low_bits) - 1)
    return high << np.uint64(low_bits) | low, at + length


def _in_groups(numbers):
    return pack_bytes(_to_groups(numbers))


STORE = {
    SEVEN_BIT_GROUPS: _in_groups,
    QUARTER_OCTAVES: _in_quarter_octaves,
    SPLIT_IN_TWO: _split_in_two,
}


def _ways_for(numbers):
    """List the ways that can store these numbers."""
    if not len(numbers):
        return [SEVEN_BIT_GROUPS]
    if int(numbers.max()) >= END_OF_QUARTERS:
        return [SEVEN_BIT_GROUPS, SPLIT_IN_TWO]
    return list(STORE)


def _pack_in(how, numbers):
    return INTEGERS_HEAD.pack(len(numbers), how) + STORE[how](numbers)


def pack_integers(numbers):
    """Store whole numbers that are not negative in the shortest of three ways.

    Parameters
    ----------
    numbers : array_like of int
        The numbers, below 2**64.

    Returns
    -------
    bytes
        How many there are, which way it was, and the stored numbers.
    """
    numbers = np.ascontiguousarray(numbers, np.uint64)
    return min((_pack_in(how, numbers) for how in _ways_for(numbers)), key=len)


def unpack_integers(buffer, at):
    """Read what `pack_integers` has stored.

    Parameters
    ----------
    buffer : bytes-like
        Where it stands.
    at : int
        Where it begins.

    Returns
    -------
    tuple of (numpy.ndarray of uint64, int)
        The numbers, and the place behind them in the buffer.

    Raises
    ------
    ValueError
        If the bytes are damaged.
    """
    count, how = INTEGERS_HEAD.unpack_from(buffer, at)
    at += INTEGERS_HEAD.size
    if how == SEVEN_BIT_GROUPS:
        raw, at = unpack_bytes(buffer, at)
        return _from_groups(raw, count), at
    if how == QUARTER_OCTAVES:
        return _from_quarter_octaves(buffer, at, count)
    if how == SPLIT_IN_TWO:
        return _from_two_parts(buffer, at, count)
    raise ValueError(DAMAGED)


# ---- numbers made small


def to_zigzag(numbers):
    """Turn 0, -1, 1, -2, 2 into 0, 1, 2, 3, 4, so that small ones stay small."""
    numbers = np.asarray(numbers, np.int64)
    return numbers << 1 ^ numbers >> 63


def from_zigzag(numbers):
    """Undo `to_zigzag`, for an array of uint64."""
    signs = -(numbers & np.uint64(1)).astype(np.int64)
    # In one line, NumPy writes the result over the halves and needs no further memory.
    return (numbers >> np.uint64(1)).astype(np.int64) ^ signs


def to_recent_places(values):
    """Replace each value by its place in the list of the values seen last.

    Parameters
    ----------
    values : iterable of int
        The values.

    Returns
    -------
    tuple of (list of int, list of int)
        For each value 0 if it is new, else 1 + its place, and then the new ones.
    """
    recent, places, new = [], [], []
    for value in values:
        try:
            place = recent.index(value)
            places.append(place + 1)
            del recent[place]
        except ValueError:
            places.append(0)
            new.append(value)
            del recent[RECENT_VALUES - 1 :]
        recent.insert(0, value)
    return places, new


def from_recent_places(places, new):
    """Undo `to_recent_places`.

    Parameters
    ----------
    places, new : sequence of int
        What it returned.

    Returns
    -------
    list of int
        The values.

    Raises
    ------
    ValueError
        If a place is not in the list, or the number of new values is wrong.
    """
    recent, values = [], []
    waiting = iter(new)
    for place in places:
        if place > len(recent):
            raise ValueError(DAMAGED)
        if place:
            value = recent.pop(place - 1)
        else:
            value = next(waiting, None)
            if value is None:
                raise ValueError(DAMAGED)
            del recent[RECENT_VALUES - 1 :]
        recent.insert(0, value)
        values.append(value)
    if next(waiting, None) is not None:
        raise ValueError(DAMAGED)
    return values


# ---- a column of a table


def _pieces(numbers):
    """Take pieces from all over a long column."""
    starts = np.linspace(0, len(numbers) - NUMBERS_IN_A_PIECE, PIECES).astype(np.int64)
    return np.concatenate([numbers[i : i + NUMBERS_IN_A_PIECE] for i in starts])


def pack_column(numbers):
    """Store a column as its numbers or as its steps, in one of three ways.

    Trade numbers are large, but the step from one to the next is small, so a column can
    be much shorter as its steps. Of a long column, all six choices are tried on pieces,
    and only the shortest is made of the whole column. The pieces can mislead. The
    result is then longer than it could be, but it is never wrong.

    Parameters
    ----------
    numbers : array_like of int
        The column, with numbers that fit into 64 bits with a sign.

    Returns
    -------
    bytes
        `AS_NUMBERS` or `AS_STEPS`, and then what `pack_integers` gives.

    Examples
    --------
    The steps of a counter are all 1, so ten thousand numbers take 37 bytes:

    >>> len(pack_column(np.arange(10_000) + 7_000_000))
    37
    """
    numbers = np.asarray(numbers, np.int64)
    steps = np.diff(numbers, prepend=np.int64(0))
    choices = []
    for mark, column in ((AS_NUMBERS, numbers), (AS_STEPS, steps)):
        codes = to_zigzag(column).astype(np.uint64)
        choices += [(mark, how, codes) for how in _ways_for(codes)]
    if len(numbers) <= PIECES * NUMBERS_IN_A_PIECE:
        return min(
            (mark + _pack_in(how, codes) for mark, how, codes in choices), key=len
        )
    mark, how, codes = min(choices, key=_length_of_pieces)
    return mark + _pack_in(how, codes)


def _length_of_pieces(choice):
    _, how, codes = choice
    return len(STORE[how](_pieces(codes)))


def unpack_column(buffer, at):
    """Read what `pack_column` has stored.

    Parameters
    ----------
    buffer : bytes-like
        Where it stands.
    at : int
        Where it begins.

    Returns
    -------
    tuple of (numpy.ndarray of int64, int)
        The numbers, and the place behind them in the buffer.

    Raises
    ------
    ValueError
        If the bytes are damaged.
    """
    mark = bytes(buffer[at : at + 1])
    codes, end = unpack_integers(buffer, at + 1)
    numbers = from_zigzag(codes)
    if mark == AS_STEPS:
        return np.cumsum(numbers), end
    if mark == AS_NUMBERS:
        return numbers, end
    raise ValueError(DAMAGED)
