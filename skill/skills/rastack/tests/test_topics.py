import numpy as np
import pandas as pd

from rastack import features, text, topics


def posts():
    rows = [('2026-11-01 01:00', 'Twitter', 'a', 'negative', 'alat alfa dibeli aparat'),
            ('2026-11-01 02:00', 'Twitter', 'b', 'negative', 'alat alfa dibeli aparat'),       # repeat: counts twice
            ('2026-11-01 03:00', 'Twitter', 'c', 'positive', 'demo mahasiswa damai'),
            ('2026-11-01 07:00', 'Tiktok', 'a', 'positive', 'demo soal alfa'),               # matches both rules
            ('2026-11-01 08:00', 'Twitter', 'd', 'neutral', 'cuaca cerah')]
    return pd.DataFrame(rows, columns=['Date', 'Media', 'Author', 'Sentiment', 'Text']).assign(
        Date=lambda d: pd.to_datetime(d['Date']), Retweeted=[5, 0, 1, 0, 0])


RULES = [{'label': 'Isu A', 'keywords': ['alfa']}, {'label': 'Demo', 'keywords': ['demo']}]


def test_rules_first_match_and_repeats_count():
    p = posts()
    topic, info = topics.assign_rules(p, RULES)
    assert topic.tolist() == [0, 0, 1, 0, -1]
    assert info['labels'] == {0: 'Isu A', 1: 'Demo'}
    grid = features.make_grid('2026-11-01', '2026-11-01 12:00', '6h')
    s, b = topics.summarize(p, topic, info, grid, min_active=1)
    assert s.index.tolist() == [0, 1, -1]                          # largest first, outside-topic last
    assert s.loc[0, 'posts'] == 3 and s.loc[0, 'posts_negative'] == 2 and s.loc[0, 'unique_texts'] == 2
    assert s.loc[0, 'accounts'] == 3 and s.loc[0, 'negative'] == 2   # Twitter|a, Twitter|b negative; Tiktok|a positive
    assert s.loc[0, 'example_1'] == 'alat alfa dibeli aparat' and s.loc[-1, 'label'].startswith('Lainnya')
    assert b['posts'].sum() == len(p) and b.loc[(grid[1], 0), 'posts'] == 1
    assert abs(b.xs(grid[0])['share'].sum() - 1) < 1e-12


def test_percakapan_bars():
    table = [{'topic': 0, 'label': 'Isu A', 'keywords': 'alfa', 'posts_positive': 5, 'posts_negative': 9},
             {'topic': 1, 'label': '', 'keywords': 'demo, mahasiswa, aparat, dpr', 'posts_positive': 7, 'posts_negative': 0},
             {'topic': 2, 'label': 'Lainnya', 'keywords': 'wkwk', 'posts_positive': 1, 'posts_negative': 2},
             {'topic': 3, 'label': 'Isu A', 'keywords': 'lsp', 'posts_positive': 2, 'posts_negative': 1},
             {'topic': -1, 'label': 'Lainnya (di luar topik)', 'keywords': '', 'posts_positive': 4, 'posts_negative': 3}]
    b = topics.percakapan(table, top=1)
    assert b['positive'] == {'n': 19, 'bars': [['Isu A', 7], ['Lainnya', 12]]}        # same label merged
    assert b['negative'] == {'n': 15, 'bars': [['Isu A', 10], ['Lainnya', 5]]}
    assert topics.percakapan(table)['positive']['bars'][1] == ['demo, mahasiswa, aparat', 7]   # unnamed: keywords


def test_recap_merges_labels_and_skips_lainnya():
    row = lambda t, label, pos, neu, neg, summary='': {'topic': t, 'label': label, 'keywords': 'k', 'summary': summary,
                                                        'posts': pos + neu + neg, 'posts_positive': pos,
                                                        'posts_neutral': neu, 'posts_negative': neg}
    table = [row(0, 'Tersangka', 6, 2, 2, 'Bareskrim menetapkan tersangka.'), row(1, 'Makar', 1, 1, 8),
             row(2, 'Tersangka', 4, 0, 6), row(3, 'Lainnya', 50, 0, 0), row(-1, 'Lainnya (di luar topik)', 9, 9, 9)]
    r = topics.recap(table, 'lengkap')
    assert [x['title'] for x in r] == ['Tersangka', 'Makar']
    assert r[0] == {'title': 'Tersangka', 'positive': 50, 'neutral': 10, 'negative': 40,
                    'text': 'Bareskrim menetapkan tersangka.'}
    assert r[1]['text'] == '' and topics.names(table)[3] == 'Lainnya'


