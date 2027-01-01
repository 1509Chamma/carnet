"""Tables that would not come back as they were are refused."""

import numpy as np
import pandas as pd
import pytest

import carnet

LARGE = 1548858600000000123  # a float keeps 1548858600000000000 of it


def refused(table, words):
    with pytest.raises(ValueError, match=words):
        carnet.write(table)


def test_a_missing_value_in_pandas():
    column = pd.array([LARGE, None, 3], 'Int64')
    refused(pd.DataFrame({'a': column}), r"column 'a' has 1 missing value")


@pytest.mark.parametrize('column', [[LARGE, None], [1.5, None], [True, None]])
def test_a_missing_value_in_polars(column):
    pl = pytest.importorskip('polars')
    table = pl.DataFrame({'a': column})
    refused(table, r"column 'a' has 1 missing value")
    refused({'a': table['a']}, r"column 'a' has 1 missing value")


def test_a_missing_value_in_a_dict():
    pa = pytest.importorskip('pyarrow')
    for column in (
        np.ma.masked_array([1, 2, 3], [0, 1, 0]),
        pd.Series([LARGE, None], dtype='Int64'),
        pa.array([LARGE, None]),
    ):
        refused({'a': column}, r"column 'a' has 1 missing value")


def test_a_column_that_could_have_missing_values_but_has_none():
    table = pd.DataFrame({'a': pd.array([LARGE, 2], 'Int64')})
    assert carnet.read(carnet.write(table))['a'].tolist() == [LARGE, 2]


@pytest.mark.parametrize(
    'index',
    [
        pd.date_range('2026-01-01', periods=3),
        pd.RangeIndex(3, name='row'),
        pd.RangeIndex(1, 4),
        pd.RangeIndex(0, 6, 2),
        pd.MultiIndex.from_tuples([(0, 0), (0, 1), (1, 0)]),
    ],
    ids=['times', 'named', 'starts at 1', 'every second', 'two levels'],
)
def test_an_index_that_says_something(index):
    refused(pd.DataFrame({'a': [1, 2, 3]}, index=index), 'reset_index')


@pytest.mark.parametrize('index', [None, [0, 1, 2], pd.RangeIndex(3)])
def test_an_index_that_only_counts_and_nan_are_kept(index):
    table = pd.DataFrame({'a': [1.5, np.nan, 2.0]}, index=index)
    assert carnet.read_pandas(carnet.write(table)).equals(table)


def test_an_empty_table_after_a_filter():
    table = pd.DataFrame({'a': [1, 2]}).query('a > 5')
    assert len(carnet.read_pandas(carnet.write(table))) == 0


def test_names():
    refused(pd.DataFrame([[1, 2]], columns=['a', 'a']), "two columns have the name 'a'")
    refused(pd.DataFrame({0: [1, 2]}), 'must be text')
    refused({0: [1, 2]}, 'must be text')


def test_something_that_is_no_table():
    with pytest.raises(TypeError, match='expected a pandas or Polars DataFrame'):
        carnet.write([1, 2, 3])
