import pandas as pd

from rastack import features, network, text


def _posts():
    rows = [('bob', 'Twitter', 'RT @Alice: mantap @alice', 'positive'), ('bob', 'Twitter', '@alice jelek', 'negative'),
            ('carol', 'Instagram', 'halo @bob.', 'neutral'), ('alice', 'Twitter', 'saya @alice', 'positive'),
            ('dave', 'Facebook', 'mail redaksi@kompas.com', 'neutral'), ('erin', 'Tiktok', '@Alice setuju', 'positive'),
            ('frank', 'Twitter', 'RT @alice: mantap', 'positive')]
    return pd.DataFrame({'Author': [r[0] for r in rows], 'Media': [r[1] for r in rows], 'Text': [r[2] for r in rows],
                         'Sentiment': [r[3] for r in rows], 'Date': pd.Timestamp('2026-11-02')})


def test_canonical_merges_platform_spellings():
    assert network.canonical('@KOMPASTVCOM') == network.canonical('www.kompastv.com') == 'kompastvcom'
    assert network.canonical('https://www.republika.co.id/berita/x') == 'republikacoid'
    assert network.canonical('akun.contoh') == network.canonical('@Akun_Contoh') == 'akuncontoh'


def test_influence_edges_as_the_notebook():
    known, _ = network.accounts(_posts())
    e = network.build(_posts())['edges'].set_index(['Source', 'Target'])
    assert (e.loc[('alice', 'bob'), ['Weight', 'Retweets', 'positive', 'negative', 'Tone']] == [2, 1, 1, 1, 0]).all()
    assert ('alice', 'alice') not in e.index and not any('kompas' in s for s, _ in e.index)   # self, e-mail dropped
    assert len(known) == 7


def test_every_platform_and_the_centralities():
    net = network.build(_posts())
    n = net['nodes']
    assert n.index[0] == 'alice' and n.at['alice', 'Reach'] == 3              # bob, erin (TikTok), frank
    assert set(net['summary']['platforms']) == {'Twitter', 'Instagram', 'Tiktok'}
    assert abs(n['PageRank'].sum() - 1) < 1e-6
    assert n['Betweenness'].idxmax() in ('alice', 'bob')                      # bob bridges carol to alice
    assert {'Degree', 'Eigenvector', 'Betweenness', 'Community'} <= set(n.columns)


def test_no_edges_is_skipped_with_reason():
    assert 'skipped' in network.build(_posts().assign(Text='tanpa mention'))


def test_topic_author_bipartite_and_projection():
    p = pd.DataFrame({'Author': ['a', 'a', 'b', 'b', 'c', 'c', 'd'], 'Media': 'Twitter', 'Text': 'x',
                      'Sentiment': ['positive', 'negative', 'positive', 'positive', 'negative', 'negative', 'neutral']})
    topic = pd.Series([0, 1, 0, 1, 0, 1, -1])
    edges = network.topic_author_edges(p, topic)
    assert len(edges) == 6 and -1 not in set(edges['Topic'])
    B, P, s = network.topic_author(edges, {0: 'Tersangka', 1: 'Makar', -1: 'Lainnya'})
    assert B.number_of_nodes() == 5 and B.nodes['topic:0']['posts'] == 3 and B.nodes['topic:0']['name'] == 'Tersangka'
    assert s['candidate_links'] == 3 and s['edges'] == 0       # identical topic mixes: no link stands out


def test_disparity_backbone_keeps_the_dominant_link():
    import numpy as np
    W = np.zeros((5, 5))
    W[0, 1:] = [0.9, 0.05, 0.05, 0.05]
    W[1, 2] = 0.05
    W = W + W.T
    kept = network.disparity_backbone(W)
    assert kept[0, 1] and kept[1, 0] and not kept[0, 3] and (kept == kept.T).all()


