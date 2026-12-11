"""The agentic knowledge graph (T14, decision 29): the theory hub and the run history in one graph that the agents
explore step by step instead of reading whole shelves.

    cli.py graph import PATH                               -> the theory a user gives: folder, file or archive
    cli.py graph pending                                   -> hub notes not extracted yet, or changed since
    cli.py graph add-theory --note SHELF/FILE.md --extract X.json
    cli.py graph add-run --run RUN_DIR --extract X.json    -> after the run: the run's actors, frames, events, ...
    cli.py graph search "TEXT" [--kind K] [--shelf S] [--n 12]
    cli.py graph neighbors NODE_ID [--hops 1]
    cli.py graph path NODE_A NODE_B
    cli.py graph stats

Claude does the extraction (no human check) and writes X.json; the script validates and stores it:

    {"nodes": [{"id": "<kind>:<slug>", "kind": "<kind>", "label": "<name>", "desc": "<one or two sentences>"}],
     "edges": [{"src": "<id>", "dst": "<id>", "rel": "<verb_phrase>", "desc": "<why>", "evidence": ["F3", "P2"]}]}

Theory (`add-theory`, per note, cached by the note's content hash in _graph.json inside the laptop's hub, THEORY):
kinds THEORY_KINDS; an edge may point at a node of another note on any shelf (the chains across shelves).
History (`add-run`, into ~/.rastack/history.db next to history.py's tables): kinds HISTORY_KINDS; every edge needs
evidence ids from RUN/evidence.json; an edge may point at theory nodes ("this frame is an instance of that concept").
The script adds the run's skeleton itself (run, issues, enriched topics, peaks, top accounts). Ids are reused across
notes and runs: a new id whose label equals an existing node's label is refused, so search before inventing one.
Re-adding a note or a run replaces its own edges; the first definition of a node id keeps its label.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .narrative import SHELVES, THEORY

GRAPH_FILE = THEORY / '_graph.json'
THEORY_KINDS = ('konsep', 'mekanisme', 'sinyal', 'dampak')   # sinyal: what shows it in rastack's outputs
HISTORY_KINDS = ('run', 'isu', 'topik', 'puncak', 'akun', 'aktor', 'institusi', 'narasi', 'peristiwa', 'rekomendasi')
ID = re.compile(r'^([a-z]+):[a-z0-9][a-z0-9._|@-]*$')
SHELF_NAMES = sorted({s for v in SHELVES.values() for s in v})


# ---------- storage ----------
def theory_store():
    return json.loads(GRAPH_FILE.read_text(encoding='utf-8')) if GRAPH_FILE.exists() else {'notes': {}}


def note_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def hub_notes():
    """{'shelf/file.md': path} of the notes on the agents' shelves ('_' files ignored)."""
    return {f'{p.parent.name}/{p.name}': p for s in SHELF_NAMES for p in sorted((THEORY / s).glob('*.md'))
            if not p.name.startswith('_')}


def _db():
    from .history import connect
    con = connect()
    con.execute('CREATE TABLE IF NOT EXISTS graph_nodes (id TEXT PRIMARY KEY, kind TEXT, label TEXT, "desc" TEXT, '
                'run TEXT, waktu TEXT)')
    con.execute('CREATE TABLE IF NOT EXISTS graph_edges (src TEXT, dst TEXT, rel TEXT, "desc" TEXT, run TEXT, '
                'waktu TEXT, evidence TEXT)')
    return con


def load():
    """networkx MultiDiGraph of the theory graph and the history graph. Node attributes: kind, label, desc and
    source ('shelf/file.md' for theory, the run folder name for history); edge attributes: rel, desc, source,
    evidence."""
    import networkx as nx
    from contextlib import closing
    G = nx.MultiDiGraph()
    for note, entry in theory_store()['notes'].items():
        for n in entry['nodes']:
            if n['id'] not in G:
                G.add_node(n['id'], kind=n['kind'], label=n['label'], desc=n.get('desc', ''), source=note,
                           shelf=note.split('/')[0])
    for note, entry in theory_store()['notes'].items():
        for e in entry['edges']:
            G.add_edge(e['src'], e['dst'], rel=e['rel'], desc=e.get('desc', ''), source=note, evidence='')
    with closing(_db()) as con:
        for i, kind, label, desc, run, _ in con.execute('SELECT * FROM graph_nodes'):
            if i not in G:
                G.add_node(i, kind=kind, label=label, desc=desc, source=Path(run).name, shelf='')
        for src, dst, rel, desc, run, _, ev in con.execute('SELECT * FROM graph_edges'):
            G.add_edge(src, dst, rel=rel, desc=desc, source=Path(run).name, evidence=ev)
    return G