def test_enrich_ids_take_the_largest_topics_by_speed():
    table = [{'topic': t} for t in [4, 0, 7, 1, 2, 3, 5, 6, 8, 9, 10, 11]] + [{'topic': -1}]
    assert topics.enrich_ids(table, 'cepat') == ['4', '0', '7', '1', '2']
    assert len(topics.enrich_ids(table, 'lengkap')) == 10 and '-1' not in topics.enrich_ids(table, 'lengkap')


def test_peaks_a_day_apart_edges_count():
    idx = pd.date_range('2026-11-01', periods=12, freq='6h')
    active = pd.Series([9, 1, 1, 1, 5, 6, 1, 1, 1, 1, 2, 8], index=idx)   # 5 at bin 4 is inside a day of 6
    assert topics.find_peaks(active, '6h', n=3) == [idx[0], idx[5], idx[11]]
    assert topics.find_peaks(active, '6h', n=1) == [idx[0]]


def _per_bin():
    idx = pd.date_range('2026-11-01', periods=20, freq='6h')
    rows = []
    for i, b in enumerate(idx):
        rows += [(b, 0, 10 + i, 8, 1, 3, 12), (b, 1, 5, 1, 0, 2, 3), (b, 2, 2, 1, 0, 1, 2), (b, -1, 3, 1, 1, 1, 3)]
    return pd.DataFrame(rows, columns=['Bin', 'Topic', 'posts', 'positive', 'neutral', 'negative', 'accounts'])


TABLE = [{'topic': 0, 'label': 'Tersangka', 'keywords': 'a'}, {'topic': 1, 'label': 'Makar', 'keywords': 'b'},
         {'topic': 2, 'label': 'Tersangka', 'keywords': 'c'}, {'topic': -1, 'label': '', 'keywords': ''}]


def test_peak_topics_and_shares_use_labels():
    pb = _per_bin()
    first = pb['Bin'].iloc[0]
    assert topics.peak_topics(pb, TABLE, first) == [{'label': 'Tersangka', 'posts': 12, 'share': 0.6},
                                                    {'label': 'Makar', 'posts': 5, 'share': 0.25}]
    sh = topics.label_shares(pb, TABLE)
    assert list(sh.columns) == ['Tersangka', 'Makar', 'Lainnya'] and np.allclose(sh.sum(axis=1), 1)


def test_nearest_keeps_outliers():
    ref = np.array([[1.0, 0], [0, 1.0], [-1.0, 0]])
    got = topics.nearest(ref, np.array([3, 7, -1]), np.array([[0.9, 0.1], [0.1, 2.0], [-5.0, 0.2]]), chunk=2)
    assert got.tolist() == [3, 7, -1]


def test_clean_for_bert():
    assert text.clean_for_bert('Gak setuju @akun_a https://x.co/a #UsutTuntas  yg  lain') == 'Gak setuju UsutTuntas yang lain'   # slang map is case-sensitive, as great/text.py
    assert text.clean_for_bert('RT @ana_1: Gak setuju @akun_a') == text.clean_for_bert('Gak setuju @akun_a')  # retweet
    assert text.clean_for_bert(None) == '' and 'yang' in text.stopwords() and 'presiden' in text.stopwords()


def test_sample_most_repeated_first():
    s = topics.sample(posts())
    assert s['rows'] == 5 and s['unique_texts'] == 4
    assert s['texts'][0] == {'text': 'alat alfa dibeli aparat', 'repeats': 2}
    assert len({t['text'] for t in s['texts']}) == len(s['texts'])
    assert s['terms'][0] == ['alfa', 3]            # in >= 2 unique texts, weighted by raw repeats
