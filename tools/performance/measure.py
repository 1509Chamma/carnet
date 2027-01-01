"""Measure one version of carnet on one table, in a process of its own.

`compare.py` starts this file with the Python that has the version installed. It prints
one line of JSON for each thing it has measured.
"""

import json
import os
import sys
import tempfile
import time
from functools import partial
from pathlib import Path

import numpy as np

import carnet

MINUTE = 60 * 1_000_000_000
REPEATS = 4
LONGEST = 2.0  # seconds for the repeats of one operation, if there was one at least
WATCHED = 1.5  # seconds that each operation goes on for while somebody watches
KILOBYTE = 1024
# The kernel keeps the most memory that a process has ever had. Writing this number to
# the file `clear_refs` of the process sets it back to what the process has now. The
# other numbers, 1 to 4, do other things (`man proc_pid_clear_refs`).
SET_PEAK_BACK = '5'


def _peak_memory():
    """Give the most memory that this process has had since `_forget_peak`, in bytes."""
    status = Path('/proc/self/status').read_text()
    return int(status.split('VmHWM:')[1].split()[0]) * KILOBYTE


def _forget_peak():
    """Start again with `_peak_memory`, so that only what comes now counts."""
    Path('/proc/self/clear_refs').write_text(SET_PEAK_BACK)


def _operations(table, path):
    """Give what a user does with a file, as functions without arguments."""
    clock = 'ts_recv'
    if 'ts' in table:
        clock = 'ts'
    start = int(table[clock][len(table[clock]) // 2])
    return {
        'write': lambda: carnet.write(table, path),
        'read everything': lambda: carnet.read(path),
        'read one minute': lambda: carnet.read(path, start=start, end=start + MINUTE),
    }


def _in_a_copy(function):
    """Call a function in a copy of this process and give what it returns.

    An operation leaves traces in its process. Memory it has given back is there for
    the next one, which then seems to need none. And where a large table was written,
    reading it can be twice as fast, because the memory of the writer is still at hand.
    Most programs only read, so here each operation starts without the others' traces.
    """
    result, answer = os.pipe()
    copy = os.fork()
    if copy == 0:
        os.write(answer, json.dumps(function()).encode())
        os._exit(0)
    os.close(answer)
    os.waitpid(copy, 0)
    with os.fdopen(result) as opened:
        return json.loads(opened.read())


def _memory_of(operation):
    """Give the most memory that an operation needs beside what was there before it."""
    _forget_peak()
    before = _peak_memory()
    operation()
    return _peak_memory() - before


def _times_of(operation):
    times = []
    while len(times) < REPEATS and sum(times) < LONGEST:
        begin = time.perf_counter()
        operation()
        times.append(time.perf_counter() - begin)
    return times


def _check(table, path):
    """Fail if the file does not give the table back. A wrong file is no fast file."""
    back = carnet.read(path)
    for name, column in table.items():
        np.testing.assert_array_equal(back[name], column, err_msg=name)


def _measure(table, path):
    carnet.write({name: column[:100] for name, column in table.items()})  # to warm up
    for name, operation in _operations(table, path).items():
        memory = _in_a_copy(partial(_memory_of, operation))
        times = _in_a_copy(partial(_times_of, operation))
        print(json.dumps({'operation': name, 'times': times, 'memory': memory}))
    _check(table, path)
    print(json.dumps({'size': os.path.getsize(path)}))


def _be_watched(table, path):
    """Repeat each operation for a while and say when, so that somebody can watch."""
    carnet.write(table, path)
    for name, operation in _operations(table, path).items():
        begin = time.monotonic()
        while time.monotonic() < begin + WATCHED:
            operation()
        print(json.dumps({'operation': name, 'from': begin, 'to': time.monotonic()}))


def main():
    """Run ``measure.py TABLE.npz`` or ``measure.py TABLE.npz watched``."""
    with np.load(sys.argv[1]) as columns:
        table = {name: columns[name] for name in columns.files}
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'table.carnet')
        if 'watched' in sys.argv[2:]:
            _be_watched(table, path)
        else:
            _measure(table, path)


if __name__ == '__main__':
    main()