# ---------- validation ----------
def check(extract, kinds, known, need_evidence=None):
    """Problems with an extraction: bad ids or kinds, a new id whose label is taken by an existing node, edges to
    unknown nodes, edges without valid evidence (when need_evidence is the set of known ids)."""
    errs, labels = [], {d['label'].strip().lower(): i for i, d in known.items()}
    mine = {}
    for n in extract.get('nodes', []):
        m = ID.match(str(n.get('id', '')))
        if not m or m[1] != n.get('kind') or n.get('kind') not in kinds:
            errs.append(f'node {n.get("id")}: id harus "<jenis>:<slug>" (huruf kecil) dengan jenis dari {list(kinds)}')
            continue
        if not str(n.get('label', '')).strip():
            errs.append(f'node {n["id"]}: label kosong')
            continue
        same = labels.get(n['label'].strip().lower())
        if n['id'] not in known and same and same != n['id']:
            errs.append(f'node {n["id"]}: label "{n["label"]}" sudah dipakai {same}; pakai id itu')
        mine[n['id']] = n
    for e in extract.get('edges', []):
        for end in ('src', 'dst'):
            if e.get(end) not in mine and e.get(end) not in known:
                errs.append(f'edge {e.get("src")} -> {e.get("dst")}: node {e.get(end)} tidak ada (cari dulu dengan '
                            '`graph search`, atau definisikan di nodes)')
        if not re.match(r'^[a-z_]+$', str(e.get('rel', ''))):
            errs.append(f'edge {e.get("src")} -> {e.get("dst")}: rel harus kata kerja huruf kecil_bergaris_bawah')
        if need_evidence is not None:
            ev = e.get('evidence') or []
            bad = [x for x in ev if x not in need_evidence]
            if not ev or bad:
                errs.append(f'edge {e.get("src")} -> {e.get("dst")}: butuh bukti dari evidence.json'
                            + (f'; tidak dikenal: {bad}' if bad else ''))
    return errs


def _known(G, without_note=None):
    return {i: d for i, d in G.nodes(data=True) if 'label' in d and d.get('source') != without_note}


# ---------- commands: write ----------
def pending():
    """(notes to extract: new or changed, stale entries: notes deleted from the hub)."""
    store, notes = theory_store()['notes'], hub_notes()
    todo = [k for k, p in notes.items() if store.get(k, {}).get('hash') != note_hash(p)]
    return todo, [k for k in store if k not in notes]


def add_theory(note, extract):
    notes = hub_notes()
    if note not in notes:
        raise SystemExit(f'catatan {note} tidak ada di rak; pilihan: {sorted(notes)}')
    if not extract.get('nodes'):
        raise SystemExit(f'{note}: ekstraksi tanpa node')
    store = theory_store()
    theory = {i: d for i, d in _known(load(), without_note=note).items() if d.get('shelf')}   # theory links theory
    errs = check(extract, THEORY_KINDS, theory)
    if errs:
        raise SystemExit(f'ekstraksi {note} ditolak:\n- ' + '\n- '.join(errs))
    store['notes'][note] = {'hash': note_hash(notes[note]),
                            'nodes': [{k: n.get(k, '') for k in ('id', 'kind', 'label', 'desc')} for n in extract['nodes']],
                            'edges': [{k: e.get(k, '') for k in ('src', 'dst', 'rel', 'desc')} for e in extract.get('edges', [])]}
    for k in [k for k in store['notes'] if k not in notes]:          # notes deleted from the hub
        del store['notes'][k]
    GRAPH_FILE.write_text(json.dumps(store, indent=1, ensure_ascii=False), encoding='utf-8')
    return len(extract['nodes']), len(extract.get('edges', []))


# ---------- import: the theory a user gives (first run, or later) ----------
ARCHIVES = ('.zip', '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz')


