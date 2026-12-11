"""Networks of one issue, ported from Network extractor/author_network_extractor.ipynb.

1. Influence network, every platform at once (canonical, influence_links, influence_edges, communities): edge A -> B
   when account B's post mentions or retweets A, so A's content is taken up by B. Weight = such posts, Tone =
   (positive - negative) / Weight. An account is its canonical key, so '@KOMPASTVCOM' (Twitter) and 'www.kompastv.com'
   (News) are one node, as in the notebook. Centralities per account: Reach (out-degree: distinct accounts taking it
   up), Amplifies (in-degree), Degree (distinct neighbours either way), PageRank on the reversed graph (high when taken
   up by accounts that are themselves taken up), Eigenvector and Betweenness on the undirected graph; the game-theoretic
   Shapley values of the degree and k-hop coverage games (Michalak et al. 2013); the flow measures current-flow
   betweenness (Newman 2005) and information centrality (Stephenson & Zelen 1989) on the largest connected part, edge
   weight as conductance (networkx); Louvain communities on the undirected weighted graph.
2. Topic-author network (lengkap, on request): account -- topic edges from the topic of every raw post (weight = posts,
   Tone as above), drawn as a bipartite map, plus its account projection: accounts weighted by the cosine similarity of
   their topic mix, reduced to its backbone by the disparity filter.
The notebook's coordination and transfer-entropy networks stay in the notebook."""
import re

import networkx as nx
import numpy as np
import pandas as pd

from .data import CLASSES

HANDLE = re.compile(r'(?<![\w.])@([\w.]*\w)')          # lookbehind skips e-mail addresses
RT_OF = re.compile(r'^\s*RT @([\w.]*\w)')
TWO_PART_SLD = {'co', 'or', 'ac', 'go', 'web', 'my', 'sch', 'net', 'com'}
ALIASES = {}                     # canonical key -> canonical key, for merges the rules miss (notebook ALIASES)
BETWEENNESS_EXACT = 2_000        # above this many nodes betweenness is estimated from BETWEENNESS_K sampled sources
BETWEENNESS_K = 500
KHOP = 2                         # Shapley k-hop coverage game: an account covers everyone within KHOP hops
FLOW_EXACT = 1_000               # above this many nodes current-flow betweenness is networkx's approximation
FLOW_MAX = 12_000                # above this the flow measures are skipped: information centrality solves the n x n
                                 # Laplacian (~1.5 min at 7,400 nodes, ~n^2.2; one issue's giant part was 7,360)
N_TOP = 10
N_EXAMPLES = 3
PROJ_ACCOUNTS = 300              # topic-author projection: the most active accounts posting in >= 2 topics
BACKBONE_ALPHA = 0.05            # disparity filter significance (Serrano, Boguna & Vespignani 2009)
SEED = 42
CENTRALITIES = ['Reach', 'Degree', 'PageRank', 'Eigenvector', 'Betweenness', 'ShapleyDegree', 'ShapleyKHop',
                'CurrentFlowBetweenness', 'Information']


def canonical(name):
    """Merge key for an account (notebook): '@KOMPASTVCOM', 'www.kompastv.com' -> 'kompastvcom'."""
    s = re.sub(r'^(https?://)?(www\.)?@?', '', str(name).strip().lower()).split('/')[0]
    parts = s.split('.')
    if len(parts) > 2 and re.fullmatch(r'[a-z]{2,3}', parts[-1]):   # a domain, not an Instagram-style dotted handle
        parts = parts[-3:] if parts[-2] in TWO_PART_SLD and len(parts[-1]) == 2 else parts[-2:]
    key = re.sub(r'[^a-z0-9]', '', ''.join(parts))
    return ALIASES.get(key, key)


def influence_links(posts):
    """One row per (post, distinct account it mentions): Source = mentioned account (canonical key), Mention = the
    handle as written in that post (for labels), Key = the post's author."""
    text = posts['Text'].astype(str)
    links = posts.assign(
        Pair=text.map(lambda t: list({canonical(h): h for h in HANDLE.findall(t)}.items())),   # one per account
        RT=text.str.extract(RT_OF, expand=False).map(canonical, na_action='ignore'),
    ).explode('Pair').dropna(subset=['Pair'])
    links = links.assign(Source=links['Pair'].str[0], Mention=links['Pair'].str[1]).drop(columns='Pair')
    links = links[(links['Source'] != links['Key']) & (links['Source'] != '')]
    return links.assign(Retweet=links['Source'] == links['RT'])


