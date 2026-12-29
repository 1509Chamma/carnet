"""Watch what a process uses while it runs: processor, memory and disk."""

import json
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

EVERY = 0.01  # seconds between two looks
PAGE = 4096
MEGABYTE = 1e6
BARS = '▁▂▃▄▅▆▇█'
BARS_IN_A_LINE = 24


class Look(NamedTuple):
    """What the kernel says of a process at one moment.

    Attributes
    ----------
    at : float
        The moment, in seconds.
    processor : float
        Seconds that all its threads together have run so far.
    memory : float
        Megabytes that it holds.
    disk : float
        Megabytes that it has read and written so far.
    """

    at: float
    processor: float
    memory: float
    disk: float


def _processor_clock(process):
    """Give the number of the clock that runs while any thread of a process runs.

    This is what `clock_getcpuclockid` does in C. The clock counts nanoseconds and keeps
    the time of threads that have ended, which the files in /proc do not.
    """
    return ~process << 3 | 2


def _look(process):
    """Ask the kernel about a process."""
    folder = Path(f'/proc/{process}')
    pages = int((folder / 'statm').read_text().split()[1])
    counts = dict(line.split(': ') for line in (folder / 'io').read_text().splitlines())
    moved = int(counts['rchar']) + int(counts['wchar'])
    return Look(
        time.monotonic(),
        time.clock_gettime(_processor_clock(process)),
        pages * PAGE / MEGABYTE,
        moved / MEGABYTE,
    )


def watch(command):
    """Run a command and look at it every few milliseconds.

    Parameters
    ----------
    command : list of str
        The command. It prints lines of JSON that say when each of its operations ran.

    Returns
    -------
    tuple of (list of Look, list of dict)
        What was seen, and the lines that the command printed.
    """
    looks = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        while process.poll() is None:
            try:
                looks.append(_look(process.pid))
            except (OSError, IndexError):  # it has just ended
                pass
            time.sleep(EVERY)
        printed = process.stdout.read().splitlines()
    return looks, [json.loads(line) for line in printed]


def usage(looks, begin, end):
    """Turn looks into what was used between two moments.

    Parameters
    ----------
    looks : list of Look
        What was seen.
    begin, end : float
        The two moments.

    Returns
    -------
    dict of str to list of float
        ``cores`` in use, ``memory`` in megabytes, and ``disk`` in megabytes a second,
        each from one look to the next.
    """
    seen = [look for look in looks if begin <= look.at <= end]
    pairs = list(zip(seen, seen[1:], strict=False))
    return {
        'cores': [(b.processor - a.processor) / (b.at - a.at) for a, b in pairs],
        'memory': [b.memory for _, b in pairs],
        'disk': [(b.disk - a.disk) / (b.at - a.at) for a, b in pairs],
    }


def curve(values):
    """Draw values over time as a line of bars, from zero to the largest.

    Parameters
    ----------
    values : list of float
        The values.

    Returns
    -------
    str
        The bars. Each is the mean of the values in its share of the time.
    """
    top = max(values, default=0)
    if top <= 0:
        return BARS[0] * min(len(values), BARS_IN_A_LINE)
    count = min(len(values), BARS_IN_A_LINE)
    bars = ''
    for i in range(count):
        part = values[i * len(values) // count : (i + 1) * len(values) // count]
        share = sum(part) / len(part) / top
        bars += BARS[round(share * (len(BARS) - 1))]
    return bars