def _unpack(archive, dest):
    """zip with the standard library (it keeps every path inside dest); any other archive with the laptop's own tar
    (bsdtar on Windows 10+ and macOS also reads rar and 7z) or 7-Zip. False when nothing could open it."""
    if archive.suffix.lower() == '.zip':
        import zipfile
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
        return True
    tools = [Path(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tar.exe')] if os.name == 'nt' else []
    tools += [Path(t) for t in map(shutil.which, ('bsdtar', 'tar', '7z', '7za')) if t]
    for t in (t for t in tools if t.exists()):
        args = ([t, 'x', '-y', f'-o{dest}', archive] if t.stem.lower().startswith('7z')
                else [t, '-xf', archive, '-C', dest])        # GNU tar cannot read rar: it fails and the next tool runs
        if subprocess.run(args, capture_output=True).returncode == 0:
            return True
    return False


def _front_shelf(path):
    """The `rak:` in a note's front matter, or None."""
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    for ln in lines[1:] if lines and lines[0].strip() == '---' else []:
        if ln.strip() == '---':
            break
        if ln.startswith('rak:'):
            return ln.split(':', 1)[1].strip()
    return None


def import_theory(src, inbox):
    """Bring the theory a user gives into the hub. `src` is a folder, one file or an archive (unpacked into `inbox`).
    A ready note, an .md in a folder named after a shelf or with `rak: <shelf>`, is copied to its shelf together with
    its entry from any _graph.json it came with, so it needs no new extraction; a note the hub already has is never
    overwritten. Every other file is a source for pdf-to-note. Returns (copied, conflicts, sources)."""
    src = Path(src)
    if not src.exists():
        raise SystemExit(f'{src} tidak ditemukan.')
    if src.is_file() and src.suffix.lower() in ARCHIVES:
        inbox.mkdir(parents=True, exist_ok=True)
        if not _unpack(src, inbox):
            raise SystemExit(f'Arsip {src.name} tidak bisa dibuka di laptop ini. Minta pengguna mengekstraknya, lalu '
                             'berikan foldernya.')
        src = inbox
    files = [src] if src.is_file() else sorted(
        p for p in src.rglob('*') if p.is_file() and not any(s.startswith(('.', '__MACOSX'))
                                                             for s in p.relative_to(src).parts))
    given = {}
    for g in (p for p in files if p.name == '_graph.json'):
        given |= json.loads(g.read_text(encoding='utf-8')).get('notes', {})
    store, copied, conflicts, sources = theory_store(), [], [], []
    for p in files:
        if p.name.startswith('_') or p.name.lower() == 'readme.md':     # _graph.json, _template.md, the hub README
            continue
        shelf = None
        if p.suffix.lower() == '.md':
            shelf = p.parent.name if p.parent.name in SHELF_NAMES else _front_shelf(p)
        if shelf not in SHELF_NAMES:
            sources.append(p)
            continue
        key, dest = f'{shelf}/{p.name}', THEORY / shelf / p.name
        if dest.exists():
            if dest.read_bytes() != p.read_bytes():
                conflicts.append(key)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
        copied.append(key)
        if given.get(key, {}).get('hash') == note_hash(dest):
            store['notes'][key] = given[key]
    if copied:
        GRAPH_FILE.write_text(json.dumps(store, indent=1, ensure_ascii=False), encoding='utf-8')
    return copied, conflicts, sources


def run_node(run_dir):
    from .history import run_id
    return f'run:{re.sub(r"[^a-z0-9]+", "-", Path(run_dir).name.lower())}-{hashlib.sha1(run_id(run_dir).encode()).hexdigest()[:6]}'


def skeleton(run_dir, analysis):
    """The run's nodes and edges taken straight from analysis.json: run, issues, enriched topics, peaks, accounts."""
    from .topics import OTHER, display_label, enrich_ids
    r = run_node(run_dir)
    nodes = [{'id': r, 'kind': 'run', 'label': f'Run {analysis["period"]} ({Path(run_dir).name})',
              'desc': f'{analysis["speed"]}, bin {analysis["freq"]}'}]
    edges = []
    for label, v in analysis['issues'].items():
        if not v.get('posts'):
            continue
        isu = 'isu:' + re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
        nodes.append({'id': isu, 'kind': 'isu', 'label': label, 'desc': ''})
        s = v['shares']
        edges.append({'src': r, 'dst': isu, 'rel': 'menganalisis',
                      'desc': f'{v["accounts"]} akun; positif {s.get("positive", 0)}, negatif {s.get("negative", 0)}'})
        table = v.get('topics', {}).get('table', [])
        top = set(enrich_ids(table, analysis['speed'])) if table else set()
        for row in table:
            if str(row['topic']) in top and display_label(row) != OTHER:
                t = f'topik:{r[4:]}-{row["topic"]}'
                nodes.append({'id': t, 'kind': 'topik', 'label': f'{display_label(row)} ({analysis["period"]})',
                              'desc': row.get('summary') or row.get('keywords', '')})
                edges.append({'src': isu, 'dst': t, 'rel': 'punya_topik', 'desc': f'{row["posts"]} unggahan'})
        for pk in v.get('peaks', []):
            p = f'puncak:{r[4:]}-{re.sub(r"[^0-9]", "", pk["bin"])[:12]}'
            nodes.append({'id': p, 'kind': 'puncak', 'label': f'Puncak {label} {pk["bin"][:16]}',
                          'desc': pk.get('note', '')})
            edges.append({'src': isu, 'dst': p, 'rel': 'memuncak_pada', 'desc': f'{pk["active"]} akun aktif'})
        for a in v.get('sna', {}).get('accounts', [])[:10]:
            k = 'akun:' + re.sub(r'[^a-z0-9._@-]+', '-', str(a['account']).lower()).strip('-')
            nodes.append({'id': k, 'kind': 'akun', 'label': str(a['account']), 'desc': ''})
            edges.append({'src': isu, 'dst': k, 'rel': 'diangkat_oleh', 'desc': f'reach {a.get("Reach", "")}'})
    return nodes, edges


def add_run(run_dir, extract):
    from contextlib import closing

    from .history import now, run_id
    run_dir = Path(run_dir)
    analysis = json.loads((run_dir / 'analysis.json').read_text(encoding='utf-8'))
    ev = json.loads((run_dir / 'evidence.json').read_text(encoding='utf-8'))
    ids = {x['id'] for b in ev['slides'].values() for x in b['facts'] + b['posts']}
    sk_nodes, sk_edges = skeleton(run_dir, analysis)
    known = _known(load()) | {n['id']: n for n in sk_nodes}
    errs = check(extract, HISTORY_KINDS, known, need_evidence=ids)
    if errs:
        raise SystemExit('ekstraksi run ditolak:\n- ' + '\n- '.join(errs))
    run, when = run_id(run_dir), now()
    with closing(_db()) as con, con:
        con.execute('DELETE FROM graph_edges WHERE run = ?', (run,))
        for n in sk_nodes + extract.get('nodes', []):
            con.execute('INSERT OR IGNORE INTO graph_nodes VALUES (?, ?, ?, ?, ?, ?)',
                        (n['id'], n['kind'], n['label'], n.get('desc', ''), run, when))
        for e in sk_edges + extract.get('edges', []):
            con.execute('INSERT INTO graph_edges VALUES (?, ?, ?, ?, ?, ?, ?)',
                        (e['src'], e['dst'], e['rel'], e.get('desc', ''), run, when, ','.join(e.get('evidence', []))))
    return len(sk_nodes) + len(extract.get('nodes', [])), len(sk_edges) + len(extract.get('edges', []))


# ---------- commands: read ----------
def node_line(G, i):
    d = G.nodes[i]
    where = f'rak {d["shelf"]}, {d["source"]}' if d.get('shelf') else f'run {d.get("source", "")}'
    return f'{i} | {d.get("kind")} | {d.get("label")} | {where}' + (f' | {d["desc"][:160]}' if d.get('desc') else '')


def edge_line(u, v, d):
    ev = f' | bukti {d["evidence"]}' if d.get('evidence') else ''
    return f'{u} --{d["rel"]}--> {v} | {d.get("source", "")}{ev}' + (f' | {d["desc"][:120]}' if d.get('desc') else '')


def search(G, text, kind=None, shelf=None, n=12):
    """Nodes ranked by Model2Vec cosine similarity of 'label. desc' to the text, +0.2 when the text appears in
    the label."""
    import numpy as np

    from .topics import embedder
    cand = [i for i, d in G.nodes(data=True) if 'label' in d and (not kind or d['kind'] == kind)
            and (not shelf or d.get('shelf') == shelf)]
    if not cand:
        return []
    m = embedder()
    docs = m.encode([f'{G.nodes[i]["label"]}. {G.nodes[i].get("desc", "")}' for i in cand])
    q = m.encode([text])[0]
    sim = docs @ q / (np.linalg.norm(docs, axis=1) * np.linalg.norm(q) + 1e-12)
    sim += np.array([0.2 if text.lower() in G.nodes[i]['label'].lower() else 0 for i in cand])
    return [(cand[j], float(sim[j])) for j in np.argsort(-sim)[:n]]


def neighbors(G, node, hops=1, limit=60):
    import networkx as nx
    if node not in G:
        raise SystemExit(f'node {node} tidak ada; cari dulu dengan `graph search`')
    near = nx.ego_graph(G.to_undirected(as_view=True), node, radius=hops)
    edges = [(u, v, d) for u, v, d in G.edges(data=True) if u in near and v in near]
    return list(near), edges[:limit], len(edges)


def path(G, a, b):
    import networkx as nx
    for x in (a, b):
        if x not in G:
            raise SystemExit(f'node {x} tidak ada; cari dulu dengan `graph search`')
    try:
        nodes = nx.shortest_path(G.to_undirected(as_view=True), a, b)
    except nx.NetworkXNoPath:
        return None
    steps = []
    for u, v in zip(nodes, nodes[1:]):
        if G.has_edge(u, v):
            steps.append((u, v, next(iter(G.get_edge_data(u, v).values()))))
        else:
            steps.append((v, u, next(iter(G.get_edge_data(v, u).values()))))
    return nodes, steps


def run(argv):
    ap = argparse.ArgumentParser(prog='cli.py graph')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('import').add_argument('path')
    sub.add_parser('pending')
    sub.add_parser('stats')
    p = sub.add_parser('add-theory')
    p.add_argument('--note', required=True)
    p.add_argument('--extract', required=True)
    p = sub.add_parser('add-run')
    p.add_argument('--run', required=True)
    p.add_argument('--extract', required=True)
    p = sub.add_parser('search')
    p.add_argument('text')
    p.add_argument('--kind')
    p.add_argument('--shelf', choices=SHELF_NAMES)
    p.add_argument('--n', type=int, default=12)
    p = sub.add_parser('neighbors')
    p.add_argument('node')
    p.add_argument('--hops', type=int, default=1)
    p = sub.add_parser('path')
    p.add_argument('a')
    p.add_argument('b')
    a = ap.parse_args(argv)
    if a.cmd == 'import':
        from collections import Counter
        from datetime import datetime
        copied, conflicts, sources = import_theory(a.path, THEORY.parent / 'theory-inbox'
                                                   / datetime.now().strftime('%Y%m%d-%H%M%S'))
        per_shelf = ', '.join(f'{s} {n}' for s, n in sorted(Counter(k.split('/')[0] for k in copied).items()))
        print(f'Hub teori: {THEORY}\n{len(copied)} catatan disalin' + (f' ({per_shelf})' if copied else ''))
        if conflicts:
            print('Tidak ditimpa, hub sudah punya versi lain: ' + ', '.join(conflicts))
        todo = pending()[0]
        if todo:
            print(f'{len(todo)} catatan di hub belum masuk graf: lihat graph pending.')
        if sources:
            print('Perlu diubah jadi catatan dengan rastack-pdf-to-note, satu per satu:\n  '
                  + '\n  '.join(map(str, sources)))
        return 0
    if a.cmd == 'pending':
        todo, stale = pending()
        if not hub_notes():
            print(f'HUB TEORI KOSONG ({THEORY}): tawarkan menambah teori (SKILL.md, Persiapan); tanpa teori, narasi '
                  'hanya dari data.')
        print('Semua catatan sudah diekstrak.' if not todo else 'Perlu diekstrak (baru atau berubah):\n  '
              + '\n  '.join(todo))
        if stale:
            print('Dihapus dari hub (dibuang saat ekstraksi berikutnya): ' + ', '.join(stale))
        return 0
    if a.cmd in ('add-theory', 'add-run'):
        extract = json.loads(Path(a.extract).read_text(encoding='utf-8'))
        n, e = add_theory(a.note, extract) if a.cmd == 'add-theory' else add_run(a.run, extract)
        print(f'Graf: {n} node, {e} edge disimpan ({a.note if a.cmd == "add-theory" else Path(a.run).name})')
        return 0
    G = load()
    if a.cmd == 'stats':
        from collections import Counter
        print(f'{G.number_of_nodes()} node, {G.number_of_edges()} edge; per jenis: '
              f'{dict(Counter(d.get("kind") for _, d in G.nodes(data=True)))}')
    elif a.cmd == 'search':
        hits = search(G, a.text, a.kind, a.shelf, a.n)
        print('\n'.join(f'{s:.2f} | {node_line(G, i)}' for i, s in hits) or 'Graf masih kosong.')
    elif a.cmd == 'neighbors':
        nodes, edges, total = neighbors(G, a.node, a.hops)
        print('\n'.join(node_line(G, i) for i in nodes) + '\n\n' + '\n'.join(edge_line(*e) for e in edges)
              + (f'\n... {total - len(edges)} edge lagi; persempit dengan --hops 1' if total > len(edges) else ''))
    else:
        res = path(G, a.a, a.b)
        print('Tidak ada jalur.' if res is None else
              '\n'.join(node_line(G, i) for i in res[0]) + '\n\n' + '\n'.join(edge_line(*e) for e in res[1]))
    return 0
