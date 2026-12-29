import comment
import compare
import pytest
import watch


def line(before, after, measure='time', what='write'):
    return compare.Row(1_000, what, measure, [before], [after])


@pytest.mark.parametrize(
    ('before', 'after', 'verdict'),
    [
        (1.0, 0.5, 'ok'),
        (1.0, 1.1, 'ok'),
        (1.0, 1.2, 'warning'),
        (1.0, 1.4, 'failure'),
        (0.0001, 0.0004, 'ok'),  # four times as long, but far less than a millisecond
    ],
)
def test_a_time_gets_the_right_verdict(before, after, verdict):
    assert line(before, after).verdict == verdict


def test_reading_may_lose_less_than_writing():
    assert line(1.0, 1.12).verdict == 'ok'
    assert line(1.0, 1.12, what='read everything').verdict == 'warning'
    assert line(1.0, 1.28).verdict == 'warning'
    assert line(1.0, 1.28, what='read one minute').verdict == 'failure'


def test_a_file_may_hardly_grow():
    assert line(1_000_000, 1_000_500, 'size').verdict == 'ok'
    assert line(1_000_000, 1_005_000, 'size').verdict == 'warning'
    assert line(1_000_000, 1_030_000, 'size').verdict == 'failure'


def conclusion(monkeypatch, text):
    monkeypatch.setenv('PULL_REQUEST', 'an address')
    monkeypatch.setattr(compare, '_text_of_pull_request', lambda: text)
    return compare._conclusion([line(1.0, 9.0)])


def test_a_large_loss_fails_without_a_reason(monkeypatch):
    assert conclusion(monkeypatch, 'Fixes a bug.')[1]
    assert conclusion(monkeypatch, 'Performance: sorry')[1]


def test_a_large_loss_passes_with_a_reason_however_large(monkeypatch):
    text = 'Fixes a bug.\n\nPerformance: the version before lost rows'
    words, fails = conclusion(monkeypatch, text)
    assert 'the version before lost rows' in words
    assert not fails


def test_a_curve_goes_from_zero_to_the_largest():
    assert watch.curve([0, 1, 2, 4]) == '\u2581\u2583\u2585\u2588'


def results(kind, *lines):
    rows = [
        {
            'rows': 1_000,
            'what': what,
            'measure': 'time',
            'before': '1 ms',
            'after': '2 ms',
            'change': change,
            'verdict': verdict,
        }
        for what, change, verdict in lines
    ]
    return {'kind': kind, 'words': '', 'lines': rows}


def test_a_comment_starts_with_the_worst():
    good = results('stock', ('write', 0.01, 'ok'))
    bad = results(
        'crypto', ('write', 1.0, 'failure'), ('read everything', 0.2, 'warning')
    )
    text = comment.comment([good, bad], 'an address')
    assert 'much worse' in text.splitlines()[0]
    assert '**crypto, 1,000 rows: write, time** +100.0%' in text
    assert '| write, time | +1.0% | +100.0% ❌ |' in text
    assert 'nothing got worse' in comment.comment([good], 'an address').splitlines()[0]
