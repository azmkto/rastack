"""Deck building and PDF export.

A deck is described by deck.json (the "spec"), which Claude can read and edit:

    {"title": "Big Data Analytics", "subtitle": "Isu A", "date": "November 2026",
     "slides": [{"type": "sentiment", "title": ["SENTIMEN", "ISU A"],
                 "images": {"trend": "figures/x_trend.png", ...}, "text": {...}}]}

`title` of a slide is [accent word(s), rest]: the first part is drawn in the accent color, as the
GREAT template does. Image and text slots are placed by LAYOUTS as fractions of the body area, so the
same spec fills the plain default and any user template.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Inches, Pt

# slot name -> (left, top, width, height) as fractions of the body area: the full slide width, from BODY_TOP of the
# slide height to the bottom. Taken from the user's revised deck (20 Nov 2026, 20 x 11.25 in, body from 1.3 in):
# every deck uses it, plain or template, at any slide size.
BODY_TOP = 1.3 / 11.25
LAYOUTS = {
    'sentiment': {'overview': (0.0025, 0.001, 0.994, 0.961)},       # one great monthly_overview figure
    'topic_trend': {'chart': (0.025, 0.062, 0.95, 0.806)},           # sentiment trend, peak notes, topic shares
    'topic_space': {'map': (0.025, 0.045, 0.38, 0.848), 'recap': (0.399, 0.017, 0.584, 0.938)},
    'percakapan': {'chart': (0.0255, 0.095, 0.932, 0.798)},
    'sna': {'chart': (0.0825, 0.045, 0.4175, 0.869), 'text': (0.4995, 0.0, 0.4675, 0.943)},
    'sna_stats': {'chart': (0.046, 0.042, 0.5695, 0.917), 'text': (0.6325, 0.078, 0.352, 0.807)},
    'topic_bipartite': {'chart': (0.046, 0.042, 0.5695, 0.917), 'text': (0.6325, 0.078, 0.352, 0.807)},
    'topic_projection': {'chart': (0.0825, 0.045, 0.4175, 0.869), 'text': (0.4995, 0.0, 0.4675, 0.943)},
    'wordcloud': {'chart': (0.025, 0.062, 0.95, 0.752)},
    'comparison': {'chart': (0.025, 0.04, 0.95, 0.92)},
    # closing slides (political adjustment): panels with a header band; analyses two to a slide (deck.pages)
    'analysis': {'panels': (0.05, 0.0, 0.892, 0.98)},
    'conclusion': {'panels': (0.05, 0.02, 0.892, 0.96)},
}
REF_WIDTH = 20                      # slide width (in) the layout's type sizes are given for
TEXT_SIZE = {'sna': 22, 'sna_stats': 22, 'topic_bipartite': 20, 'topic_projection': 20}
PANEL = {'heading': 29, 'body': 21, 'conclusion': 24, 'recommendations': 20, 'band': 1.28}   # pt, band height in in
PLAIN = {'width': Inches(13.333), 'height': Inches(7.5), 'bar': Inches(0.85), 'margin': Inches(0.35),
         'dark': RGBColor(0x26, 0x32, 0x38), 'accent': RGBColor(0x4F, 0xC3, 0xF7), 'font': 'Calibri'}


# ---------- spec ----------
def draft_spec(analysis, run_dir):
    """Default deck.json from analysis.json: a cover, the sentiment slides, the comparison slide (when asked), per
    issue the topic slides (trend, Topic Space / Issues Recap, Percakapan), the SNA and word-cloud slides (when asked).
    The forecast and Simulasi slides are on hold (rastack/dev)."""
    issues = {k: v for k, v in analysis['issues'].items() if v.get('posts')}
    rel = lambda p: str(Path(p).relative_to(run_dir))  # noqa: E731
    slides = [{'type': 'sentiment', 'issue': label, 'title': ['SENTIMEN', label.upper()],
               'images': {'overview': rel(v['charts']['overview'])}} for label, v in issues.items()]
    if analysis.get('comparison'):
        slides.append({'type': 'comparison', 'title': ['PERBANDINGAN', 'SENTIMEN'],
                       'images': {'chart': rel(analysis['comparison']['chart'])}})
    from .topics import recap
    for label, v in issues.items():
        c = v.get('charts', {})
        if 'topic_trend' in c:
            slides.append({'type': 'topic_trend', 'issue': label, 'title': ['SENTIMENT & TOPIC TREND', label.upper()],
                           'images': {'chart': rel(c['topic_trend'])}})
        if 'topic_map' in c:
            slides.append({'type': 'topic_space', 'issue': label, 'title': ['TOPIC SPACE', label.upper()],
                           'images': {'map': rel(c['topic_map'])}, 'recap': recap(v['topics']['table'], analysis['speed'])})
        if 'percakapan' in c:
            slides.append({'type': 'percakapan', 'issue': label, 'title': ['PERCAKAPAN', label.upper()],
                           'images': {'chart': rel(c['percakapan'])}})
        if 'sna' in c:
            from .network import draft_network, draft_stats
            from .topics import names
            slides.append({'type': 'sna', 'issue': label, 'title': ['SOCIAL NETWORK', label.upper()],
                           'images': {'chart': rel(c['sna'])},
                           'text': draft_network(v['sna'], names(v['topics']['table']))})
            slides.append({'type': 'sna_stats', 'issue': label, 'title': ['STATISTIK JARINGAN', label.upper()],
                           'images': {'chart': rel(c['sna_stats'])}, 'text': draft_stats(v['sna'])})
        if 'topic_bipartite' in c:
            for kind, title in (('bipartite', 'TOPIC-AUTHOR NETWORK'), ('projection', 'PROYEKSI AKUN')):
                slides.append({'type': f'topic_{kind}', 'issue': label, 'title': [title, label.upper()],
                               'images': {'chart': rel(c[f'topic_{kind}'])},
                               'text': v['topic_network']['draft'][kind]})
        if 'wordcloud' in c:
            slides.append({'type': 'wordcloud', 'issue': label, 'title': ['WORD CLOUD', label.upper()],
                           'images': {'chart': rel(c['wordcloud'])}})
    start = analysis['start'][:10]
    months = 'Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember'.split()
    return {'title': 'Big Data Analytics', 'subtitle': ', '.join(issues),
            'date': f'{months[int(start[5:7]) - 1]} {start[:4]}', 'slides': slides}


def pages(slides):
    """The deck's slides as pages: consecutive Analysis slides two to a page (user, 20 Nov), as one dict with
    'items'; every other slide as it is."""
    out = []
    for sl in slides:
        prev = out[-1] if out else None
        if sl['type'] == 'analysis' and prev and prev['type'] == 'analysis' and len(prev['items']) < 2:
            prev['items'].append(sl)
            prev['notes'] = '\n\n'.join(x for x in (prev.get('notes'), sl.get('notes')) if x)
        elif sl['type'] == 'analysis':
            out.append({**sl, 'items': [sl]})
        else:
            out.append(sl)
    return out


def _bullet(p, size):
    """A bullet ('•') with a hanging indent on paragraph p (python-pptx has no API for it)."""
    from lxml import etree
    from pptx.oxml.ns import qn
    pPr = p._p.get_or_add_pPr()
    indent = int(Pt(size) * 1.1)
    pPr.set('marL', str(indent))
    pPr.set('indent', str(-indent))
    etree.SubElement(pPr, qn('a:buChar'), char='•')


# ---------- drawing helpers ----------
def _text(slide, box, text, size, color, bold=False, align=None, font=PLAIN['font']):
    tb = slide.shapes.add_textbox(*box)
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    if align is not None:
        p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(size), bold, font
    r.font.color.rgb = color
    return tb


def _title_runs(paragraph, parts, size, colors, font):
    """Title as runs: parts[0] in colors[0], the rest in colors[1]."""
    for i, part in enumerate(parts):
        r = paragraph.add_run()
        r.text = (' ' if i else '') + part
        r.font.size, r.font.bold, r.font.name = Pt(size), True, font
        r.font.color.rgb = colors[min(i, 1)]


def place_image(slide, path, box, font=None):
    """Picture fitted inside box (left, top, width, height in EMU), aspect kept, centered across and
    top-aligned. It is sent to the back, so template shapes (logo, page tab) stay visible on top of it. A figure with
    annotations (charts.labels_path beside it) comes back as a group: the picture plus one editable text box per
    annotation at the place the text had, sized to the picture's scale; the group moves and resizes as one."""
    from PIL import Image
    from .charts import labels_path
    with Image.open(path) as im:
        w, h = im.size
    left, top, bw, bh = box
    scale = min(bw / w, bh / h)
    pw, ph = int(w * scale), int(h * scale)
    x = left + (bw - pw) // 2
    lp = labels_path(path)
    if lp.exists():
        spec = json.loads(lp.read_text(encoding='utf-8'))
        shape = slide.shapes.add_group_shape()
        shape.shapes.add_picture(str(path), x, top, pw, ph)
        place_labels(shape.shapes, spec, (x, top, pw, ph), font)
    else:
        shape = slide.shapes.add_picture(str(path), x, top, pw, ph)
    tree = slide.shapes._spTree
    tree.remove(shape._element)
    tree.insert(2, shape._element)                   # after nvGrpSpPr and grpSpPr = backmost
    return shape


