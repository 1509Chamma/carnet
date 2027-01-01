import pytest

import carnet
from carnet import frames


def test_a_column_stored_in_an_unknown_way_is_refused(monkeypatch):
    monkeypatch.setattr(frames, '_as_ints', lambda column: (column, 0, 'fractions'))
    monkeypatch.setattr(frames, '_check_back', lambda *_: None)
    file = carnet.write({'a': [1, 2, 3]})
    with pytest.raises(ValueError, match="'fractions'.*a newer version of carnet"):
        carnet.read(file)
