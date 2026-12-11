"""`cli.py analyze`: exports in, numbers + charts out, written to a run folder.

    cli.py inspect --files A.xlsx [B.xlsx ...]          -> period, rows, bins per candidate width (ask the user)
    cli.py sample  --out RUN_DIR --files A.xlsx [B.xlsx ...] --news keep|exclude [--issues issues.json]  -> cepat only
    cli.py analyze --out RUN_DIR --files A.xlsx [B.xlsx ...] --freq 6h --speed cepat|lengkap --news keep|exclude
                   [--issues issues.json]
                   [--topic-rules topic_rules.json] [--show-from 2026-11-02 --show-to 2026-11-08]
                   [--start 2026-10-16] [--end 2026-11-16]

Two windows: the topic model trains on all the uploaded data (optionally cut by --start / --end); every chart and
slide number covers only the report period the user chose (--show-from / --show-to, inclusive days; the whole data
when left out).

--freq is the bin width, --speed the time budget and --news whether the News platform stays in the run (all the
user's choice); analyze refuses to guess any of them.
Speed tiers: cepat = rule topics, word cloud; lengkap adds BERTopic and the network across platforms. The forecast
and the agentic simulation (the revan tier) are on hold in rastack/dev. Topics: lengkap fits BERTopic per issue;
--speed cepat needs --topic-rules, which Claude writes after reading
topic_sample.json: {"<issue label>": [{"label", "keywords", "required", "min_hits", "exact_word"}, ...]}.

    cli.py label --run RUN_DIR --labels topic_labels.json     -> names topics after analyze (lengkap, or a rename)

topic_labels.json: {"<issue label>": {"<topic id>": "<short label>" or {"label": ..., "summary": ...}, ...,
                                        "peaks": {"<peak bin as in analysis.json>": "<short note>", ...}}}.
A topic named "Lainnya" joins Lainnya; topics given the same label are merged. The summary (2-3 sentences, data
first) is the Issues Recap text; a peak note (one line, what drove that peak, from the peak's examples) is drawn
on the Sentiment & Topic Trend chart. Rebuilds everything that depends on labels (topic_outputs) and updates
analysis.json, the topik sheet and deck.json.
issues.json is a list of {"label", "keywords", "required", "min_hits", "exact_word"} (the last three optional),
the same knobs as feature_extraction.ipynb. Without it the whole data is one issue called 'Semua'.
Writes RUN_DIR/analysis.json (the contract SKILL.md reads), RUN_DIR/figures/*.png and RUN_DIR/hasil_analisis.xlsx
(every table the user may want to open: summary, account counts per bin, topics, network, words). No parquet: the
user opens Excel.
"""
import argparse
import json
import re
from pathlib import Path

import pandas as pd

from . import charts, data, features, network, text, topics

MIN_ACTIVE = 7      # a bin with fewer active accounts has no measurable tone: m = NaN


def issue_rows(posts, issue):
    """The issue's filter and the raw rows it keeps: only the uploaded files named in "files" (when given), then
    the keyword filter (all rows when it has no keywords)."""
    if issue.get('files'):
        names = {Path(f).name for f in issue['files']}
        unknown = names - set(posts['File'])
        if unknown:
            raise SystemExit(f'Isu "{issue["label"]}": file {sorted(unknown)} tidak diunggah; ada: {sorted(set(posts["File"]))}')
        posts = posts[posts['File'].isin(names)]
    rule = {k: issue[k] for k in data.FILTER_KEYS if k in issue}
    keep = rule.get('keywords') or rule.get('required')
    return rule, (posts[data.keyword_mask(posts, **rule)] if keep else posts)


def read_issues(path):
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else [{'label': 'Semua'}]


