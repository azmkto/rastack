"""Topic modelling (flowchart: text -> topics -> topics over time). Two routes, chosen by the speed gate:

lengkap (<=30 min): BERTopic set up as in topic_model.ipynb, per issue. Texts are deduplicated only here, to fit the
  model; each unique cleaned text gets one topic, which is carried back to every raw row with that text, so a text
  posted 40 times counts 40 times. For a laptop CPU: Model2Vec embeddings instead of paraphrase-multilingual-mpnet,
  the model is fitted on at most FIT_CAP unique texts (seed 42); every other unique text, and every HDBSCAN outlier,
  takes the topic of its nearest clustered text in embedding space.
cepat (<=10 min): Claude reads `sample()` (the most repeated, most engaged and some random unique texts plus the top
  terms), writes topic rules (label + keywords, the same knobs as the issue filter), and `assign_rules()` tags every
  raw row with the first rule it matches. Repeats count here too.

Both routes give the same output: a topic id per raw row (-1 = outside every topic), then `summarize()`. Topic names
are Claude's (no local LLM).
"""
import html
import time
from functools import cache

import numpy as np
import pandas as pd

from . import data, features, text
from .data import CLASSES

EMBED_MODEL = 'minishlab/potion-multilingual-128M'
FIT_CAP = {'cepat': 20_000, 'lengkap': 60_000}   # unique texts the model is fitted on, by speed
ENRICH = {'cepat': 5, 'lengkap': 10}   # largest topics Claude summarises; the rest keep keyword labels
MIN_TOKENS = 3          # cleaned texts shorter than this carry no topic (as the notebook)
MIN_DOCS = 200          # fewer unique texts: no topic model, every row is -1
TOP_WORDS = 10
N_EXAMPLES = 3
SEED = 42


@cache
def embedder():
    from model2vec import StaticModel
    return StaticModel.from_pretrained(EMBED_MODEL)