LABEL_FONT_SCALE = 0.92             # the deck font runs wider than the charts' serif; keeps a label inside its place
LABEL_EM = 0.62                     # average glyph width of the deck font, in em (Montserrat bold ~0.6)
LABEL_LINE = 1.25                   # line height, in em


def place_labels(shapes, spec, pic_box, font=None):
    """One text box per annotation of a figure (charts._save_figure), on the picture at pic_box (EMU): same anchor
    (centre, left or right edge, vertical middle), alignment, colour and weight, the font size scaled with the
    picture. The box is widened and heightened around that anchor to fit the text in the deck font, with wrapping
    on: a box narrower than its text makes PowerPoint shift unwrapped text off its anchor."""
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
    x, y, pw, ph = pic_box
    k = pw / (spec['width_in'] * 914400) * LABEL_FONT_SCALE          # picture inches -> slide inches
    align = {'center': PP_ALIGN.CENTER, 'left': PP_ALIGN.LEFT, 'right': PP_ALIGN.RIGHT}
    boxes = []
    for lab in spec['labels']:
        x0, y0, x1, y1 = lab['box']
        size = max(lab['size'] * k, 4)
        lines = lab['text'].splitlines() or ['']
        w = max((x1 - x0) * pw, max(map(len, lines)) * LABEL_EM * size * 12700 * 1.15)
        h = max((y1 - y0) * ph, len(lines) * LABEL_LINE * size * 12700)
        left = {'left': x + x0 * pw, 'right': x + x1 * pw - w}.get(lab['ha'], x + (x0 + x1) / 2 * pw - w / 2)
        tb = shapes.add_textbox(int(left), int(y + (y0 + y1) / 2 * ph - h / 2), int(w), int(h))
        boxes.append(tb)
        tf = tb.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap, tf.auto_size, tf.vertical_anchor = True, MSO_AUTO_SIZE.NONE, MSO_ANCHOR.MIDDLE
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align.get(lab['ha'], PP_ALIGN.CENTER)
            r = p.add_run()
            r.text = line
            r.font.size, r.font.bold, r.font.name = Pt(size), lab['bold'], font or PLAIN['font']
            r.font.color.rgb = RGBColor.from_string(lab['color'].lstrip('#').upper())
        if lab.get('rotation'):
            tb.rotation = -lab['rotation']
    from pptx.enum.shapes import MSO_CONNECTOR
    for ln in spec.get('lines', []):        # leader lines, editable like the text: glued to their text box (bottom or
        (fx, fy), (tx, ty) = ln['from'], ln['to']                     # top centre), so they follow it when dragged
        c = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, int(x + fx * pw), int(y + fy * ph),
                                 int(x + tx * pw), int(y + ty * ph))
        tb = boxes[ln['label']] if 0 <= ln.get('label', -1) < len(boxes) else None
        if tb is not None:
            c.begin_connect(tb, 2 if y + ty * ph > tb.top + tb.height / 2 else 0)
        c.line.color.rgb = RGBColor.from_string(ln['color'].lstrip('#')[:6].upper())
        c.line.width = Pt(max(ln['width'] * k / LABEL_FONT_SCALE, 0.5))