def sentiment_edges(df, a, b):
    """Weighted edges a -> b with their posts per sentiment, Weight and Tone."""
    g = df.groupby([a, b])
    e = g['Sentiment'].value_counts().unstack(fill_value=0).reindex(columns=CLASSES, fill_value=0)
    e['Weight'] = e[CLASSES].sum(axis=1)
    e['Tone'] = (e['positive'] - e['negative']) / e['Weight']
    return e.rename_axis(columns=None).reset_index()


def communities(U):
    """Louvain community per node, ids ordered by size (0 = largest), and the modularity Q."""
    comms = sorted(nx.community.louvain_communities(U, weight='Weight', seed=SEED), key=len, reverse=True)
    return pd.Series({n: i for i, c in enumerate(comms) for n in c}), nx.community.modularity(U, comms, weight='Weight')


def shapley_coverage(U, k=1):
    """Shapley value of the k-hop coverage game (Michalak et al. 2013, J. Artif. Intell. Res. 46, 607-650): a
    coalition C is worth the number of nodes within k hops of C. Closed form (their Alg. 1 for k = 1, the degree game,
    and Alg. 3 with an unweighted cutoff): SV_i = sum over u within k hops of i (i included) of 1 / (1 + |N_k(u)|).
    Interpretation: i's fair share of the reach of any group it joins; high for an account that covers others nobody
    else covers. Neighbourhoods from networkx."""
    if k == 1:
        inv = {v: 1 / (1 + d) for v, d in U.degree()}
        return {v: inv[v] + sum(inv[u] for u in U[v]) for v in U}
    hood = {v: nx.single_source_shortest_path_length(U, v, cutoff=k).keys() for v in U}
    inv = {v: 1 / len(h) for v, h in hood.items()}               # the keys include v itself: 1 / (1 + |N_k(v)|)
    return {v: sum(inv[u] for u in h) for v, h in hood.items()}


def flow_centralities(giant):
    """Current-flow betweenness and information centrality (current-flow closeness) on a connected graph, edge weight
    as conductance (networkx); approximate betweenness above FLOW_EXACT nodes, nothing above FLOW_MAX."""
    n = len(giant)
    if n < 3 or n > FLOW_MAX:
        return {}, {}
    if n > FLOW_EXACT:
        cfb = nx.approximate_current_flow_betweenness_centrality(giant, weight='Weight', solver='lu', seed=SEED)
    else:
        cfb = nx.current_flow_betweenness_centrality(giant, weight='Weight', solver='lu')
    return cfb, nx.information_centrality(giant, weight='Weight', solver='lu')


def accounts(posts):
    """Rows with an author, keyed (Key) by canonical author; and per key its most common spelling, posts, followers."""
    known = posts[posts['Author'].notna()].assign(Key=lambda d: d['Author'].map(canonical))
    known = known[known['Key'] != '']
    g = known.groupby('Key')
    info = pd.DataFrame({'Label': g['Author'].agg(lambda s: s.mode().iat[0]), 'Posts': g.size(),
                         'Media': g['Media'].agg(lambda s: s.mode().iat[0])})
    if 'Followers' in known:
        info['Followers'] = g['Followers'].max()
    return known, info