def sample(argv):
    """cepat route, step 1: what Claude reads per issue to write the topic rules (RUN_DIR/topic_sample.json)."""
    ap = argparse.ArgumentParser(prog='cli.py sample')
    for k in ('--out', '--issues', '--start', '--end'):
        ap.add_argument(k, required=k == '--out')
    ap.add_argument('--files', nargs='+', required=True)
    ap.add_argument('--news', required=True, choices=['keep', 'exclude'],
                    help="the user's answer at the News gate: keep the News platform or exclude it from the whole run")
    a = ap.parse_args(argv)
    posts, _ = data.load(a.files, a.start, a.end, news=a.news == 'keep')
    out = {}
    for issue in read_issues(a.issues):
        _, sub = issue_rows(posts, issue)
        out[issue['label']] = topics.sample(sub) if len(sub) else {'rows': 0}
        print(f"{issue['label']}: {len(sub):,} unggahan, {out[issue['label']].get('unique_texts', 0):,} teks unik")
    path = Path(a.out) / 'topic_sample.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
    print(f'Sampel topik: {path}')
    return 0


def run_topics(sub, label, speed, rules):
    """Topic id per raw row by the speed route, and the model report."""
    if speed != 'cepat':
        return topics.fit(sub['Text'], speed)
    if label not in rules:
        raise SystemExit(f'topic_rules.json tidak punya aturan untuk isu "{label}"')
    return topics.assign_rules(sub, rules[label])


def topic_outputs(v, run_dir):
    """Everything that depends on the topic labels, (re)built from the topic table and the run's cache: Percakapan
    chart, topic map, peak topics and the Sentiment & Topic Trend chart. analyze calls it once; cli.py label calls
    it again after renaming or merging topics."""
    cache, s, table = Path(run_dir) / 'cache', v['slug'], v['topics']['table']
    per_bin = pd.read_csv(cache / f'{s}_topic_bin.csv', parse_dates=['Bin'])
    bins = pd.read_csv(cache / f'{s}_bins.csv', index_col='Bin', parse_dates=['Bin'])
    v0, v1 = map(pd.Timestamp, v['view'])                                        # report period: what is drawn
    bins, shown = bins.loc[v0:v1], per_bin[per_bin['Bin'].between(v0, v1)]
    charts.percakapan(topics.percakapan(table), v['charts']['percakapan'])
    if 'topic_map' in v['charts']:
        charts.topic_map(pd.read_csv(cache / f'{s}_map.csv'), topics.names(table), v['charts']['topic_map'])
    for pk in v['peaks']:
        pk['topics'] = topics.peak_topics(per_bin, table, pk['bin'])
    charts.topic_trend(bins, topics.label_shares(shown, table), v['peaks'], v['charts']['topic_trend'])


def topic_network(v, run_dir):
    """The topic-author map and its account projection from the cached account -- topic edges, drawn with the
    current topic labels (analyze, and cli.py label after a rename)."""
    path = Path(run_dir) / 'cache' / f'{v["slug"]}_topic_author.csv'
    if not path.exists():
        return
    B, P, v['topic_network'] = network.topic_author(pd.read_csv(path), topics.names(v['topics']['table']))
    v['topic_network']['bipartite'] = network.bipartite_facts(B)
    v['topic_network']['camps'] = network.projection_facts(P)
    v['topic_network']['draft'] = {'bipartite': network.draft_bipartite(B),
                                   'projection': network.draft_projection(P, v['topic_network'])}
    label = v['topics'].get('issue', '')
    charts.topic_bipartite(B, label, v['charts']['topic_bipartite'])
    charts.topic_projection(P, label, v['charts']['topic_projection'])


CANDIDATE_FREQS = ['1h', '3h', '6h', '12h', '1D']