def _border(cell, color='000000', width=12700):
    """Thin solid border on all four sides of a table cell (python-pptx has no API for it)."""
    from pptx.oxml.ns import qn
    from lxml import etree
    tcPr = cell._tc.get_or_add_tcPr()
    for i, side in enumerate(('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB')):    # schema order: borders before the fill
        ln = etree.Element(qn(side), w=str(width))
        fill = etree.SubElement(ln, qn('a:solidFill'))
        etree.SubElement(fill, qn('a:srgbClr'), val=color)
        tcPr.insert(i, ln)


def place_table(slide, table, box, font=None):
    """Editable table: {'columns': [...], 'rows': [[...]], 'merge_first': bool, 'widths': [relative, ...]}. White cells, black borders,
    bold header and label columns; with merge_first, equal consecutive values of the first column are merged
    (the 'Dataset' cell of the Forecast deck)."""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    cols, rows = table['columns'], table['rows']
    frame = slide.shapes.add_table(len(rows) + 1, len(cols), *box)
    tbl = frame.table
    for c, w in enumerate(table.get('widths') or []):       # optional relative column widths
        tbl.columns[c].width = int(box[2] * w / sum(table['widths']))
    labels = sum(1 for v in rows[0] if isinstance(v, str)) if rows else 1
    for r in range(len(rows) + 1):
        for c in range(len(cols)):
            v = cols[c] if r == 0 else rows[r - 1][c]
            cell = tbl.cell(r, c)
            cell.text = f'{v:,.2f}' if isinstance(v, float) else str(v)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            _border(cell)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if isinstance(v, float) else PP_ALIGN.CENTER
            for run in p.runs:
                run.font.size, run.font.bold = Pt(16), r == 0 or (c < labels and c > 0)
                run.font.color.rgb = RGBColor(0, 0, 0)
                if font:
                    run.font.name = font
    for c in range(1, len(cols)):                     # an empty header continues the one on its left
        if cols[c] == '':
            tbl.cell(0, c - 1).merge(tbl.cell(0, c))
    if table.get('merge_first') and len(rows) > 1:
        start = 1
        for r in range(2, len(rows) + 2):
            if r == len(rows) + 1 or rows[r - 1][0] != rows[start - 1][0]:
                if r - 1 > start:
                    for k in range(start + 1, r):
                        tbl.cell(k, 0).text = ''
                    tbl.cell(start, 0).merge(tbl.cell(r - 1, 0))
                start = r
    return frame


