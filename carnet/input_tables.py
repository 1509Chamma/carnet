"""Take the columns out of a table that is to be written.

NumPy has no whole number that means "missing". So when pandas or Polars hands over a
column with a gap in it, the whole numbers become floats, and a float holds only the
first 53 bits of a number. The functions here refuse such a table, and every other one
that would not come back as it was.
"""

import numpy as np

INTEGER_KINDS = 'iu'  # with a sign and without, in NumPy's letters

MISSING = (
    'column %r has %d missing value(s), which Carnet cannot store: NumPy would turn '
    'whole numbers into floats and lose digits. Fill them first, and mark them in a '
    'column of their own if you need to know where they were'
)
INDEX = (
    'Carnet does not store the index of a DataFrame, and this one is not just 0, 1, '
    '2, ...: call df.reset_index() to keep it as a column, or '
    'df.reset_index(drop=True) to leave it out'
)


def _is_from_pandas_alone(column):
    """Whether NumPy lacks the type of a pandas column, such as Int64 with a big I."""
    return hasattr(column, 'isna') and not isinstance(column.dtype, np.dtype)


def _count_missing(column):
    """Count the gaps in a column. NaN is none: it is a float like any other."""
    if isinstance(column, np.ma.MaskedArray):
        return np.ma.count_masked(column)
    if _is_from_pandas_alone(column):
        return int(column.isna().sum())
    count = getattr(column, 'null_count', 0)  # a method in Polars, a number in PyArrow
    if callable(count):
        return count()
    return count


def _to_numpy(name, column):
    count = _count_missing(column)
    if count:
        raise ValueError(MISSING % (name, count))
    if _is_from_pandas_alone(column):
        return column.to_numpy()
    return np.asarray(column)


def _counts_rows(index):
    """Whether an index is the one that pandas gives to every new table."""
    if index.name is not None or index.nlevels > 1:
        return False
    if not len(index):
        return True
    if hasattr(index, 'step'):  # a RangeIndex knows its numbers without making them
        return index.start == 0 and index.step == 1
    if index.dtype.kind not in INTEGER_KINDS:
        return False
    return np.array_equal(index, np.arange(len(index)))


def _refuse_index(index):
    if not _counts_rows(index):
        raise ValueError(INDEX)


def _refuse_names(names):
    """Refuse names that are not text."""
    for name in names:
        if not isinstance(name, str):
            raise ValueError(
                'the name of a column must be text, and %r is not' % (name,)
            )


def _refuse_two_of_one_name(names):
    if not names.is_unique:
        twice = names[names.duplicated()][0]
        raise ValueError('two columns have the name %r' % twice)


def columns_of(table):
    """Give the columns of a table as NumPy arrays.

    Parameters
    ----------
    table : pandas.DataFrame, polars.DataFrame or dict of array_like
        The table.

    Returns
    -------
    dict of str to numpy.ndarray
        The columns by name, in their order.

    Raises
    ------
    ValueError
        If the table holds something that would not come back: a missing value, an index
        other than 0, 1, 2, ..., or a name that is not text or stands there twice.
    TypeError
        If it is not a table.
    """
    if isinstance(table, dict):
        columns = table
    elif hasattr(table, 'get_column'):  # Polars
        columns = {name: table.get_column(name) for name in table.columns}
    elif hasattr(table, 'columns') and hasattr(table, 'index'):  # pandas
        _refuse_two_of_one_name(table.columns)
        _refuse_index(table.index)
        columns = {name: table[name] for name in table.columns}
    else:
        raise TypeError('expected a pandas or Polars DataFrame or a dict of arrays')
    _refuse_names(columns)
    return {name: _to_numpy(name, column) for name, column in columns.items()}