def build(posts):
    """Influence network over every platform. Returns {'nodes' (centralities per account), 'edges', 'graph',
    'summary', 'accounts' (top accounts with example posts, for Claude)} or {'skipped': reason}."""
    known, info = accounts(posts.dropna(subset=['Text']))
    links = influence_links(known)
    if links.empty:
        return {'skipped': 'tidak ada mention atau retweet antar akun'}
    edges = (sentiment_edges(links, 'Source', 'Key').rename(columns={'Key': 'Target'})
             .join(links.groupby(['Source', 'Key'])['Retweet'].sum().rename('Retweets'), on=['Source', 'Target']))
    G = nx.from_pandas_edgelist(edges, 'Source', 'Target', edge_attr=['Weight', 'Tone'], create_using=nx.DiGraph)
    pair = np.sort(edges[['Source', 'Target']].to_numpy(), axis=1)        # undirected: A->B and B->A summed
    und = edges.assign(u=pair[:, 0], v=pair[:, 1]).groupby(['u', 'v'], as_index=False)['Weight'].sum()
    U = nx.from_pandas_edgelist(und, 'u', 'v', edge_attr='Weight')
    giant = U.subgraph(max(nx.connected_components(U), key=len))
    nodes = info.reindex(list(G)).rename_axis('Id')
    spelled = '@' + links.groupby('Source')['Mention'].agg(lambda s: s.mode().iat[0])
    nodes['Label'] = nodes['Label'].fillna(spelled.reindex(nodes.index))        # mentioned-only: as they were written
    nodes['Label'] = nodes['Label'].fillna('@' + nodes.index.to_series())
    nodes['Posts'] = nodes['Posts'].fillna(0).astype(int)
    nodes['Reach'] = pd.Series(dict(G.out_degree()))
    nodes['WeightedReach'] = pd.Series(dict(G.out_degree(weight='Weight')))
    nodes['Amplifies'] = pd.Series(dict(G.in_degree()))
    nodes['Degree'] = pd.Series(dict(U.degree()))
    nodes['PageRank'] = pd.Series(nx.pagerank(G.reverse(copy=False), weight='Weight'))
    nodes['Eigenvector'] = pd.Series(nx.eigenvector_centrality_numpy(giant, weight='Weight')).reindex(nodes.index,
                                                                                                       fill_value=0)
    # ponytail: sampled betweenness above BETWEENNESS_EXACT nodes (exact is O(n m)); raise k if rankings wobble
    k = None if len(U) <= BETWEENNESS_EXACT else BETWEENNESS_K
    nodes['Betweenness'] = pd.Series(nx.betweenness_centrality(U, k=k, seed=SEED))
    nodes['ShapleyDegree'] = pd.Series(shapley_coverage(U, 1))
    nodes['ShapleyKHop'] = pd.Series(shapley_coverage(U, KHOP))
    cfb, info_c = flow_centralities(giant)
    nodes['CurrentFlowBetweenness'] = pd.Series(cfb, dtype=float)
    nodes['Information'] = pd.Series(info_c, dtype=float)
    nodes['Community'], Q = communities(U)
    out = edges.groupby('Source')[['positive', 'negative', 'Weight']].sum()
    nodes['Tone'] = ((out['positive'] - out['negative']) / out['Weight']).reindex(nodes.index)
    nodes = nodes.sort_values('Reach', ascending=False)
    summary = {'nodes': G.number_of_nodes(), 'edges': G.number_of_edges(), 'links': len(links),
               'platforms': links['Media'].value_counts().to_dict(), 'communities': int(nodes['Community'].nunique()),
               'modularity': Q, 'giant_share': len(giant) / len(U), 'reciprocity': nx.reciprocity(G),
               'density': nx.density(G), 'betweenness_sampled': k is not None,
               'flow': 'skipped' if not cfb else ('approximate' if len(giant) > FLOW_EXACT else 'exact')}
    eng = known.assign(_e=known.reindex(columns=['Retweeted', 'Favourited']).fillna(0).sum(axis=1))
    top = nodes.head(N_TOP)
    accounts_ = [{'account': r.Label, 'media': r.Media if pd.notna(r.Media) else None,
                  **{c: float(getattr(r, c)) for c in ('Reach', 'Amplifies', 'Tone', *CENTRALITIES[1:])},
                  'community': int(r.Community) + 1,
                  'own_posts': eng.loc[eng['Key'] == i].nlargest(N_EXAMPLES, '_e')['Text'].str[:300].tolist(),
                  'taken_up_in': links.loc[links['Source'] == i, 'Text'].value_counts().index[:N_EXAMPLES]
                  .str[:300].tolist()}
                 for i, r in top.iterrows()]
    return {'nodes': nodes, 'edges': edges, 'graph': G, 'summary': summary, 'accounts': accounts_}


def topic_author_edges(posts, topic):
    """Account -- topic edges from the topic of every raw post (outliers left out): posts per sentiment, Weight,
    Tone. Cached by analyze; the graphs are drawn with the topic labels by topic_author()."""
    known, info = accounts(posts.assign(Topic=topic))
    e = sentiment_edges(known[known['Topic'] != -1], 'Key', 'Topic')
    return e.assign(Label=e['Key'].map(info['Label']))