def inspect(argv):
    """Summary of the uploaded files and the bin-width options, for the question to the user."""
    ap = argparse.ArgumentParser(prog='cli.py inspect')
    ap.add_argument('--files', nargs='+', required=True)
    ap.add_argument('--start')
    ap.add_argument('--end')
    a = ap.parse_args(argv)
    posts, stats = data.load(a.files, a.start, a.end)
    if posts.empty:
        print('DATA KOSONG setelah dibersihkan:', stats)
        return 1
    first, last = posts['Date'].min(), posts['Date'].max()
    print(f'{stats["kept"]:,} baris dari {stats["files"]} file, {first:%d %b %Y %H:%M} - {last:%d %b %Y %H:%M}')
    print('Platform:', posts['Media'].value_counts().to_dict(), '(tanyakan: News disertakan atau dikeluarkan?)')
    holes = features.gaps(posts['Date'])
    if holes:                                    # ask the user: missing export, or the period really was empty?
        print('CELAH DATA (hari tanpa unggahan; model membacanya sebagai nol):',
              ', '.join(f'{a:%d %b} - {b:%d %b} ({n} hari)' for a, b, n in holes))
    print('Pilihan lebar bin (jumlah bin):')
    for f in CANDIDATE_FREQS:
        n = len(features.data_grid(first, last, f))
        mark = '  <- saran' if f == features.pick_freq(first, last) else ''
        print(f'  {f:>4}: {n:>4} bin{mark}')
    return 0


def sheet(label, kind, used):
    """Excel sheet name: at most 31 characters, unique in the workbook."""
    name = f'{label[:30 - len(kind)]} {kind}'.strip()
    while name in used:
        name = name[:-1] + '_'
    used.add(name)
    return name


def slug(label):
    return re.sub(r'[^a-z0-9]+', '_', label.lower()).strip('_') or 'issue'


FLAT_SHEETS = ('topik_bin', 'sna_edge', 'kata', 'topik_akun')     # written without the index


def write_workbook(path, result, tables):
    """One Excel file with every table: 'Ringkasan' (one row per issue) plus, per issue, account counts per bin
    ('akun'), the topics ('topik') and topic counts per bin ('topik_bin'), the network and the word-cloud terms. Returns {issue: {kind: sheet name}} so later steps (cli.py label) can find a sheet."""
    rows = []
    for label, v in result['issues'].items():
        acc = v.get('accounts') or 0
        rows.append({'isu': label, 'unggahan': v.get('posts', 0), 'akun': acc,
                     **{f'{c} %': round(100 * v['shares'][c] / acc, 1) for c in data.CLASSES if acc},
                     'periode': result['period'], 'bin': result['freq']})
    used, names = set(), {}
    with pd.ExcelWriter(path) as w:
        pd.DataFrame(rows).to_excel(w, sheet_name=sheet('Ringkasan', '', used), index=False)
        for label, t in tables.items():
            for kind, df in t.items():
                names.setdefault(label, {})[kind] = sheet(label, kind, used)
                df.to_excel(w, sheet_name=names[label][kind], index=kind not in FLAT_SHEETS)
    return names


