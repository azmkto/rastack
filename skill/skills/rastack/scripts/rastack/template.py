"""Fill a user's PowerPoint template: a cover slide and a content slide marked with placeholder text.

Recognised placeholder text (a whole paragraph, case-insensitive):
  cover   : 'Project Name' -> spec title, 'Issues Name' -> spec subtitle, '<Month> <Year>' -> spec date
  content : 'SECTION NAME' -> slide title (first part in the token's color, rest dark),
            'MONTH YEAR' -> spec date, 'X' -> page number
The content slide is duplicated once per output slide; the original template slides are then removed.
The body area is the space between the shapes in the top fifth and the shapes in the bottom fifth.
"""
import copy
import re

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

from .deck import PAGE, fill_body, shape_name

R_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
DARK = RGBColor(0, 0, 0)
DATE = re.compile(r'^[A-Za-z]+ \d{4}$')


class TemplateError(ValueError):
    pass


def _paragraphs(shapes):
    for sh in shapes:
        if sh.shape_type == 6:                       # group
            yield from _paragraphs(sh.shapes)
        elif sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                yield sh, p


def _texts(slide):
    return {p.text.strip().lower() for _, p in _paragraphs(slide.shapes)}


def _set(paragraph, text):
    """Replace a paragraph's text, keeping the first run's formatting."""
    runs = paragraph.runs
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def _fit(shape, paragraph):
    """One line: shrink the runs' font until the text's estimated width fits the shape (~0.6 em per char)."""
    shape.text_frame.word_wrap = False
    size = paragraph.runs[0].font.size
    if size:
        need = 0.6 * size * len(paragraph.text)
        if need > shape.width:
            for r in paragraph.runs:
                r.font.size = int(size * shape.width / need)


def _title(shape, paragraph, parts):
    """Two-colour title: parts[0] keeps the token's color, the rest is dark; centered across the slide width."""
    accent = paragraph.runs[0]
    _set(paragraph, parts[0])
    for part in parts[1:]:
        r = copy.deepcopy(accent._r)
        paragraph._p.append(r)
        run = paragraph.runs[-1]
        run.text = ' ' + part
        run.font.color.rgb = DARK
    paragraph.alignment = PP_ALIGN.CENTER
    shape.text_frame.word_wrap = False


def duplicate(prs, src):
    """Copy of slide `src` appended to prs, with its pictures/background relationships remapped."""
    new = prs.slides.add_slide(src.slide_layout)
    for ph in list(new.placeholders):
        ph._element.getparent().remove(ph._element)
    rid = {}
    for old, rel in src.part.rels.items():
        if rel.reltype.endswith(('/slideLayout', '/notesSlide')):
            continue
        rid[old] = new.part.relate_to(rel._target, rel.reltype, rel.is_external)
    def remapped(el):
        el = copy.deepcopy(el)
        for node in el.iter():
            for attr, val in node.attrib.items():
                if attr.startswith(R_NS) and val in rid:
                    node.set(attr, rid[val])
        return el

    # copy into the existing spTree: python-pptx caches slide.shapes on it, so replacing cSld would orphan it
    tree = new.shapes._spTree
    for el in list(tree)[2:]:                        # keep nvGrpSpPr and grpSpPr
        tree.remove(el)
    for el in list(src.shapes._spTree)[2:]:
        tree.append(remapped(el))
    if src._element.cSld.bg is not None:
        new._element.cSld.insert(0, remapped(src._element.cSld.bg))
    return new


def _delete(prs, slide_ids):
    ids = prs.slides._sldIdLst
    for sid in list(ids):
        if int(sid.get('id')) in slide_ids:
            prs.part.drop_rel(sid.get(R_NS + 'id'))
            ids.remove(sid)


def body_area(prs, slide, gap=Inches(0.1)):
    """(left, top, width, height): full slide width, from below the header shapes (those starting in the
    top fifth) to the bottom edge, as the GREAT Monthly Brief places its overview figure. Footer shapes such
    as the page tab sit on top of the picture (place_image sends it to the back)."""
    W, H = prs.slide_width, prs.slide_height
    top = max((sh.top + sh.height for sh in slide.shapes if sh.top < H * 0.2), default=int(H * 0.1)) + gap
    return 0, top, W, H - top


def build_from_template(spec, run_dir, out, template):
    from .narrative import slide_key
    prs = Presentation(template)
    slides = list(prs.slides)
    content = next((s for s in slides if 'section name' in _texts(s)), None)
    if content is None:
        raise TemplateError('Template tidak punya slide isi dengan teks "SECTION NAME". '
                            'Tambahkan teks itu di slide isi, atau pakai tampilan polos.')
    cover = next((s for s in slides if _texts(s) & {'project name', 'issues name'}), None)
    token_run = next(p.runs[0] for _, p in _paragraphs(content.shapes) if p.text.strip().lower() == 'section name')
    font = (token_run.font.name or '').replace(' Bold', '') or None     # tables use the template's typeface

    if cover is not None:
        for shape, p in _paragraphs(cover.shapes):
            t = p.text.strip()
            if t.lower() == 'project name':
                _set(p, spec['title'])
                _fit(shape, p)
            elif t.lower() == 'issues name':
                _set(p, spec.get('subtitle', ''))
                _fit(shape, p)
            elif DATE.match(t):
                _set(p, spec.get('date', ''))
                _fit(shape, p)

    from .deck import pages
    for n, s in enumerate(pages(spec['slides']), start=1):
        slide = duplicate(prs, content)
        for shape, p in _paragraphs(slide.shapes):
            t = p.text.strip().lower()
            if t == 'section name':
                _title(shape, p, s['title'])
                shape.name = shape_name(slide_key(s), 'title')
            elif t == 'month year':
                _set(p, spec.get('date', '').upper())
            elif t == 'x':
                _set(p, str(n))
                shape.name = PAGE
        fill_body(slide, s, body_area(prs, slide), run_dir, font)

    _delete(prs, {s.slide_id for s in slides if s is not cover})
    prs.save(out)
    return out