def shape_name(key, slot):
    """Name of a shape the builder makes: PowerPoint keeps it through hand edits, so `cli.py edit` finds the shape."""
    return f'rastack|{key}|{slot}'


def parse_name(name):
    """(slide key, slot) of a builder shape name, or None for any other shape."""
    if not name.startswith('rastack|') or name.count('|') < 2:
        return None
    key, slot = name[len('rastack|'):].rsplit('|', 1)
    return key, slot


def fill_body(slide, spec_slide, body, run_dir, font=None, accent=None):
    """Place a slide's images and table in its layout slots inside body (left, top, width, height); every shape is
    named shape_name(slide key, slot). Type sizes follow the body width (LAYOUTS are given for a REF_WIDTH-inch
    slide); `accent` colours the closing panels (default the plain deck's dark)."""
    from .narrative import slide_key
    layout = LAYOUTS[spec_slide['type']]
    key = slide_key(spec_slide)
    L, T, W, H = body
    k = W / Inches(REF_WIDTH)
    box = lambda x, y, w, h: (int(L + x * W), int(T + y * H), int(w * W), int(h * H))  # noqa: E731
    made = []
    for slot, rel in spec_slide.get('images', {}).items():
        if slot in layout:
            made.append((slot, place_image(slide, Path(run_dir) / rel, box(*layout[slot]), font)))
    if spec_slide.get('table') and 'table' in layout:
        made.append(('table', place_table(slide, spec_slide['table'], box(*layout['table']), font)))
    if spec_slide.get('recap') and 'recap' in layout:
        made.append(('recap', place_recap(slide, spec_slide['recap'], box(*layout['recap']), font)))
    if spec_slide.get('text') and 'text' in layout:        # the analysis box: Claude's text, editable in PowerPoint
        made.append(('text', place_text(slide, spec_slide['text'], box(*layout['text']), font,
                                        TEXT_SIZE.get(spec_slide['type'], 16) * k)))
    if 'panels' in layout:
        made += place_panels(slide, spec_slide, box(*layout['panels']), font, k, accent)
    for slot, shape in made:
        shape.name = shape_name(key, slot)
    if spec_slide.get('notes'):                          # the agents' reading of the slide, for the presenter
        slide.notes_slide.notes_text_frame.text = spec_slide['notes']