def build_model(n):
    """BERTopic with topic_model.ipynb's UMAP / HDBSCAN / vectorizer / c-TF-IDF settings for n fitted texts, except
    HDBSCAN's 'leaf' selection: on one issue's narrow corpus 'eom' kept one giant cluster (a week of one
    issue: 2 topics, 97% in one; another issue: 95%), 'leaf' gives ~16 topics with the largest at 7-10%."""
    from bertopic import BERTopic
    from bertopic.vectorizers import ClassTfidfTransformer
    from hdbscan import HDBSCAN
    from sklearn.feature_extraction.text import CountVectorizer
    from umap import UMAP
    size = max(15, n // 100)
    return BERTopic(
        embedding_model=embedder(),
        umap_model=UMAP(n_neighbors=min(600, size), n_components=5, min_dist=0.0, metric='cosine',
                        random_state=SEED),
        hdbscan_model=HDBSCAN(min_cluster_size=min(700, size), metric='euclidean',
                              cluster_selection_method='leaf', prediction_data=True),
        vectorizer_model=CountVectorizer(ngram_range=(1, 3), stop_words=sorted(text.stopwords()), min_df=1,
                                         max_df=0.90, token_pattern=r'(?u)\b[a-zA-Z][a-zA-Z]{2,}\b',
                                         lowercase=True, max_features=100_000),
        ctfidf_model=ClassTfidfTransformer(reduce_frequent_words=True, bm25_weighting=True))


def fit(texts, speed):
    """Topic id for every raw row (aligned to `texts`; -1 = outlier, empty or too short) and a model report
    {unique_texts, fit_texts, topics, seconds, keywords: {topic: [words]}} (or 'skipped' with the reason)."""
    t0 = time.perf_counter()
    raw = pd.Series(texts.dropna().unique())
    clean = texts.map(pd.Series(raw.map(text.clean_for_bert).values, index=raw.values))
    docs = pd.Series(clean.dropna().unique())
    docs = docs[docs.str.split().str.len() >= MIN_TOKENS].reset_index(drop=True)
    info = {'unique_texts': len(docs), 'fit_texts': 0, 'topics': 0, 'keywords': {}}
    if len(docs) < MIN_DOCS:
        info['skipped'] = f'hanya {len(docs)} teks unik, model topik butuh >= {MIN_DOCS}'
        return pd.Series(-1, index=texts.index), info
    emb = embedder().encode(docs.tolist(), show_progress_bar=False)
    n = min(len(docs), FIT_CAP[speed])
    fit_mask = np.zeros(len(docs), bool)
    fit_mask[np.random.default_rng(SEED).choice(len(docs), n, replace=False)] = True
    model = build_model(n)
    topic = np.full(len(docs), -1)
    topic[fit_mask], _ = model.fit_transform(docs[fit_mask].tolist(), emb[fit_mask])
    core = fit_mask & (topic != -1)
    outliers = int((fit_mask & (topic == -1)).sum())
    # unfitted texts and HDBSCAN's outliers (~45% with 'leaf') take the topic of their nearest clustered text, so
    # 'Lainnya' on the slide is the small topics, as in the hand-made decks, not half the corpus
    if core.any():
        topic[~core] = nearest(emb[core], topic[core], emb[~core])
    row_topic = clean.map(pd.Series(topic, index=docs.values)).fillna(-1).astype(int)
    ids = sorted(t for t in set(topic) if t != -1)
    info |= {'method': 'bertopic', 'fit_texts': n, 'outliers_reassigned': outliers, 'topics': len(ids), 'seconds': round(time.perf_counter() - t0, 1),
             'keywords': {t: [w for w, _ in model.get_topic(t)][:TOP_WORDS] for t in ids}}
    return row_topic, info


def nearest(ref, ref_topic, emb, chunk=4096):
    """Topic of each row's nearest `ref` row by cosine similarity (an outlier neighbour gives -1).
    ponytail: replaces BERTopic.transform (UMAP transform: ~33 s per 5k texts on a laptop) with 1-NN in the
    embedding space (seconds); k-NN majority vote if single neighbours prove noisy."""
    unit = lambda x: x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-12)
    ref = unit(ref)
    return np.concatenate([ref_topic[(unit(emb[i:i + chunk]) @ ref.T).argmax(axis=1)]
                           for i in range(0, len(emb), chunk)])


SAMPLE = {'repeated': 60, 'engaged': 60, 'random': 30}   # unique texts Claude reads per issue in the cepat route
N_TERMS = 60


def sample(posts):
    """What Claude reads to write the cepat topic rules for one issue: unique texts (most repeated, most engaged,
    a random rest; 240 characters each, with their repeat count) and the top unigrams / bigrams over raw rows."""
    t = posts.dropna(subset=['Text'])
    eng = t[[c for c in ('Retweeted', 'Favourited') if c in t]].fillna(0).sum(axis=1)
    u = pd.DataFrame({'repeats': t.groupby('Text').size(), 'engagement': eng.groupby(t['Text']).sum()})
    picked = pd.concat([u.nlargest(SAMPLE['repeated'], 'repeats'), u.nlargest(SAMPLE['engaged'], 'engagement')])
    rest = u.drop(picked.index, errors='ignore')
    picked = pd.concat([picked, rest.sample(min(SAMPLE['random'], len(rest)), random_state=SEED)])
    picked = picked[~picked.index.duplicated()]
    return {'rows': len(t), 'unique_texts': len(u), 'terms': top_terms(t['Text']),
            'texts': [{'text': x[:240], 'repeats': int(r)} for x, r in picked['repeats'].items()]}


