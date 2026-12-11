"""`cli.py edit`: chat edits on the latest deck version, made in place so hand edits from PowerPoint survive (T13).

    cli.py edit --run RUN_DIR --list [--base FILE]
        -> every slide: its number, title, slide key and the rastack boxes on it (what the ops refer to)
    cli.py edit --run RUN_DIR --ops ops.json [--base FILE] [--no-pdf]
        -> RUN_DIR/deck_v<N+1>.pptx (+ PDF); older versions stay

The base is the run's latest deck_vN.pptx, or --base: a deck the user edited by hand and uploaded. Slides are
numbered as PowerPoint shows them (cover = 1). The builder names its shapes `rastack|<slide key>|<slot>`
(deck.shape_name) and PowerPoint keeps those names through hand edits, so refresh finds the charts and tables to swap
even after the user moved or resized them; a box the user deleted is left deleted.

ops.json, a list applied in order (a slide number means the deck as it is when that op runs):
    {"op": "replace", "slide": 7, "find": "old words", "replace": "new words"}
        any text on the slide (text boxes, tables, groups) and its speaker notes; inside one run the run keeps its
        formatting, across runs the paragraph takes its first run's formatting
    {"op": "set", "slide": 7, "slot": "text" | "closing" | "recap" | "notes", "text": "line\\nline"}
        a whole box rewritten, a paragraph per line; paragraph i keeps the formatting of the box's paragraph i
    {"op": "delete", "slide": 7}
    {"op": "move", "slide": 7, "to": 3}
    {"op": "duplicate", "slide": 7}                       the copy lands right after it
    {"op": "refresh", "issue": "<label>"}                 after `cli.py label`: swap that issue's topic charts,
        Issues Recap for the current ones (deck.json, figures/), keeping their place and size
Page numbers (deck.PAGE boxes) follow the slide order after the ops.
"""
import copy
import json
from pathlib import Path

from pptx import Presentation

from . import deck
from .template import _delete, _set, duplicate

REFRESH_TYPES = ('topic_trend', 'topic_space', 'percakapan', 'topic_bipartite', 'topic_projection')
REFRESH_SLOTS = ('chart', 'map', 'recap', 'table')   # drawn from the topic labels; analysis texts are the narrative's


def paragraphs(shapes):
    """Every text paragraph in shapes: text boxes, groups, table cells."""
    for sh in shapes:
        if sh.shape_type == 6:                                  # group
            yield from paragraphs(sh.shapes)
        elif sh.has_text_frame:
            yield from sh.text_frame.paragraphs
        elif sh.has_table:
            for row in sh.table.rows:
                for cell in row.cells:
                    yield from cell.text_frame.paragraphs


def _slide(prs, n):
    slides = list(prs.slides)
    if not isinstance(n, int) or not 1 <= n <= len(slides):
        raise ValueError(f'slide {n} tidak ada; deck punya {len(slides)} slide (sampul = 1)')
    return slides[n - 1]


def _named(slide, slot):
    found = [sh for sh in slide.shapes if (deck.parse_name(sh.name) or (None, None))[1] == slot]
    if not found:
        have = sorted({k[1] for sh in slide.shapes if (k := deck.parse_name(sh.name))})
        raise ValueError(f'slide ini tidak punya kotak "{slot}" dari rastack; ada: {have}')
    return found[0]


def replace(slide, find, new):
    """Replace `find` in every paragraph of the slide and its notes; returns how many paragraphs changed."""
    paras = list(paragraphs(slide.shapes))
    if slide.has_notes_slide:
        paras += list(slide.notes_slide.notes_text_frame.paragraphs)
    hit = 0
    for p in paras:
        if find not in p.text:
            continue
        hit += 1
        runs = [r for r in p.runs if find in r.text]
        for r in runs:
            r.text = r.text.replace(find, new)
        if not runs:                                            # spans runs
            _set(p, p.text.replace(find, new))
    return hit


def set_text(slide, slot, text):
    """Rewrite a whole box, a paragraph per line; paragraph i keeps the formatting of the box's paragraph i."""
    if slot == 'notes':
        slide.notes_slide.notes_text_frame.text = str(text)
        return
    tf = _named(slide, slot).text_frame
    lines = str(text).split('\n')
    body = tf._txBody
    while len(tf.paragraphs) < len(lines):
        body.append(copy.deepcopy(tf.paragraphs[-1]._p))
    for p in tf.paragraphs[len(lines):]:
        body.remove(p._p)
    for p, line in zip(tf.paragraphs, lines):
        if p.runs:
            _set(p, line)
        else:
            p.add_run().text = line


def move(prs, n, to):
    ids = prs.slides._sldIdLst
    if not isinstance(to, int) or not 1 <= to <= len(ids):
        raise ValueError(f'posisi {to} tidak ada; deck punya {len(ids)} slide')
    _slide(prs, n)
    el = ids[n - 1]
    ids.remove(el)
    ids.insert(to - 1, el)


def copy_slide(prs, n):
    src = _slide(prs, n)
    new = duplicate(prs, src)
    if src.has_notes_slide:
        new.notes_slide.notes_text_frame.text = src.notes_slide.notes_text_frame.text
    move(prs, len(prs.slides), n + 1)


def _swap_picture(slide, old, path):
    """The new figure (a picture, or a group with its annotation text boxes) at the old one's place and width, its
    height following the new image's aspect, in the old one's place in the z-order."""
    font = next((r.font.name for p in paragraphs([old]) for r in p.runs if r.font.name), None)
    new = deck.place_image(slide, path, (old.left, old.top, old.width, 10 ** 10), font)
    new.name = old.name
    old._element.addprevious(new._element)
    old._element.getparent().remove(old._element)