def test_cloud_terms_prepared_like_the_topic_model():
    pos = ['harga beras murah sekali alfa'] * 3 + [f'harga beras murah {i} alfa bagus' for i in 'abcde']
    neg = ['korupsi pejabat parah alfa'] * 3 + [f'korupsi pejabat parah {i} alfa buruk' for i in 'abcde']
    p = pd.DataFrame({'Text': pos + neg + ['berita panjang beras korupsi'], 'Media': ['Twitter'] * 16 + ['News'],
                      'Sentiment': ['positive'] * 8 + ['negative'] * 8 + ['positive']})
    terms, counts = text.cloud_terms(p, keywords=['alfa'])
    allterms = set(terms['positive'].index) | set(terms['negative'].index)
    assert counts == {'positive': 6, 'negative': 6}                          # duplicates and News dropped
    assert not any('alfa' in t for t in allterms) and 'yang' not in allterms
    assert any('beras' in t for t in terms['positive'].index) and any('korupsi' in t for t in terms['negative'].index)


def test_daily_classes_count_accounts():
    d = pd.to_datetime(['2026-11-02 01:00', '2026-11-02 05:00', '2026-11-03 01:00'])
    p = pd.DataFrame({'Date': d, 'Author': ['a', 'a', 'b'], 'Media': 'Twitter',
                      'Sentiment': ['positive', 'positive', 'negative']})
    c = features.daily_classes(p, pd.date_range('2026-11-02', periods=3))
    assert c['positive'].tolist() == [1, 0, 0] and c['negative'].tolist() == [0, 1, 0]


def test_shapley_closed_form_matches_brute_force():
    import itertools
    import math

    import networkx as nx
    G = nx.Graph([(0, 1), (1, 2), (2, 3), (3, 4), (1, 3), (4, 5)])
    for k in (1, 2):
        reach = {v: set(nx.single_source_shortest_path_length(G, v, cutoff=k)) for v in G}
        sv = dict.fromkeys(G, 0.0)
        for order in itertools.permutations(G):
            covered = set()
            for v in order:
                sv[v] += len(reach[v] - covered)
                covered |= reach[v]
        closed = network.shapley_coverage(G, k)
        assert all(abs(sv[v] / math.factorial(len(G)) - closed[v]) < 1e-9 for v in G), k


def test_flow_centralities_on_a_path():
    import networkx as nx
    G = nx.path_graph(5)
    nx.set_edge_attributes(G, 1.0, 'Weight')
    cfb, info = network.flow_centralities(G)
    assert max(cfb, key=cfb.get) == 2 and max(info, key=info.get) == 2       # the middle carries the flow


def test_mentioned_only_accounts_keep_their_spelling():
    p = _posts().assign(Text=['@Akun_A mantap'] * 7)
    n = network.build(p)['nodes']
    assert n.at['akuna', 'Label'] == '@Akun_A'


def test_community_topics_behaviour_and_flow():
    """The network slide's facts (user, 20 Nov): what each community posts about, how accounts behave, how
    information flows."""
    posts = _posts()
    net = network.build(posts)
    topic = pd.Series([0, 0, 1, 0, -1, 1, 0], index=posts.index)
    cf = network.community_facts(net, posts, topic)
    g = cf['komunitas'][0]
    assert g['komunitas'] == 1 and g['akun'] >= 2 and abs(sum(g['topik'].values()) - 1) < 1e-6
    b = cf['perilaku']
    assert abs(b['hanya diangkat (sumber atau sasaran)'] + b['hanya mengangkat (penguat)'] + b['keduanya (perantara)']
               - 1) < 1e-6                                                     # every node has a take-up
    assert b["porsi retweet dari seluruh pengangkatan"] == 0.4              # 2 RTs among 5 take-ups
    assert 0 <= cf['aliran']['porsi pengangkatan di dalam komunitas'] <= 1
    named = network.named_communities(cf, {0: 'Topik nol', 1: 'Topik satu'})
    assert set(named[0]['topik']) <= {'Topik nol', 'Topik satu'}
    assert network.draft_network({'communities': cf}, {0: 'Topik nol', 1: 'Topik satu'}).startswith('Komunitas 1')
