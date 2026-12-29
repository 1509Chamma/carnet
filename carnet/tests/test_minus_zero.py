import numpy as np
import pytest

import carnet
from carnet import frames

LEVELS = {
    'ts_recv': np.array([10, 20, 30]),
    'ts_exch': np.array([9, 19, 29]),
    'msg': np.array([0, 1, 2]),
    'side': np.array([1, -1, 1]),
    'price': np.array([100.25, 100.5, 100.25]),
    'size': np.array([1.5, 2.0, 0.0]),
}


def signs(column):
    return np.signbit(column).tolist()


@pytest.mark.parametrize('kind', ['f2', 'f4', 'f8'])
def test_a_plain_column_keeps_its_minus_zeros(kind):
    column = np.array([0.0, -0.0, 0.5, -0.5], kind)
    back = carnet.read(carnet.write({'change': column}))['change']
    assert back.dtype == column.dtype
    assert back.tolist() == column.tolist()
    assert signs(back) == [False, True, False, True]


def test_an_extra_column_beside_price_levels_keeps_them():
    file = carnet.write({**LEVELS, 'change': np.array([0.5, -0.0, 0.0])})
    assert frames.meta(file)['layout'] == 'levels'
    assert signs(carnet.read(file)['change']) == [False, True, False]


def test_a_size_of_minus_zero_is_kept_in_plain_columns():
    size = np.array([1.5, 2.0, -0.0])
    with pytest.warns(UserWarning, match='minus zero'):
        file = carnet.write({**LEVELS, 'size': size})
    meta = frames.meta(file)
    assert signs(carnet.read(file)['size']) == [False, False, True]
    assert meta['layout'] == 'columns'
    assert 'minus zero' in meta['note']


def test_the_advice_of_the_warning_works():
    size = np.array([1.5, 2.0, -0.0])
    file = carnet.write({**LEVELS, 'size': size + 0.0})
    assert frames.meta(file)['layout'] == 'levels'


@pytest.mark.parametrize('other', [np.nan, 1 / 3])
def test_no_warning_if_the_sizes_would_not_fit_anyway(other, recwarn):
    file = carnet.write({**LEVELS, 'size': np.array([other, 2.0, -0.0])})
    assert 'exact decimals' in frames.meta(file)['note']
    assert not recwarn.list


def test_zeros_without_a_sign_are_still_stored_as_decimals():
    description = frames.meta(carnet.write({'a': [0.0, 0.25]}))
    assert description['extra']['a'][:2] == [2, 'dec']


def test_the_check_after_writing_sees_a_lost_sign(monkeypatch):
    monkeypatch.setattr(frames, '_has_minus_zero', lambda numbers: False)
    with pytest.raises(RuntimeError, match='does not read back exactly'):
        carnet.write({'change': [-0.0, 0.5]})