def run(argv):
    ap = argparse.ArgumentParser(prog='cli.py analyze')
    ap.add_argument('--out', required=True)
    ap.add_argument('--files', nargs='+', required=True)
    ap.add_argument('--issues')
    ap.add_argument('--start')
    ap.add_argument('--end')
    ap.add_argument('--freq', required=True, help='bin width the user chose, e.g. 6h, 12h, 1D')
    ap.add_argument('--speed', required=True, choices=list(topics.FIT_CAP), help='time budget the user chose')
    ap.add_argument('--topic-rules', help='cepat: topic rules Claude wrote from topic_sample.json')
    ap.add_argument('--show-from', help='first day of the report period the user chose (charts and slides)')
    ap.add_argument('--show-to', help='last day of the report period, inclusive')
    ap.add_argument('--compare', nargs=2, metavar='ISSUE', help='two issue labels for the comparison slide')
    ap.add_argument('--topic-network', action='store_true',
                    help='topic-author network (lengkap only; ask the user whether they need it)')
    ap.add_argument('--news', required=True, choices=['keep', 'exclude'],
                    help="the user's answer at the News gate: keep the News platform or exclude it from the whole run")
    a = ap.parse_args(argv)
    if a.speed == 'cepat' and not a.topic_rules:
        ap.error('--speed cepat butuh --topic-rules (jalankan `cli.py sample` dulu)')
    rules = json.loads(Path(a.topic_rules).read_text(encoding='utf-8')) if a.topic_rules else {}

    out = Path(a.out)
    (out / 'figures').mkdir(parents=True, exist_ok=True)
    posts, stats = data.load(a.files, a.start, a.end, news=a.news == 'keep')
    if posts.empty:
        print('DATA KOSONG setelah dibersihkan:', stats)
        return 1
    start, end = posts['Date'].min(), posts['Date'].max()
    freq = a.freq
    grid = features.data_grid(start, end, freq)                         # topic model: all the data
    lo = pd.Timestamp(a.show_from) if a.show_from else grid[0]
    hi = pd.Timestamp(a.show_to) + pd.Timedelta('1D') if a.show_to else grid[-1] + pd.Timedelta(freq)
    view = grid[(grid >= lo) & (grid < hi)]                              # report period: charts and slides
    if view.empty:
        print(f'Periode laporan {a.show_from} - {a.show_to} di luar data ({grid[0]:%d %b %Y} - {grid[-1]:%d %b %Y})')
        return 1
    view = pd.date_range(view[0], view[-1], freq=freq)                  # keeps .freq, which the binning reads
    period = f'{view[0]:%d %b %Y} - {view[-1]:%d %b %Y}'
    in_view = lambda df: df[(df['Date'] >= view[0]) & (df['Date'] < view[-1] + pd.Timedelta(freq))]  # noqa: E731

    issues = read_issues(a.issues)
    result = {'stats': stats, 'news': a.news, 'period': period, 'freq': freq, 'speed': a.speed, 'start': str(view[0]),
              'end': str(view[-1]), 'train_period': f'{grid[0]:%d %b %Y} - {grid[-1]:%d %b %Y}', 'issues': {}}
    tables, subs = {}, {}
    if a.topic_network and a.speed == 'cepat':
        raise SystemExit('--topic-network hanya untuk --speed lengkap')
    if a.compare and not set(a.compare) <= {i['label'] for i in issues}:
        raise SystemExit(f'--compare {a.compare}: pilih dua label dari {[i["label"] for i in issues]}')
    for issue in issues:
        label = issue['label']
        rule, sub_all = issue_rows(posts, issue)
        sub = in_view(sub_all)
        s = slug(label)
        if sub.empty:
            result['issues'][label] = {'filter': rule, 'posts': 0, 'note': 'tidak ada unggahan yang cocok'}
            print(f'{label}: 0 unggahan cocok dengan filter {rule} di periode laporan')
            continue
        bins_all = features.bin_accounts(sub_all, grid, min_active=MIN_ACTIVE)    # all the data (cache, sheet)
        bins = bins_all.loc[view]                                                 # charts
        d = features.describe(sub)
        f = out / 'figures'
        result['issues'][label] = {
            'slug': s, 'filter': rule, 'posts': len(sub), 'train_posts': len(sub_all), 'accounts': d['accounts'],
            'view': [str(view[0]), str(view[-1])],
            'shares': d['shares'].to_dict(), 'per_media': d['per_media'].to_dict('index'),
            'platforms': d['platforms'].to_dict(),
            'charts': {'overview': charts.sentiment_overview(bins, d, label, period, freq,
                                                             f / f'{s}_sentiment.png')}}
        tables[label] = {'akun': bins_all}
        topic_all, info = run_topics(sub_all, label, a.speed, rules)          # fitted on all the data
        per_bin = topics.summarize(sub_all, topic_all, info, grid, MIN_ACTIVE)[1]  # topic series per bin
        topic = topic_all.loc[sub.index]
        summary = topics.summarize(sub, topic, info, view, MIN_ACTIVE)[0]          # slide numbers: report period
        result['issues'][label]['topics'] = {
            'issue': label, 'model': {k: v for k, v in info.items() if k not in ('keywords', 'labels')},
            'table': summary.reset_index().to_dict('records')}
        tables[label] |= {'topik': summary, 'topik_bin': per_bin.reset_index()}
        v = result['issues'][label]
        cache = out / 'cache'                                  # inputs cli.py label needs to redraw; not for the user
        cache.mkdir(exist_ok=True)
        bins_all.to_csv(cache / f'{s}_bins.csv')
        per_bin.reset_index().to_csv(cache / f'{s}_topic_bin.csv', index=False)
        v['charts'] |= {'percakapan': str(f / f'{s}_percakapan.png'), 'topic_trend': str(f / f'{s}_topic_trend.png')}
        coords = topics.map_coords(sub['Text'], topic, a.speed)
        if coords is not None:
            coords.to_csv(cache / f'{s}_map.csv', index=False)
            v['charts']['topic_map'] = str(f / f'{s}_topic_map.png')
        v['peaks'] = [{'bin': str(t), 'active': int(bins.loc[t, 'active']), 'note': '',
                       'examples': topics.peak_examples(sub, topic, t, freq)}
                      for t in topics.find_peaks(bins['active'], freq)]
        topic_outputs(v, out)
        subs[label] = sub
        if a.speed != 'cepat':                         # network: lengkap
            net = network.build(sub)
            v['sna'] = {k: net[k] for k in ('summary', 'accounts', 'skipped') if k in net}
            if 'skipped' not in net:
                v['sna']['stats'] = network.stats_facts(net['nodes'])
                v['sna']['communities'] = network.community_facts(net, sub, topic)
                v['charts']['sna'] = charts.network(net['graph'], net['nodes'], label, f / f'{s}_sna.png')
                v['charts']['sna_stats'] = charts.centrality_distributions(net['nodes'], label,
                                                                           f / f'{s}_sna_stats.png')
                tables[label] |= {'sna_akun': net['nodes'], 'sna_edge': net['edges']}
        if a.topic_network:                            # lengkap, when the user asked for it
            ta = network.topic_author_edges(sub, topic)
            ta.to_csv(cache / f'{s}_topic_author.csv', index=False)
            v['charts'] |= {'topic_bipartite': str(f / f'{s}_topic_bipartite.png'),
                            'topic_projection': str(f / f'{s}_topic_projection.png')}
            tables[label]['topik_akun'] = ta
            topic_network(v, out)
        res = text.cloud_terms(sub, [*issue.get('keywords', []), *issue.get('required', [])])   # every tier
        if isinstance(res, str):
            v['wordcloud'] = {'skipped': res}
        else:
            terms, counts = res
            v['wordcloud'] = {'posts': counts, 'terms': {k: t.head(30).round(5).to_dict() for k, t in terms.items()}}
            v['charts']['wordcloud'] = charts.wordcloud(terms, counts, label, f / f'{s}_wordcloud.png')
            tables[label]['kata'] = pd.concat({k: t for k, t in terms.items()}, names=['sentimen', 'kata']
                                              ).rename('skor').reset_index()
        print(f'{label}: {len(sub):,} unggahan, {d["accounts"]:,} akun | '
              + ', '.join(f'{c} {v / d["accounts"]:.1%}' for c, v in d['shares'].items()))
    if a.compare and all(k in subs for k in a.compare):
        days = pd.date_range(view[0].floor('1D'), view[-1].floor('1D'), freq='1D')
        daily = {k: features.daily_classes(subs[k], days) for k in a.compare}
        n = {k: result['issues'][k]['accounts'] for k in a.compare}
        result['comparison'] = {
            'issues': list(a.compare), 'accounts': n,
            'net_index': {k: (100 * features.order_param(c)).round(1).set_axis(c.index.strftime('%Y-%m-%d')).to_dict()
                          for k, c in daily.items()},
            'chart': charts.comparison(daily, n, out / 'figures' / 'perbandingan.png')}
    for label, kinds in write_workbook(out / 'hasil_analisis.xlsx', result, tables).items():
        result['issues'][label]['sheets'] = kinds
    (out / 'analysis.json').write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str),
                                       encoding='utf-8')
    from . import history
    history.record_run(out, result)
    print(f'Periode laporan {period} (model topik dilatih {result["train_period"]}), bin {freq}. '
          f'Hasil: {out / "analysis.json"}')
    return 0