def disparity_backbone(W, alpha=BACKBONE_ALPHA):
    """Disparity filter (Serrano, Boguna & Vespignani 2009, PNAS 106, 6483) on a symmetric weight matrix W (zero
    diagonal). For node i with k_i links and strength s_i, a link's share p = w_ij / s_i is significant when
    alpha_ij = (1 - p)^(k_i - 1) < alpha, i.e. it carries more of i's weight than a uniform random split would; a link
    is kept when significant for either end. Returns the boolean mask of kept links."""
    k = (W > 0).sum(axis=1, keepdims=True)
    s = W.sum(axis=1, keepdims=True)
    with np.errstate(divide='ignore', invalid='ignore'):
        a = np.where(W > 0, (1 - W / s) ** (k - 1), 1.0)
    keep = (a < alpha) & (k > 1)
    return keep | keep.T


def topic_author(edges, names):
    """The bipartite account -- topic graph on the topic model's own topics (id nodes; outliers and topics labelled
    'Lainnya' left out; `names` gives each id's full name for the legend) and its account projection: the
    PROJ_ACCOUNTS most active accounts posting in >= 2 topics, each a vector of its posts per topic; link weight =
    cosine similarity of two such vectors, reduced to the disparity-filter backbone; link Tone = mean of the two
    accounts' tone over the topics they share; Louvain communities (topic camps). Returns (B, P, projection summary)."""
    e = edges[edges['Topic'].map(names).fillna('Lainnya') != 'Lainnya'].copy()
    B = nx.Graph()
    for t, w in e.groupby('Topic')['Weight'].sum().items():
        B.add_node(f'topic:{t}', kind='topic', topic=int(t), name=names[t], posts=int(w))
    for r in e.itertuples():
        B.add_node(r.Key, kind='account', label=r.Label)
        B.add_edge(r.Key, f'topic:{r.Topic}', Weight=r.Weight, Tone=r.Tone)
    multi = e.groupby('Key').agg(topics=('Topic', 'nunique'), posts=('Weight', 'sum'))
    keep = multi[multi['topics'] >= 2].nlargest(PROJ_ACCOUNTS, 'posts').index
    sub = e[e['Key'].isin(keep)]
    mat = {c: sub.pivot_table(index='Key', columns='Topic', values=c, aggfunc='sum', fill_value=0)
           for c in ('Weight', 'positive', 'negative')}
    mix = mat['Weight']
    unit = mix.to_numpy(float) / np.linalg.norm(mix.to_numpy(float), axis=1, keepdims=True)
    W = unit @ unit.T
    np.fill_diagonal(W, 0)
    kept = disparity_backbone(W)
    labels = e.drop_duplicates('Key').set_index('Key')['Label']
    w_, pos, neg = (mat[c].to_numpy(float) for c in ('Weight', 'positive', 'negative'))

    def tone(a, b):
        shared = (w_[a] > 0) & (w_[b] > 0)
        return np.mean([(pos[x, shared].sum() - neg[x, shared].sum()) / w_[x, shared].sum() for x in (a, b)])

    P = nx.Graph()
    P.add_nodes_from((k, {'label': labels[k], 'posts': int(multi.at[k, 'posts'])}) for k in mix.index)
    i, j = np.nonzero(np.triu(kept, 1))
    P.add_edges_from((mix.index[a], mix.index[b], {'Weight': W[a, b], 'Tone': tone(a, b)}) for a, b in zip(i, j))
    P.remove_nodes_from([n for n in list(P) if P.degree(n) == 0])
    summary = {'accounts': P.number_of_nodes(), 'edges': P.number_of_edges(), 'topics': int(e['Topic'].nunique()),
               'candidate_links': int((np.triu(W, 1) > 0).sum())}
    if P.number_of_edges():
        member, Q = communities(P)
        nx.set_node_attributes(P, member.to_dict(), 'community')
        summary |= {'communities': int(member.nunique()), 'modularity': Q}
    return B, P, summary


# ---------- drafts for the analysis boxes (factual, from the numbers; Claude rewrites them as the analysis) ----------
def _num(v):
    return f'{v:,.0f}'.replace(',', '.')


N_COMMUNITIES = 5                # communities described on the network slide (the largest; the chart colours 8)
N_BRIDGES = 3