def _rebuild(old, place):
    """Replace a text box / table by place((left, top, width, height), font) at the same place, size and z-order."""
    font = next((r.font.name for p in paragraphs([old]) for r in p.runs if r.font.name), None)
    new = place((old.left, old.top, old.width, old.height), font)
    new.name = old.name
    old._element.addprevious(new._element)                     # lxml moves it: the old box's place in the z-order
    old._element.getparent().remove(old._element)


def refresh(prs, issue, run_dir, spec):
    """Swap the issue's label-driven boxes for the current ones; returns how many were swapped."""
    from .narrative import slide_key
    specs = {slide_key(sl): sl for sl in spec['slides']}
    n = 0
    for slide in prs.slides:
        for sh in list(slide.shapes):
            key, slot = deck.parse_name(sh.name) or (None, None)
            sl = specs.get(key)
            if not sl or sl.get('issue') != issue or sl['type'] not in REFRESH_TYPES or slot not in REFRESH_SLOTS:
                continue
            if slot in sl.get('images', {}):
                _swap_picture(slide, sh, Path(run_dir) / sl['images'][slot])
            elif slot == 'recap':
                _rebuild(sh, lambda box, font, s=slide, sl=sl: deck.place_recap(s, sl['recap'], box, font))
            elif slot == 'table':
                _rebuild(sh, lambda box, font, s=slide, sl=sl: deck.place_table(s, sl['table'], box, font))
            else:
                continue
            n += 1
    return n


def renumber(prs):
    """Page numbers follow the slide order (cover = 0, so the first content slide is 1, as the builder does)."""
    for i, slide in enumerate(prs.slides):
        for sh in slide.shapes:
            if sh.name == deck.PAGE and sh.has_text_frame and sh.text_frame.paragraphs[0].runs:
                _set(sh.text_frame.paragraphs[0], str(i))


def apply(prs, op, run_dir):
    kind = op.get('op')
    if kind == 'replace':
        if not replace(_slide(prs, op['slide']), op['find'], op['replace']):
            raise ValueError(f'"{op["find"]}" tidak ditemukan di slide {op["slide"]}')
    elif kind == 'set':
        set_text(_slide(prs, op['slide']), op['slot'], op['text'])
    elif kind == 'delete':
        _delete(prs, {_slide(prs, op['slide']).slide_id})
    elif kind == 'move':
        move(prs, op['slide'], op['to'])
    elif kind == 'duplicate':
        copy_slide(prs, op['slide'])
    elif kind == 'refresh':
        spec = json.loads((Path(run_dir) / 'deck.json').read_text(encoding='utf-8'))
        if not refresh(prs, op['issue'], run_dir, spec):
            raise ValueError(f'tidak ada grafik / tabel topik isu "{op["issue"]}" dari rastack di deck ini')
    else:
        raise ValueError(f'op tidak dikenal: {kind}; pilihan: replace, set, delete, move, duplicate, refresh')


def listing(prs):
    rows = []
    for i, slide in enumerate(prs.slides, 1):
        named = [k for sh in slide.shapes if (k := deck.parse_name(sh.name))]
        title = next((sh.text_frame.text for sh in slide.shapes if (deck.parse_name(sh.name) or ('', ''))[1] == 'title'),
                     None) or next((p.text for p in paragraphs(slide.shapes) if p.text.strip()), '')
        notes = slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip()
        rows.append(f'{i:>3}. {title.strip()[:60]} | {named[0][0] if named else "-"} | '
                    f'{", ".join(sorted({s for _, s in named} - {"title"})) or "-"}{" | catatan" if notes else ""}')
    return rows


def run(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='cli.py edit')
    ap.add_argument('--run', required=True)
    ap.add_argument('--base', help='a deck the user edited and uploaded (default: the latest deck_vN.pptx)')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--ops')
    ap.add_argument('--no-pdf', action='store_true')
    a = ap.parse_args(argv)
    run_dir = Path(a.run)
    vs = deck.versions(run_dir)
    if not a.base and not vs:
        raise SystemExit(f'Belum ada deck_vN.pptx di {run_dir}; jalankan cli.py deck dulu')
    base = Path(a.base) if a.base else vs[-1]
    try:
        prs = Presentation(base)
    except Exception as e:                                      # the user's upload, not a rastack fault
        raise SystemExit(f'FILE TIDAK DIKENALI: {base.name}: tidak bisa dibuka sebagai .pptx ({type(e).__name__})')
    if a.list:
        print(f'{base.name}:\n' + '\n'.join(listing(prs)))
        return 0
    if not a.ops:
        ap.error('pakai --ops ops.json atau --list')
    ops = json.loads(Path(a.ops).read_text(encoding='utf-8'))
    for i, op in enumerate(ops, 1):
        try:
            apply(prs, op, run_dir)
        except (ValueError, KeyError) as e:                    # nothing is saved: fix ops.json and run again
            why = f'kunci {e} tidak ada' if isinstance(e, KeyError) else e
            raise SystemExit(f'Suntingan {i} ({op.get("op")}) ditolak: {why}. Belum ada yang disimpan.')
    renumber(prs)
    out = run_dir / f'deck_v{(deck.version_of(vs[-1]) if vs else 0) + 1}.pptx'
    prs.save(out)
    from . import history
    history.set_latest(run_dir, out)
    print(f'Deck: {out} (dari {base.name}, {len(ops)} suntingan, {len(prs.slides)} slide)')
    if not a.no_pdf:
        pdf, msg = deck.export_pdf(out)
        print(msg if not pdf else f'PDF: {pdf}')
    return 0