def top_terms(texts, n=N_TERMS):
    """The n most frequent unigrams and bigrams over raw rows (repeats count), stopwords and URLs removed."""
    from sklearn.feature_extraction.text import CountVectorizer
    counts = texts.value_counts()
    v = CountVectorizer(ngram_range=(1, 2), stop_words=sorted(text.stopwords()), min_df=2, max_features=50_000,
                        token_pattern=r'(?u)\b[a-zA-Z][a-zA-Z]{2,}\b', lowercase=True)
    try:
        x = v.fit_transform(counts.index.map(html.unescape).str.replace(text.RE_URL, ' ', regex=True))
    except ValueError:            # no term in >= 2 texts (tiny issue)
        return []
    w = np.asarray(x.T @ counts.to_numpy()).ravel()
    terms = v.get_feature_names_out()
    return [[terms[i], int(w[i])] for i in np.argsort(-w)[:n]]


def assign_rules(posts, rules):
    """Topic id per raw row from Claude's rules (list of {label, keywords, required, min_hits, exact_word}): the
    first rule a row matches, -1 if none. Same matching as the issue filter (data.keyword_mask)."""
    topic = pd.Series(-1, index=posts.index)
    for i, r in enumerate(rules):
        hit = data.keyword_mask(posts, **{k: r[k] for k in data.FILTER_KEYS if k in r})
        topic[hit & topic.eq(-1)] = i
    info = {'method': 'claude', 'topics': len(rules), 'unique_texts': int(posts['Text'].nunique()),
            'keywords': {i: list(r.get('keywords', [])) + list(r.get('required', [])) for i, r in enumerate(rules)},
            'labels': {i: r['label'] for i, r in enumerate(rules)}}
    return topic, info


def examples(posts, n=N_EXAMPLES):
    """The n most engaged distinct texts (retweets + likes; repeats of the text when the export has neither)."""
    eng = posts[[c for c in ('Retweeted', 'Favourited') if c in posts]].fillna(0).sum(axis=1)
    by_text = eng.groupby(posts['Text']).sum() + posts.groupby('Text').size() * 1e-9   # ties: more repeats first
    return [t[:300] for t in by_text.nlargest(n).index]


def summarize(posts, topic, info, grid, min_active):
    """Two tables on the raw rows of one issue (`info` is fit()'s or assign_rules()'s report).

    summary, one row per topic over the whole range (largest first, -1 'di luar topik' last): label (Claude's, empty
    until named), keywords, posts (repeats count) and posts per post sentiment (the 'Positif / Negatif membicarakan
    apa' bars of the Percakapan slide), unique texts, active accounts per class (an account is classed from its own
    posts in that topic), m over accounts and its class, peak bin, example posts.
    per_bin, one row per (bin, topic) of `grid`: posts, active accounts per class, m over accounts (NaN below
    min_active) and the topic's share of the bin's posts. per_bin.posts is the topic series the forecasts take in.
    """
    d = posts.assign(Topic=topic.to_numpy(), Bin=posts['Date'].dt.floor(grid.freq))
    u = features.author_units(d, period='Topic')
    acc = pd.crosstab(u['Topic'], u['Sentiment']).reindex(columns=CLASSES, fill_value=0)
    g = d.groupby('Topic')
    s = pd.DataFrame({'posts': g.size()})
    s = s.join(pd.crosstab(d['Topic'], d['Sentiment']).reindex(columns=CLASSES, fill_value=0).add_prefix('posts_'))
    s['unique_texts'] = g['Text'].nunique()
    s = s.join(acc.assign(accounts=acc.sum(axis=1))).fillna(0)
    s['m'] = features.order_param(s)
    s['sentiment'] = features.classify(s['m'])
    inside = d[d['Bin'].isin(grid)]
    s['peak'] = inside.groupby(['Topic', 'Bin']).size().groupby('Topic').idxmax().str[1]
    labels, words = info.get('labels', {}), info.get('keywords', {})
    s.insert(0, 'label', [labels.get(t, '') if t != -1 else 'Lainnya (di luar topik)' for t in s.index])
    s.insert(1, 'keywords', [', '.join(words.get(t, [])) for t in s.index])
    s.insert(2, 'summary', '')        # Claude's 2-3 sentences per topic (cli.py label), the Issues Recap text
    ex = pd.DataFrame([examples(g.get_group(t)) for t in s.index], index=s.index)
    s = s.join(ex.reindex(columns=range(N_EXAMPLES)).rename(columns=lambda i: f'example_{i + 1}'))
    counts = ['posts', *(f'posts_{c}' for c in CLASSES), 'unique_texts', 'accounts', *CLASSES]
    s[counts] = s[counts].astype(int)
    s = s.sort_values('posts', ascending=False)
    s = pd.concat([s.drop(index=-1, errors='ignore'), s.loc[s.index == -1]])

    ub = features.author_units(inside, period=['Topic', 'Bin'])
    c = pd.crosstab([ub['Bin'], ub['Topic']], ub['Sentiment']).reindex(columns=CLASSES, fill_value=0)
    full = pd.MultiIndex.from_product([grid, s.index], names=['Bin', 'Topic'])
    b = pd.DataFrame({'posts': inside.groupby(['Bin', 'Topic']).size()}).reindex(full).fillna(0).join(c).fillna(0)
    b['accounts'] = b[CLASSES].sum(axis=1)
    b['m'] = features.order_param(b).where(b['accounts'] >= min_active)
    b['share'] = b['posts'] / b.groupby(level='Bin')['posts'].transform('sum')
    b[['posts', 'accounts', *CLASSES]] = b[['posts', 'accounts', *CLASSES]].astype(int)
    return s.rename_axis('topic'), b