def panel_specs(sl):
    """(header, lines, bullets?, body size key, slot of the body box) per panel of a closing page: an Analysis page
    (one panel per item: its headline over its points) or the conclusion (Kesimpulan, then the recommendations)."""
    if sl['type'] == 'analysis':
        return [(it.get('heading', ''), [x for x in it.get('text', '').split('\n') if x.strip()], True, 'body',
                 'closing' if i == 0 else f'closing{i + 1}') for i, it in enumerate(sl.get('items') or [sl])]
    return [('KESIMPULAN', [x for x in sl.get('text', '').split('\n') if x.strip()], False, 'conclusion', 'closing'),
            ('REKOMENDASI', sl.get('recommendations', []), True, 'recommendations', 'recommendations')]


def place_panels(slide, sl, box, font=None, k=1.0, color=None, gap=0.05):
    """The closing page as panels (user's revised deck, 20 Nov): per panel an outlined box under a filled header band
    with the headline in white, and the text inside (bullets for points and recommendations). The conclusion gives
    the recommendations the larger panel. Returns [(slot, shape)] for the header and body text boxes."""
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    color = color or PLAIN['dark']
    font = font or PLAIN['font']
    specs = panel_specs(sl)
    left, top, w, h = box
    weights = [1] * len(specs) if sl['type'] == 'analysis' else [0.36, 0.64]
    g = int(h * gap)
    avail = h - g * (len(specs) - 1)
    band = int(Inches(PANEL['band']) * k)
    made, y = [], top
    for i, ((head, lines, bullets, size_key, slot), wt) in enumerate(zip(specs, weights)):
        ph = int(avail * wt / sum(weights))
        frame = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, y + band // 2, w, ph - band // 2)
        frame.adjustments[0] = 0.04
        frame.fill.background()
        frame.line.color.rgb, frame.line.width = color, Pt(2.25 * k)
        frame.shadow.inherit = False
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left + int(w * 0.03), y, int(w * 0.94), band)
        bar.fill.solid()
        bar.fill.fore_color.rgb = color
        bar.line.fill.background()
        bar.shadow.inherit = False
        tf = bar.text_frame
        tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.MIDDLE
        tf.margin_top = tf.margin_bottom = 0
        para = tf.paragraphs[0]
        para.alignment = PP_ALIGN.CENTER
        run = para.add_run()
        run.text = head
        hsize = fit_size([head], int(w * 0.94) - int(Inches(0.3) * k), band, PANEL['heading'] * k, bullets=False, after=0)
        run.font.size, run.font.bold, run.font.name = Pt(hsize), True, font
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        made.append(('heading' if i == 0 else f'heading{i + 1}', bar))
        pad = int(w * 0.02)
        body = place_text(slide, '\n'.join(lines), (left + pad, y + band + int(pad * 0.6), w - 2 * pad,
                                                    ph - band - pad), font, PANEL[size_key] * k, bullets=bullets)
        made.append((slot, body))
        y += ph + g
    return made


