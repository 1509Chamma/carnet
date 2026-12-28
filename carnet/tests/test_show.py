import json

import pytest

import carnet
from carnet.__main__ import main
from carnet.show import first_lines

TABLE = {'price': [100.25, 100.3, 99.5], 'size': [7, 12, 0]}


def recording(n_lines, symbol='BTCUSDT'):
    """Lines as Bybit sends them, one second apart."""
    lines = []
    for number in range(n_lines):
        data = {'s': symbol, 'b': [['100.5', '1']], 'a': [], 'u': number, 'seq': number}
        message = {
            'topic': f'orderbook.50.{symbol}',
            'type': 'delta',
            'ts': 1_700_000_000_000 + 1000 * number,
            'data': data,
            'cts': 1_700_000_000_000 + 1000 * number,
        }
        received = 1_700_000_000_000_000_000 + 1_000_000_000 * number
        line = {'recv_ns': received, 'msg': message}
        lines.append(json.dumps(line, separators=(',', ':')))
    return lines


def pack(lines):
    return carnet.pack('\n'.join(lines).encode() + b'\n')


def test_a_table_is_shown_under_the_names_of_its_columns():
    assert first_lines(carnet.write(TABLE)) == [
        ' price  size',
        '100.25     7',
        ' 100.3    12',
        '  99.5     0',
    ]


def test_the_last_line_says_how_many_rows_are_not_shown():
    file = carnet.write({'price': range(2000)})
    assert first_lines(file, count=1) == ['price', '    0', '... 1,999 more']


def test_nothing_is_left_when_every_row_is_shown():
    assert first_lines(carnet.write(TABLE), count=3)[-1] == '  99.5     0'


def test_a_table_without_rows():
    assert first_lines(carnet.write({'price': []})) == ['price']


def test_a_recording_is_shown_as_it_was_received():
    lines = recording(3, symbol='X')
    shown = first_lines(pack(lines), count=2)
    assert shown == [line[:160] + '...' for line in lines[:2]] + ['... 1 more']


def test_the_command_prints_as_many_rows_as_asked(tmp_path, capsys):
    path = tmp_path / 'book.carnet'
    carnet.write(TABLE, path)
    main(['show', str(path), '--rows', '1'])
    assert capsys.readouterr().out == ' price  size\n100.25     7\n... 2 more\n'


@pytest.mark.parametrize('rows', ['0', '-1', 'ten'])
def test_a_number_of_rows_that_is_none(rows, capsys):
    with pytest.raises(SystemExit):
        main(['show', 'book.carnet', '--rows', rows])
    assert f'{rows} is not a number of rows' in capsys.readouterr().err


def test_a_file_that_is_not_there(tmp_path):
    with pytest.raises(SystemExit, match='No such file'):
        main(['show', str(tmp_path / 'none.carnet')])


def test_a_file_of_another_kind(tmp_path):
    path = tmp_path / 'text.carnet'
    path.write_text('price,size')
    with pytest.raises(SystemExit, match='not a carnet file'):
        main(['show', str(path)])
