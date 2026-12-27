"""Put a new file on the disk in such a way that its name never leads to half of it."""

import errno
import os

TEMPORARY_ENDING = '.part'

# What a file system answers that cannot sync a folder, as some network drives do.
_FOLDER_SYNC_UNKNOWN = (errno.EINVAL, errno.ENOTSUP)


def _sync_folder(folder):
    """Ask the system to put the names in a folder on the disk.

    Windows has no such call, and there a rename needs none.
    """
    if os.name != 'posix':
        return
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    except OSError as error:
        if error.errno not in _FOLDER_SYNC_UNKNOWN:
            raise
    finally:
        os.close(handle)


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
    os.replace(temporary, path)
    _sync_folder(os.path.dirname(path) or os.curdir)