FIT_MIN = 0.55                      # a box's type shrinks to at most this share of its size to fit its text


def fit_size(lines, w, h, size, bullets=True, em=0.56, leading=1.2, after=0.4):
    """The type size (pt) at which `lines` fit a w x h (EMU) box with wrapping: estimated from the deck font's average
    glyph width (em) and line height, shrinking in 6% steps down to FIT_MIN of `size`."""
    import math
    w_in, h_in, s = Emu(w).inches, Emu(h).inches, size
    while s > size * FIT_MIN:
        cpl = max(1.0, (w_in - (s * 1.1 / 72 if bullets else 0)) * 72 / (s * em))
        rows = sum(max(1, math.ceil(len(x) / cpl)) for x in lines)
        if (rows * leading * s + len(lines) * after * s) / 72 <= h_in:
            return s
        s *= 0.94
    return s


def place_text(slide, text, box, font=None, size=14, bullets=True, head=None):
    """An analysis box: one editable text box, a paragraph per line of `text`, each a bullet (user's revised deck,
    20 Nov), left-aligned; `head` adds a bold first line without a bullet."""
    from pptx.enum.text import PP_ALIGN
    tb = slide.shapes.add_textbox(*box)
    tf = tb.text_frame
    tf.word_wrap = True
    lines = [(head, True, False)] if head else []
    lines += [(x, False, bullets) for x in str(text).split('\n') if x.strip() or not bullets]
    size = fit_size([x for x, _, _ in lines], box[2], box[3], size, bullets)
    for i, (line, bold, bul) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(size * 0.4)
        if bul:
            _bullet(p, size)
        r = p.add_run()
        r.text = line
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, font or PLAIN['font']
        r.font.color.rgb = RECAP_COLORS['text']
    return tb


RECAP_COLORS = {'positive': RGBColor(0x2E, 0xB8, 0x2E), 'negative': RGBColor(0xE0, 0x1E, 0x2B),
                'neutral': RGBColor(0x80, 0x80, 0x80), 'text': RGBColor(0x1F, 0x1F, 0x1F)}
RECAP_WORDS = {'positive': 'Positif', 'negative': 'Negatif', 'neutral': 'Netral'}


def place_recap(slide, items, box, font=None):
    """Issues Recap as one editable text box: per topic a bold title with its Positif / Negatif / Netral shares in
    colour, then the summary justified below. Font size follows the box height so six entries fit."""
    from pptx.enum.text import PP_ALIGN
    font = font or PLAIN['font']
    tb = slide.shapes.add_textbox(*box)
    tf = tb.text_frame
    tf.word_wrap = True
    body = fit_size([x for it in items for x in (it["title"] + " Positif 00% · Negatif 00% · Netral 00%", it.get("text") or "")],
                    box[2], box[3], max(9, min(18, round(Emu(box[3]).inches * 1.8))), bullets=False, after=0.9)

    def run(p, txt, size, color, bold=False):
        r = p.add_run()
        r.text = txt
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, font
        r.font.color.rgb = color

    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_before = Pt(0 if i == 0 else body * 1.6)
        run(p, it['title'] + '  ', body + 2, RECAP_COLORS['text'], bold=True)
        for j, c in enumerate(('positive', 'negative', 'neutral')):
            run(p, f'{" · " if j else ""}{RECAP_WORDS[c]} {it[c]}%', body + 1, RECAP_COLORS[c], bold=c != 'neutral')
        if it.get('text'):
            q = tf.add_paragraph()
            q.alignment = PP_ALIGN.JUSTIFY
            run(q, it['text'], body, RECAP_COLORS['text'])
    return tb