def community_facts(net, posts, topic, n=N_COMMUNITIES):
    """What the network slide explains (user, 20 Nov): per community (the n largest, numbered as the chart's legend)
    its size, leading accounts, the topics its members post in (topic ids with their share of the members' posts:
    labels are applied later, cli.py label renames topics) and their net tone; how accounts behave (only taken up,
    only taking up, both; retweets vs mentions; reciprocity; how concentrated posting is); and how information flows
    (take-ups inside vs across communities, the largest flows between communities, bridge accounts: high
    betweenness, neighbours in several communities)."""
    nodes, edges, G = net['nodes'], net['edges'], net['graph']
    comm = nodes['Community']
    known, _ = accounts(posts.assign(Topic=topic.to_numpy()))
    known = known.assign(C=known['Key'].map(comm))
    groups = []
    for c in range(min(n, int(comm.max()) + 1)):
        mem = nodes[comm == c]
        p = known[known['C'] == c]
        t = p.loc[p['Topic'] != -1, 'Topic'].value_counts()
        groups.append({'komunitas': c + 1, 'akun': int(len(mem)), 'akun_teratas': mem.nlargest(3, 'Reach')['Label'].tolist(),
                       'unggahan_anggota': int(len(p)),
                       'topik': {int(k): round(v / t.sum(), 3) for k, v in t.head(3).items()} if len(t) else {},
                       'nada_bersih': (round(float(((p['Sentiment'] == 'positive').sum() - (p['Sentiment'] == 'negative')
                                                     .sum()) / len(p)), 3) if len(p) else None)})
    reach, amp = nodes['Reach'] > 0, nodes['Amplifies'] > 0
    per = known.groupby('Key').size().sort_values(ascending=False)
    behaviour = {'hanya diangkat (sumber atau sasaran)': round(float((reach & ~amp).mean()), 3),
                 'hanya mengangkat (penguat)': round(float((~reach & amp).mean()), 3),
                 'keduanya (perantara)': round(float((reach & amp).mean()), 3),
                 'porsi retweet dari seluruh pengangkatan': round(float(edges['Retweets'].sum() / edges['Weight'].sum()), 3),
                 'resiprositas': round(float(net['summary']['reciprocity']), 3),
                 'porsi unggahan oleh 1% akun teraktif': round(float(per.head(max(1, len(per) // 100)).sum() / per.sum()), 3)}
    e = edges.assign(cs=edges['Source'].map(comm), ct=edges['Target'].map(comm))
    cross = e[e['cs'] != e['ct']]
    big = cross[(cross['cs'] < n) & (cross['ct'] < n)].groupby(['cs', 'ct'])['Weight'].sum().nlargest(3)
    U = G.to_undirected()
    bridges = []
    for i in nodes.nlargest(20, 'Betweenness').index:
        touched = {int(comm[j]) for j in U[i] if j in comm.index}
        if len(touched) >= 2:
            bridges.append({'akun': nodes.at[i, 'Label'], 'komunitas_tersentuh': len(touched),
                            'komunitas_sendiri': int(comm[i]) + 1})
        if len(bridges) == N_BRIDGES:
            break
    flow = {'porsi pengangkatan di dalam komunitas': round(float(e.loc[e['cs'] == e['ct'], 'Weight'].sum()
                                                                  / e['Weight'].sum()), 3),
            'aliran antarkomunitas terbesar (dari -> ke, pengangkatan)': [
                {'dari': int(a) + 1, 'ke': int(b) + 1, 'pengangkatan': int(w)} for (a, b), w in big.items()],
            'akun jembatan': bridges}
    return {'komunitas': groups, 'perilaku': behaviour, 'aliran': flow}


def named_communities(cf, names):
    """community_facts with topic ids as their current labels."""
    return [{**g, 'topik': {names.get(int(k), str(k)): s for k, s in g['topik'].items()}} for g in cf['komunitas']]   # JSON keys are str


def draft_network(sna, names):
    """First draft of the network slide (the agents rewrite it): topics per community, behaviour, flow."""
    cf = sna.get('communities')
    if not cf:
        return ''
    lines = [f'Komunitas {g["komunitas"]} ({_num(g["akun"])} akun; {", ".join(g["akun_teratas"])}): '
             + ', '.join(f'{k} {100 * s:.0f}%' for k, s in g['topik'].items()) for g in named_communities(cf, names)]
    b, f = cf['perilaku'], cf['aliran']
    lines.append(f'Perilaku: {100 * b["hanya mengangkat (penguat)"]:.0f}% akun hanya mengangkat, '
                 f'{100 * b["hanya diangkat (sumber atau sasaran)"]:.0f}% hanya diangkat; retweet '
                 f'{100 * b["porsi retweet dari seluruh pengangkatan"]:.0f}% dari pengangkatan.')
    lines.append(f'Aliran: {100 * f["porsi pengangkatan di dalam komunitas"]:.0f}% pengangkatan terjadi di dalam '
                 'komunitas; jembatan: ' + ', '.join(x['akun'] for x in f['akun jembatan']) + '.')
    return '\n'.join(lines)


def draft_stats(sna):
    """First draft of the structure slide: the whole network's shape."""
    s, st = sna['summary'], sna.get('stats', {})
    return (f'{_num(s["nodes"])} akun, {_num(s["edges"])} relasi; {s["communities"]} komunitas (modularitas '
            f'{s["modularity"]:.2f}); komponen terbesar {100 * s["giant_share"]:.0f}% akun.\n'
            f'1% akun teratas menerima {100 * st.get("porsi Reach 1% akun teratas", 0):.0f}% pengangkatan: '
            f'distribusi berekor berat.\nResiprositas {100 * s["reciprocity"]:.1f}%, kepadatan {s["density"]:.5f}.')


def bipartite_facts(B):
    """Accounts per topic and in total in the topic-author network (accounts merged across platforms, as the
    influence network; the topic table counts platform accounts separately, so its numbers are higher)."""
    topics_ = [d for _, d in B.nodes(data=True) if d['kind'] == 'topic']
    return {'akun (digabung lintas platform)': sum(1 for _, d in B.nodes(data=True) if d['kind'] == 'account'),
            'akun per topik': {f'{d["topic"]} {d["name"]}': B.degree(f'topic:{d["topic"]}') for d in topics_}}


def projection_facts(P):
    """Members of each camp of the account projection, most active first."""
    comm = pd.Series(nx.get_node_attributes(P, 'community'), dtype=float)
    return {f'kubu {int(c) + 1}': [P.nodes[k]['label'] for k in sorted(g.index, key=lambda k: -P.nodes[k]['posts'])]
            for c, g in comm.groupby(comm)}


def stats_facts(nodes):
    """The top account per centrality and how concentrated Reach is."""
    reach = nodes['Reach'].sort_values(ascending=False)
    return {'akun teratas per ukuran': {c: nodes.at[nodes[c].idxmax(), 'Label'] for c in CENTRALITIES
                                        if nodes[c].max() > 0},
            'porsi Reach 1% akun teratas': round(reach.head(max(1, len(reach) // 100)).sum() / reach.sum(), 3)}


def draft_bipartite(B, n=3):
    topics_ = sorted((d for _, d in B.nodes(data=True) if d['kind'] == 'topic'), key=lambda d: -d['posts'])
    acc = {d['topic']: B.degree(f'topic:{d["topic"]}') for d in topics_}
    return (f'{_num(sum(1 for _, d in B.nodes(data=True) if d["kind"] == "account"))} akun (digabung lintas platform) '
            f'pada {len(topics_)} topik. '
            'Topik dengan akun terbanyak: ' + '; '.join(f'{d["topic"]} {d["name"]} ({_num(acc[d["topic"]])} akun)'
                                                        for d in sorted(topics_, key=lambda d: -acc[d['topic']])[:n]) + '.')


def draft_projection(P, summary):
    if not P.number_of_edges():
        return 'Tidak ada akun yang pola topiknya cukup mirip untuk membentuk kubu.'
    comm = pd.Series(nx.get_node_attributes(P, 'community'))
    camps = '; '.join(f'kubu {c + 1}: ' + ', '.join(P.nodes[k]['label'] for k in
                                                   sorted(g.index, key=lambda k: -P.nodes[k]['posts'])[:3])
                      for c, g in comm.groupby(comm) if c < 4)
    return (f'{summary["accounts"]} akun, {summary["edges"]} tautan backbone dari {_num(summary["candidate_links"])} '
            f'kandidat; {summary["communities"]} kubu (modularitas Q = {summary["modularity"]:.2f}).\n{camps}.')
