"""Read social-listening exports, clean them, filter them by keyword.

Export layout (same as issue-picker reads): row 1 = search term, row 2 = header, data from row 3.
The header row is found by looking for 'date' and 'media', so a file without the search-term row works too.
"""
import re
from pathlib import Path

import pandas as pd

CLASSES = ['positive', 'neutral', 'negative']
PLATFORMS = ['News', 'Facebook', 'Twitter', 'Youtube', 'Instagram', 'Tiktok', 'Threads']
# ponytail: copied from great/labels.py MEDIA_MAP so the skill runs standalone; keep in sync by hand.
MEDIA_MAP = {'article': 'News', 'media mainstream': 'News', 'thread': 'Threads'} | {p.lower(): p for p in PLATFORMS}
COLUMNS = {'date': 'Date', 'media': 'Media', 'author': 'Author', 'sentiment': 'Sentiment', 'mentions': 'Text',
           'headline': 'Headline', 'link': 'Link', 'type': 'Type', 'followers': 'Followers',
           'retweeted': 'Retweeted', 'favourited': 'Favourited'}
REQUIRED = ['Date', 'Media', 'Author', 'Sentiment']
FILTER_KEYS = ('keywords', 'required', 'min_hits', 'exact_word')     # knobs of keyword_mask, per issue / topic


def read_export(path):
    """One export as a frame with the COLUMNS names (unknown columns dropped)."""
    try:
        head = pd.read_excel(path, header=None, nrows=5, engine='calamine')
    except Exception as e:                    # not an Excel file, or damaged: the user's file, not a rastack fault
        raise SystemExit(f'FILE TIDAK DIKENALI: {Path(path).name}: tidak bisa dibuka sebagai Excel ({type(e).__name__})')
    row = next((i for i, r in head.iterrows()
                if {'date', 'media'} <= {str(v).strip().lower() for v in r}), None)
    if row is None:
        raise SystemExit(f'FILE TIDAK DIKENALI: {Path(path).name}: tidak menemukan baris judul kolom (Date, Media, ...) di 5 baris pertama')
    df = pd.read_excel(path, header=row, engine='calamine')
    df.columns = [str(c).strip().lower() for c in df.columns]
    df = df.rename(columns=COLUMNS)
    df = df[[c for c in COLUMNS.values() if c in df.columns]]
    df['File'] = Path(path).name              # an issue can be limited to some files ("files" in issues.json)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise SystemExit(f'FILE TIDAK DIKENALI: {Path(path).name}: kolom wajib tidak ada: {missing}; yang ada: {list(df.columns)}')
    return df


def keyword_mask(df, keywords=None, required=None, min_hits=1, exact_word=False):
    """Rows of Text matching >= min_hits of `keywords` AND all of `required` (case-insensitive).
    A term must start at a word boundary; with exact_word it must also end at one ('alfa' then misses
    'alfaan'). Ported unchanged from feature_extraction.ipynb `filter_by_keywords`."""
    keywords, required = list(keywords or []), list(required or [])
    end = r'\b' if exact_word else ''
    text = df['Text'] if 'Text' in df else pd.Series('', index=df.index)
    # ponytail: lower-case once + pyarrow's RE2 is ~15x faster than re with case=False on long news text; RE2's \b
    # is ASCII-only, which matches re on Indonesian text (same rows on the 2-8 Nov export). Revisit for non-Latin text.
    low = text.astype('string[pyarrow]').str.lower()
    has = {w: low.str.contains(rf'\b{re.escape(w.lower())}{end}', regex=True).fillna(False).astype(bool)
           for w in keywords + required}
    mask = pd.Series(True, index=df.index)
    if keywords:
        mask &= sum(has[w] for w in keywords) >= min(min_hits, len(keywords))
    for w in required:
        mask &= has[w]
    return mask


def load(paths, start=None, end=None, news=True):
    """Merge exports and clean labels; returns (frame, stats). Every row is kept, duplicates included: sentiment
    and forecasts run on the raw data (only topic modelling dedupes texts, inside topics.py, and maps the topic
    back to every raw row so repeats count as frequency).

    Cleaning: Date parsed (ISO format, unparseable rows dropped and counted), Media mapped to PLATFORMS
    (unknown platforms dropped and counted), Sentiment lower-cased (rows outside CLASSES dropped and counted).
    `end` is exclusive. news=False drops the News platform (the user's answer at the News gate) and counts it."""
    df = pd.concat([read_export(p) for p in paths], ignore_index=True)
    st = {'files': len(paths), 'rows': len(df)}
    for c in ('Author', 'Text', 'Headline', 'Link', 'Type'):      # numeric handles like 12345 arrive as int
        if c in df:
            df[c] = df[c].astype('string')
    for c in ('Followers', 'Retweeted', 'Favourited'):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df['Date'] = pd.to_datetime(df['Date'].astype(str).str[:19], format='ISO8601', errors='coerce')
    st['dropped_bad_date'] = int(df['Date'].isna().sum())
    df['Media'] = df['Media'].astype(str).str.strip().str.lower().map(MEDIA_MAP)
    st['dropped_unknown_platform'] = int(df['Media'].isna().sum())
    df['Sentiment'] = df['Sentiment'].astype(str).str.strip().str.lower()
    df.loc[~df['Sentiment'].isin(CLASSES), 'Sentiment'] = None
    st['dropped_no_sentiment'] = int(df['Sentiment'].isna().sum())
    df = df.dropna(subset=['Date', 'Media', 'Sentiment'])
    if start is not None:
        df = df[df['Date'] >= pd.Timestamp(start)]
    if end is not None:
        df = df[df['Date'] < pd.Timestamp(end)]
    if not news:
        st['dropped_news'] = int((df['Media'] == 'News').sum())
        df = df[df['Media'] != 'News']
    st['kept'] = len(df)
    return df.sort_values('Date').reset_index(drop=True), st
