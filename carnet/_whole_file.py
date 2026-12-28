"""Put a new file on the disk in such a way that its name never leads to half of it."""

import ctypes
import errno
import os

TEMPORARY_ENDING = '.part'

# What a file system answers that cannot sync a folder, as some network drives do.
_FOLDER_SYNC_UNKNOWN = (errno.EINVAL, errno.ENOTSUP)

# Two options of the Windows call MoveFileExW, under the names Microsoft gives them.
_MOVEFILE_REPLACE_EXISTING = 0x1
_MOVEFILE_WRITE_THROUGH = 0x8


def _sync_folder(folder):
    """Put the names in a folder on the disk, where a program can open a folder."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    except OSError as error:
        if error.errno not in _FOLDER_SYNC_UNKNOWN:
            raise
    finally:
        os.close(handle)


def _rename_on_windows(old, new):
    """Rename a file and return when Windows says that the new name is on the disk.

    Python cannot open a folder there, so there is nothing to sync afterwards. Windows
    waits inside the rename instead, which `os.replace` does not ask it to do.
    """
    move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
    move.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    move.restype = ctypes.c_int
    if not move(old, new, _MOVEFILE_REPLACE_EXISTING | _MOVEFILE_WRITE_THROUGH):
        raise ctypes.WinError(ctypes.get_last_error())


def _rename_on_disk(old, new):
    """Give a file its new name, and return when that name is on the disk."""
    if os.name == 'nt':
        _rename_on_windows(old, new)
    else:
        os.replace(old, new)
        _sync_folder(os.path.dirname(new) or os.curdir)


def write_whole_file(path, data, take_over=True):
    """Write a file so that its name leads to all of it or to what was there before.

    The bytes go to a temporary name first. They are on the disk before the file gets
    its real name, and that name is on the disk before this function returns. So neither
    a killed program nor a power cut can leave an empty or a shortened file, and what
    the data were made from may be deleted afterwards.

    Parameters
    ----------
    path : str or path-like
        The name of the file. An older file of that name is replaced.
    data : bytes
        What the file will hold.
    take_over : bool
        Whether to write over a temporary file that an earlier attempt left behind.
        If False, one that is there raises `FileExistsError`.

    Raises
    ------
    OSError
        If the disk is full or reports an error. The older file, if there was one, is
        then still there.
    """
    path = os.fspath(path)
    temporary = path + TEMPORARY_ENDING
    with open(temporary, 'wb' if take_over else 'xb') as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    _rename_on_disk(temporary, path)