TOP_SHOWN = 6           # topic bars per panel on the Percakapan slide; the rest joins 'Lainnya'
OTHER = 'Lainnya'


def display_label(row):
    """Claude's label, or the first three keywords while the topic is unnamed; -1 and 'Lainnya' are OTHER."""
    if row['topic'] == -1 or str(row.get('label', '')).strip().lower() == OTHER.lower():
        return OTHER
    return str(row.get('label') or '').strip() or ', '.join(row['keywords'].split(', ')[:3])


def percakapan(table, top=TOP_SHOWN):
    """'Positif / Negatif membicarakan apa' bars from a topic summary (records of summarize()): per sentiment, mentions
    per label (topics with the same label are merged), the `top` largest, then OTHER with the outliers, the smaller
    topics and topics labelled OTHER. n is the sentiment's total mentions, so the bars add up to n."""
    t = pd.DataFrame(table)
    t['shown'] = t.apply(display_label, axis=1)
    out = {}
    for c in ('positive', 'negative'):
        per = t.groupby('shown')[f'posts_{c}'].sum()
        head = per.drop(OTHER, errors='ignore').sort_values(ascending=False).head(top)
        head = head[head > 0]
        bars = [[k, int(v)] for k, v in head.items()] + [[OTHER, int(per.sum() - head.sum())]]
        out[c] = {'n': int(per.sum()), 'bars': bars}
    return out


MAP_POINTS = {'cepat': 3_000, 'lengkap': 10_000}   # unique texts drawn on the topic map
MIN_MAP = 50


def map_coords(texts, topic, speed):
    """2D coordinates for the topic map: up to MAP_POINTS unique texts (seed 42) with their topic, Model2Vec embeddings
    reduced to 2D by UMAP (BERTopic's datamapplot recipe: n_neighbors 15, cosine). Same for both routes, so a cepat
    map shows Claude's rule topics on the same kind of semantic space. None when there are too few texts."""
    u = pd.DataFrame({'Text': texts.to_numpy(), 'topic': topic.to_numpy()}).dropna().drop_duplicates('Text')
    if len(u) < MIN_MAP:
        return None
    u = u.sample(min(len(u), MAP_POINTS[speed]), random_state=SEED)
    emb = embedder().encode(u['Text'].map(text.clean_for_bert).tolist(), show_progress_bar=False)
    from umap import UMAP
    xy = UMAP(n_neighbors=15, n_components=2, min_dist=0.05, metric='cosine', random_state=SEED).fit_transform(emb)
    return pd.DataFrame({'x': xy[:, 0], 'y': xy[:, 1], 'topic': u['topic'].to_numpy()})


