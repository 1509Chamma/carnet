import errno
import os

import pytest

import carnet
from carnet import _whole_file
from carnet._whole_file import write_whole_file

TABLE = {'price': [100, 101, 99]}


@pytest.fixture
def steps(monkeypatch):
    """The syncs and renames that happen, in order."""
    seen = []
    real_sync, real_replace = os.fsync, os.replace

    def sync(handle):
        is_folder = os.path.isdir(f'/proc/self/fd/{handle}')
        seen.append('sync folder' if is_folder else 'sync file')
        real_sync(handle)

    def replace(old, new):
        seen.append('rename')
        real_replace(old, new)

    monkeypatch.setattr(os, 'fsync', sync)
    monkeypatch.setattr(os, 'replace', replace)
    return seen


@pytest.mark.skipif(not os.path.isdir('/proc/self/fd'), reason='needs Linux')
def test_the_file_is_on_the_disk_before_its_name(tmp_path, steps):
    carnet.write(TABLE, tmp_path / 'a.carnet')
    assert steps == ['sync file', 'rename', 'sync folder']


def test_a_name_without_a_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_whole_file('a.carnet', b'new')
    assert (tmp_path / 'a.carnet').read_bytes() == b'new'
    assert os.listdir(tmp_path) == ['a.carnet']


def test_the_old_file_stays_when_the_disk_reports_an_error(tmp_path, monkeypatch):
    path = tmp_path / 'a.carnet'
    path.write_bytes(b'old')

    def broken(handle):
        raise OSError(errno.EIO, 'the disk is broken')

    monkeypatch.setattr(os, 'fsync', broken)
    with pytest.raises(OSError, match='the disk is broken'):
        write_whole_file(path, b'new')
    assert path.read_bytes() == b'old'


def test_a_leftover_is_kept_when_asked(tmp_path):
    leftover = tmp_path / ('a.carnet' + _whole_file.TEMPORARY_ENDING)
    leftover.write_bytes(b'somebody else')
    with pytest.raises(FileExistsError):
        write_whole_file(tmp_path / 'a.carnet', b'new', take_over=False)
    assert leftover.read_bytes() == b'somebody else'


@pytest.mark.skipif(os.name != 'posix', reason='only there are folders synced')
def test_a_file_system_that_cannot_sync_folders(tmp_path, monkeypatch):
    real_sync = os.fsync

    def no_folders(handle):
        if os.path.isdir(f'/proc/self/fd/{handle}'):
            raise OSError(errno.EINVAL, 'not for folders')
        real_sync(handle)

    monkeypatch.setattr(os, 'fsync', no_folders)
    write_whole_file(tmp_path / 'a.carnet', b'new')
    assert (tmp_path / 'a.carnet').read_bytes() == b'new'


def test_a_name_that_cannot_be_given(tmp_path):
    """A folder of that name is in the way, which every system refuses with an error."""
    (tmp_path / 'a.carnet').mkdir()
    with pytest.raises(OSError):
        write_whole_file(tmp_path / 'a.carnet', b'new')
    assert (tmp_path / 'a.carnet').is_dir()


def test_an_older_file_is_replaced(tmp_path):
    path = tmp_path / 'a.carnet'
    path.write_bytes(b'old')
    write_whole_file(path, b'new')
    assert path.read_bytes() == b'new'
    assert os.listdir(tmp_path) == ['a.carnet']