PAGE = 'rastack|page'      # page-number shape; `cli.py edit` renumbers it after slide moves


# ---------- plain default ----------
def build_plain(spec, run_dir, out):
    """Neutral 16:9 deck: white, dark title bar, no logo. Every text is an editable text box."""
    from .narrative import slide_key
    P = PLAIN
    prs = Presentation()
    prs.slide_width, prs.slide_height = P['width'], P['height']
    blank = prs.slide_layouts[6]
    W, H, m = P['width'], P['height'], P['margin']
    white = RGBColor(0xFF, 0xFF, 0xFF)

    cover = prs.slides.add_slide(blank)
    bg = cover.shapes.add_shape(1, 0, 0, W, H)
    bg.fill.solid(); bg.fill.fore_color.rgb = P['dark']; bg.line.fill.background()
    _text(cover, (m * 2, int(H * 0.32), W - m * 4, Inches(1.2)), spec['title'], 40, white, bold=True)
    _text(cover, (m * 2, int(H * 0.32) + Inches(1.2), W - m * 4, Inches(1)), spec.get('subtitle', ''), 24,
          P['accent'])
    _text(cover, (m * 2, int(H * 0.32) + Inches(2.2), W - m * 4, Inches(0.6)), spec.get('date', ''), 16, white)

    top = int(H * BODY_TOP)
    for n, s in enumerate(pages(spec['slides']), start=1):
        slide = prs.slides.add_slide(blank)
        bar = slide.shapes.add_shape(1, 0, 0, W, P['bar'])
        bar.fill.solid(); bar.fill.fore_color.rgb = P['dark']; bar.line.fill.background()
        tb = slide.shapes.add_textbox(m, Inches(0.12), W - Inches(3.2), P['bar'] - Inches(0.2))
        _title_runs(tb.text_frame.paragraphs[0], s['title'], 26, [P['accent'], white], P['font'])
        tb.name = shape_name(slide_key(s), 'title')
        _text(slide, (W - Inches(2.8), Inches(0.25), Inches(2.5), Inches(0.4)), spec.get('date', ''), 14, white,
              align=3)                                                       # 3 = right
        _text(slide, (m, H - Inches(0.45), Inches(0.8), Inches(0.35)), str(n), 11, P['dark'], bold=True).name = PAGE
        fill_body(slide, s, (0, top, W, H - top), run_dir, P['font'])
    prs.save(out)
    return out


def build(spec, run_dir, out, template=None):
    if template:
        from .template import TemplateError, build_from_template
        try:
            return build_from_template(spec, run_dir, out, template)
        except TemplateError as e:
            print(f'{e} Deck dibuat dengan tampilan polos.')
    return build_plain(spec, run_dir, out)


# ---------- PDF export ----------
def find_exporters():
    """PDF exporters available on this machine, in the order they are tried: 'powerpoint', 'libreoffice'."""
    found = []
    if os.name == 'nt':
        import winreg
        try:
            winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, 'PowerPoint.Application').Close()
            found.append('powerpoint')
        except OSError:
            pass
    elif sys.platform == 'darwin' and Path('/Applications/Microsoft PowerPoint.app').exists():
        found.append('powerpoint')
    if soffice():
        found.append('libreoffice')
    return found


def soffice():
    """Path to LibreOffice's command-line binary, or None."""
    import shutil
    candidates = [shutil.which('soffice'), shutil.which('libreoffice'),
                  r'C:\Program Files\LibreOffice\program\soffice.exe',
                  '/Applications/LibreOffice.app/Contents/MacOS/soffice']
    return next((c for c in candidates if c and Path(c).exists()), None)