def label(argv):
    """Write Claude's topic labels into analysis.json and the topik sheet, and redraw the Percakapan charts."""
    from openpyxl import load_workbook
    ap = argparse.ArgumentParser(prog='cli.py label')
    ap.add_argument('--run', required=True)
    ap.add_argument('--labels', required=True)
    a = ap.parse_args(argv)
    run_dir = Path(a.run)
    analysis = json.loads((run_dir / 'analysis.json').read_text(encoding='utf-8'))
    labels = json.loads(Path(a.labels).read_text(encoding='utf-8'))
    book_path = run_dir / 'hasil_analisis.xlsx'
    book = load_workbook(book_path)
    old_drafts = {}                        # topic-network drafts before relabelling: deck text still equal to them is a draft
    for issue, names in labels.items():
        v = analysis['issues'].get(issue)
        if not v or 'topics' not in v:
            raise SystemExit(f'Isu "{issue}" tidak ada di hasil analisis; pilihan: {list(analysis["issues"])}')
        names = dict(names)
        notes = names.pop('peaks', {})
        unknown_peaks = set(notes) - {pk['bin'] for pk in v['peaks']}
        if unknown_peaks:
            raise SystemExit(f'{issue}: puncak {sorted(unknown_peaks)} tidak ada; pilihan: {[pk["bin"] for pk in v["peaks"]]}')
        for pk in v['peaks']:
            pk['note'] = notes.get(pk['bin'], pk['note'])
        names = {str(t): (n if isinstance(n, dict) else {'label': n}) for t, n in names.items()}
        rows = {str(r['topic']): r for r in v['topics']['table']}
        unknown = set(map(str, names)) - set(rows)
        if unknown:
            raise SystemExit(f'{issue}: topik {sorted(unknown)} tidak ada; pilihan: {sorted(rows, key=int)}')
        top = topics.enrich_ids(v['topics']['table'], analysis['speed'])
        extra = sorted((t for t, n in names.items() if n.get('summary') and t not in top), key=int)
        if extra:
            raise SystemExit(f'{issue}: ringkasan hanya untuk {len(top)} topik terbesar {top}; topik {extra} di luar itu')
        for t, n in names.items():
            rows[t] |= {k: n[k] for k in ('label', 'summary') if k in n}
        ws = book[v['sheets']['topik']]
        head = [c.value for c in ws[1]]
        col = {k: head.index(k) for k in ('topic', 'label', 'summary')}
        for r in ws.iter_rows(min_row=2):
            n = names.get(str(r[col['topic']].value), {})
            for k in ('label', 'summary'):
                if k in n:
                    r[col[k]].value = n[k]
        topic_outputs(v, run_dir)
        old_drafts[issue] = dict(v.get('topic_network', {}).get('draft', {}))
        topic_network(v, run_dir)
        from . import history
        history.update_topics(run_dir, issue, v['topics']['table'])
        print(f'{issue}: {len(names)} topik, {len(notes)} catatan puncak; grafik topik dibuat ulang')
    book.save(book_path)
    deck_path = run_dir / 'deck.json'
    if deck_path.exists():                 # the recap is derived from the labels: refresh it in the existing deck
        spec = json.loads(deck_path.read_text(encoding='utf-8'))
        for sl in spec['slides']:
            if sl.get('issue') in labels and sl['type'] == 'topic_space':
                sl['recap'] = topics.recap(analysis['issues'][sl['issue']]['topics']['table'], analysis['speed'])
            if (sl.get('issue') in labels and sl['type'] in ('topic_bipartite', 'topic_projection')
                    and sl.get('text') == old_drafts[sl['issue']].get(sl['type'][6:])):   # keep the agents' text
                sl['text'] = analysis['issues'][sl['issue']]['topic_network']['draft'][sl['type'][6:]]
        deck_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding='utf-8')
    (run_dir / 'analysis.json').write_text(json.dumps(analysis, indent=1, ensure_ascii=False, default=str),
                                           encoding='utf-8')
    return 0
