import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from rastack import data, features


def posts(rows):
    return pd.DataFrame(rows, columns=['Date', 'Media', 'Author', 'Sentiment']).assign(
        Date=lambda d: pd.to_datetime(d['Date']))


def test_account_class_from_own_posts():
    # a: 2 pos 1 neg -> m = 1/3 > 0.15 positive; b: 1 pos 1 neg -> m = 0 neutral; same handle on two platforms
    p = posts([('2026-11-01 01:00', 'Twitter', '@a', 'positive'), ('2026-11-01 02:00', 'Twitter', 'A', 'positive'),
               ('2026-11-01 03:00', 'Twitter', 'a', 'negative'), ('2026-11-01 01:00', 'Twitter', 'b', 'positive'),
               ('2026-11-01 02:00', 'Twitter', 'b', 'negative'), ('2026-11-01 02:00', 'Tiktok', 'b', 'negative')])
    u = features.author_units(p).set_index('Account')['Sentiment']
    assert u.to_dict() == {'Tiktok|b': 'negative', 'Twitter|a': 'positive', 'Twitter|b': 'neutral'}


def test_threshold_exactly_neutral():
    assert list(features.classify(np.array([0.15, -0.15, 0.16]))) == ['neutral', 'neutral', 'positive']


def test_bins_nan_m_but_zero_counts():
    p = posts([('2026-11-01 01:00', 'Twitter', f'u{i}', 'positive') for i in range(8)]
              + [('2026-11-01 07:00', 'Twitter', 'x', 'negative')])
    grid = features.make_grid('2026-11-01', '2026-11-01 18:00', '6h')
    b = features.bin_accounts(p, grid, min_active=7)
    assert b['active'].tolist() == [8, 1, 0]
    assert b['m'].iloc[0] == 1 and b['m'].iloc[1:].isna().all()


def test_gamma_default_is_raw():
    c = pd.DataFrame({'positive': [2], 'neutral': [0], 'negative': [2]})
    assert features.order_param(c).iat[0] == 0
    assert abs(features.order_param(c, gamma=1.11).iat[0] - (2 - 2.22) / 4) < 1e-12


def test_freq_rule():
    assert features.pick_freq('2026-11-01', '2026-11-08') == '6h'
    assert features.pick_freq('2026-10-16', '2026-11-15') == '12h'
    assert features.pick_freq('2026-08-01', '2026-11-01') == '1D'


def test_keyword_mask_rules():
    df = pd.DataFrame({'Text': ['soal Pengalfaan target', 'dialfa lagi', 'alfaan', 'beta gamma', None]})
    m = lambda **k: data.keyword_mask(df, **k).tolist()
    assert m(keywords=['pengalfaan', 'alfa']) == [True, False, True, False, False]       # word start only
    assert m(keywords=['alfa'], exact_word=True) == [False] * 5                           # whole word
    assert m(keywords=['beta', 'gamma'], min_hits=2) == [False, False, False, True, False]
    assert m(keywords=['pengalfaan', 'dialfa'], required=['target']) == [True, False, False, False, False]


def _xlsx(path, rows):
    head = pd.DataFrame([['search term'] + [None] * 5,
                         ['Date', 'Media', 'Author', 'Sentiment', 'Mentions', 'Link']])
    body = pd.DataFrame(rows)
    pd.concat([head, body]).to_excel(path, header=False, index=False)


def test_load_keeps_every_raw_row():
    row = ['2026-11-01 01:00:00', 'Media Mainstream', 'kompas.com', 'Positive', 'teks', 'http://k/1']
    other = ['2026-11-01 01:00:00', 'Article', 'kompas.com', 'Neutral', 'teks', 'http://k/1']
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / 'a.xlsx', Path(d) / 'b.xlsx'
        _xlsx(a, [row, row, other])
        _xlsx(b, [row, ['2026-11-01 02:00:00', 'Myspace', 'x', 'positive', 't', 'l'],
                  ['2026-11-01 03:00:00', 'Twitter', 'ana', 'negative', 't', 'l']])
        df, st = data.load([a, b])
        lean, st2 = data.load([a, b], news=False)                  # the user excluded News at the gate
    assert len(df) == 5 and st['dropped_unknown_platform'] == 1     # repeats kept, within and across files
    assert set(df['Media']) == {'News', 'Twitter'} and set(df['Sentiment']) == {'positive', 'neutral', 'negative'}
    assert lean['Media'].tolist() == ['Twitter'] and st2['dropped_news'] == 4 and st2['kept'] == 1


def test_last_bin_rule():
    g = features.data_grid('2026-11-02 00:10', '2026-11-08 20:00', '6h')       # 18:00 bin 33% filled: dropped
    assert g[-1] == pd.Timestamp('2026-11-08 12:00')
    g = features.data_grid('2026-11-02 00:10', '2026-11-08 23:54:13', '1h')    # 23:00 bin 90% filled: kept
    assert g[-1] == pd.Timestamp('2026-11-08 23:00')
    g = features.data_grid('2026-11-02 00:10', '2026-11-09 00:00', '6h')       # lone post at midnight: dropped
    assert g[-1] == pd.Timestamp('2026-11-08 18:00')
    g = features.data_grid('2026-11-02 00:10', '2026-11-08 20:00', '1D')       # daily: partial last day kept
    assert g[-1] == pd.Timestamp('2026-11-08')


def test_sheet_names_short_and_unique():
    from rastack.analyze import sheet
    used = set()
    names = [sheet('Isu A dengan Judul yang Panjang Sekali', k, used) for k in ('akun', 'topik', 'topik_bin')]
    names.append(sheet('Isu A dengan Judul yang Panjang Sekali', 'akun', used))
    assert all(len(n) <= 31 for n in names) and len(set(names)) == 4


def test_gaps_finds_empty_days():
    d = pd.to_datetime(['2026-05-01 10:00', '2026-05-02 09:00', '2026-05-06 01:00'])
    assert features.gaps(d) == [(pd.Timestamp('2026-05-03'), pd.Timestamp('2026-05-05'), 3)]
    assert features.gaps(d[:2]) == []