_PPT_WIN = '''import sys, win32com.client
app = win32com.client.DispatchEx("PowerPoint.Application")
p = app.Presentations.Open(sys.argv[1], ReadOnly=True, WithWindow=False)
p.SaveAs(sys.argv[2], 32)
p.Close()
'''
_PPT_MAC = '''on run argv
tell application "Microsoft PowerPoint"
open (POSIX file (item 1 of argv))
save active presentation in (POSIX file (item 2 of argv)) as save as PDF
close active presentation saving no
end tell
end run'''


def export_pdf(pptx, timeout=180, exporters=None):
    """PDF next to the pptx. Tries PowerPoint, then LibreOffice; each in a child process with a timeout so a
    stuck Office never blocks the run. Returns (pdf path or None, message for the user)."""
    pptx = Path(pptx).resolve()
    pdf = pptx.with_suffix('.pdf')
    tried = []
    for ex in (find_exporters() if exporters is None else exporters):
        if ex == 'powerpoint' and os.name == 'nt':
            cmd = [sys.executable, '-c', _PPT_WIN, str(pptx), str(pdf)]
        elif ex == 'powerpoint':
            cmd = ['osascript', '-e', _PPT_MAC, str(pptx), str(pdf)]
        else:
            cmd = [soffice(), '--headless', '--convert-to', 'pdf', '--outdir', str(pdf.parent), str(pptx)]
        try:
            subprocess.run(cmd, check=True, timeout=timeout, capture_output=True)
            if pdf.exists():
                return str(pdf), f'PDF dibuat dengan {ex}.'
        except (subprocess.SubprocessError, OSError) as e:
            tried.append(f'{ex}: {type(e).__name__}')
    why = '; '.join(tried) if tried else 'PowerPoint dan LibreOffice tidak ditemukan'
    return None, f'PDF tidak bisa dibuat otomatis ({why}). Buka .pptx lalu File > Save As > PDF.'


# ---------- versions ----------
# A run's decks are deck_v1.pptx, deck_v2.pptx, ...: `cli.py deck` writes v1 (rebuilt in place while it is the only
# one) and every `cli.py edit` writes the next. Older versions stay, so any of them can be sent again.
def version_of(path):
    m = re.fullmatch(r'deck_v(\d+)', Path(path).stem)
    return int(m[1]) if m else None


def versions(run_dir):
    """The run's deck versions, oldest first."""
    return sorted((p for p in Path(run_dir).glob('deck_v*.pptx') if version_of(p)), key=version_of)


# ---------- command ----------
def run(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='cli.py deck')
    ap.add_argument('--run', required=True, help='run folder from analyze')
    ap.add_argument('--template')
    ap.add_argument('--no-pdf', action='store_true')
    a = ap.parse_args(argv)
    run_dir = Path(a.run)
    spec_path = run_dir / 'deck.json'
    if not spec_path.exists():
        analysis = json.loads((run_dir / 'analysis.json').read_text(encoding='utf-8'))
        spec_path.write_text(json.dumps(draft_spec(analysis, run_dir), indent=1, ensure_ascii=False),
                             encoding='utf-8')
    spec = json.loads(spec_path.read_text(encoding='utf-8'))
    vs = versions(run_dir)
    out = run_dir / ('deck_v1.pptx' if len(vs) <= 1 else f'deck_v{version_of(vs[-1]) + 1}.pptx')
    if len(vs) > 1:
        print(f'Sudah ada {vs[-1].name}: deck dibangun ulang dari deck.json sebagai versi baru; suntingan chat dan '
              'suntingan tangan di versi sebelumnya tidak ikut.')
    out = build(spec, run_dir, out, a.template)
    from . import history
    history.set_latest(run_dir, out)
    print(f'Deck: {out} ({len(spec["slides"]) + 1} slide)')
    if not a.no_pdf:
        pdf, msg = export_pdf(out)
        print(msg if not pdf else f'PDF: {pdf}')
    return 0