def names(table):
    """{topic id: label shown on slides} (display_label of every topic row)."""
    return {int(r['topic']): display_label(r) for r in table}


TOP_RECAP = 6


def enrich_ids(table, speed):
    """Ids (str) of the ENRICH[speed] largest topics of a summary table (largest first, -1 last): the ones Claude
    summarises."""
    return [str(r['topic']) for r in table if r['topic'] != -1][:ENRICH[speed]]


def recap(table, speed):
    """Issues Recap entries, the largest labels by mentions (at most TOP_RECAP and the speed's ENRICH; topics with the
    same label merged, Lainnya left out): title, mention shares per sentiment (%), and the summary of the label's
    largest topic that has one."""
    top = min(TOP_RECAP, ENRICH[speed])
    t = pd.DataFrame(table)
    t['shown'] = t.apply(display_label, axis=1)
    t = t[t['shown'] != OTHER].sort_values('posts', ascending=False)
    cols = ['posts', *(f'posts_{c}' for c in CLASSES)]
    agg = t.groupby('shown', sort=False)[cols].sum().sort_values('posts', ascending=False).head(top)
    text_of = t[t['summary'].fillna('').str.strip() != ''].groupby('shown', sort=False)['summary'].first()
    return [{'title': k, **{c: round(100 * r[f'posts_{c}'] / max(r['posts'], 1)) for c in CLASSES},
             'text': text_of.get(k, '')} for k, r in agg.iterrows()]


N_PEAKS = 5             # annotated peaks on the Sentiment & Topic Trend slide
TOP_TREND = 6           # labels in the topic share strip; the rest is Lainnya


def label_series(per_bin, table):
    """per_bin (rows of Bin, Topic, posts, positive, neutral, negative, accounts) summed by slide label, indexed
    (label, Bin). Accounts are summed over the merged topics, so an account active in two of them counts twice."""
    d = per_bin.assign(shown=per_bin['Topic'].map(names(table)).fillna(OTHER))
    return d.groupby(['shown', 'Bin'])[['posts', *CLASSES, 'accounts']].sum()


def label_shares(per_bin, table, top=TOP_TREND):
    """Share of each bin's mentions per label (Bin x label): the `top` largest labels, then Lainnya with the rest."""
    w = label_series(per_bin, table)['posts'].unstack(level=0, fill_value=0)
    order = w.sum().drop(OTHER, errors='ignore').sort_values(ascending=False).index[:top]
    w = w[list(order)].assign(**{OTHER: w.drop(columns=list(order)).sum(axis=1)})
    return w.div(w.sum(axis=1).where(lambda x: x > 0), axis=0).fillna(0)


def find_peaks(active, freq, n=N_PEAKS):
    """The n highest local maxima of active accounts, at least a day apart (edges count), in time order."""
    from scipy.signal import find_peaks as peaks
    per_day = max(1, pd.Timedelta('1D') // pd.Timedelta(freq))
    idx, _ = peaks(np.r_[-1, active.to_numpy(float), -1], distance=per_day)
    idx = [i - 1 for i in idx if active.iloc[i - 1] > 0]
    return sorted(active.index[i] for i in sorted(idx, key=lambda i: -active.iloc[i])[:n])


def peak_topics(per_bin, table, when, k=2):
    """The k labels with most mentions in bin `when` (Lainnya left out) and their share of the bin's mentions."""
    at = label_series(per_bin, table)['posts'].xs(pd.Timestamp(when), level='Bin')
    total = at.sum()
    at = at.drop(OTHER, errors='ignore').sort_values(ascending=False).head(k)
    return [{'label': lab, 'posts': int(v), 'share': round(v / total, 3)} for lab, v in at.items() if v > 0]


def peak_examples(posts, topic, when, freq, n=4):
    """The n most engaged distinct texts with a topic in bin `when`: what Claude reads to write the peak note."""
    inside = (posts['Date'].dt.floor(freq) == pd.Timestamp(when)) & topic.ne(-1).to_numpy()
    return examples(posts[inside], n) if inside.any() else []
