"""Account-based features. An account is a (platform, normalized author) pair, so one handle on two
platforms is two accounts. Every count here is a count of active accounts, never of posts.

The negativity bias gamma never enters this module: classification and descriptive numbers use the raw
order parameter. gamma belongs to the forecast layer only (on hold: rastack/dev)."""
import numpy as np
import pandas as pd

from .data import CLASSES

THRESHOLD = 0.15


def order_param(counts, gamma=1.0):
    """m = (positive - gamma * negative) / (positive + neutral + negative) per row; NaN for an empty row.
    Interpretation: net tone of a group, -1 (all negative) to +1 (all positive). gamma > 1 weighs negativity
    more, as the public does; callers outside forecast.py keep gamma = 1."""
    total = counts[CLASSES].sum(axis=1)
    return (counts['positive'] - gamma * counts['negative']) / total.where(total > 0)


def classify(m, threshold=THRESHOLD):
    """positive if m > threshold, negative if m < -threshold, else neutral (exactly +-threshold is neutral)."""
    return np.select([m > threshold, m < -threshold], ['positive', 'negative'], 'neutral')


def account_key(df):
    """'Platform|author' with the author lower-cased and stripped of URL scheme, www., @, trailing / and
    common domain suffixes, so 'https://www.Detik.com/' and '@detik' are the same account. NaN without author."""
    author = (df['Author'].astype(str).str.strip().str.lower()
              .str.replace(r'^https?://', '', regex=True)
              .str.replace(r'^www\.', '', regex=True)
              .str.rstrip('/')
              .str.lstrip('@')
              .str.replace(r'\.(co\.id|or\.id|go\.id|ac\.id|com|id|co|net|org|news)$', '', regex=True))
    return (df['Media'].astype(str) + '|' + author).where(df['Author'].notna())


def author_units(posts, period=None, threshold=THRESHOLD):
    """One row per (period, account): its post counts per class, m and class within that period (the whole
    range when `period` is None; a list of columns, e.g. ['Topic', 'Bin'], also works). Posts without an author
    are left out."""
    p = posts.assign(Account=account_key(posts)).dropna(subset=['Account'])
    keys = ([period] if isinstance(period, str) else list(period or [])) + ['Account']
    c = (p.groupby(keys + ['Sentiment'], observed=True).size().unstack(fill_value=0)
         .reindex(columns=CLASSES, fill_value=0))
    out = pd.DataFrame({'Posts': c.sum(axis=1), 'm': order_param(c)})
    out['Sentiment'] = classify(out['m'], threshold)
    out = out.reset_index()
    out['Media'] = out['Account'].str.split('|', n=1).str[0]
    return out


def pick_freq(start, end):
    """Bin width from the range length: 6h up to 10 days, 12h up to 45 days, daily beyond."""
    days = (pd.Timestamp(end) - pd.Timestamp(start)) / pd.Timedelta('1D')
    return '6h' if days <= 10 else '12h' if days <= 45 else '1D'


def make_grid(start, end, freq):
    """Regular bin starts from floor(start) to end (exclusive)."""
    return pd.date_range(pd.Timestamp(start).floor(freq), end, freq=freq, inclusive='left')


def data_grid(first, last, freq, min_cover=0.9):
    """Bins covering the data from `first` to `last` (the earliest and latest post). Hour-based widths (shorter
    than a day) keep the last bin only when it is complete, i.e. the data reaches its final 10% (posts thin out
    just before an export's cut-off): an export ending at 20:00 drops the 18:00-24:00 bin. Daily and longer
    widths keep the last bin even when partly filled (user decisions, 18 Nov 2026)."""
    tail = pd.Timestamp(last).floor(freq)
    step = pd.Timedelta(freq)
    complete = step >= pd.Timedelta('1D') or pd.Timestamp(last) - tail >= min_cover * step
    return make_grid(first, tail + step if complete else tail, freq)


def gaps(dates, min_days=1):
    """Runs of whole days without a single post inside the data's range, as (first day, last day, days). Two
    exports with a hole between them leave such a run; the models would read it as real zeros."""
    days = pd.Series(1, index=pd.DatetimeIndex(dates).normalize().unique()).sort_index()
    empty = days.reindex(pd.date_range(days.index[0], days.index[-1]), fill_value=0) == 0
    run = (empty != empty.shift()).cumsum()[empty]
    return [(g.index[0], g.index[-1], len(g)) for _, g in run.groupby(run) if len(g) >= min_days]


def bin_accounts(posts, grid, threshold=THRESHOLD, min_active=1):
    """Per bin of `grid`: active accounts of each class, all active accounts, and raw m over accounts.
    An account is classed from its own posts in that bin. m is NaN where fewer than `min_active` accounts are
    active (with 2 accounts m can only be -1, 0, +1: noise, not tone); counts stay, zero is a real count."""
    p = posts.assign(Bin=posts['Date'].dt.floor(grid.freq))
    u = author_units(p[p['Bin'].isin(grid)], period='Bin', threshold=threshold)
    c = (pd.crosstab(u['Bin'], u['Sentiment']).reindex(index=grid, columns=CLASSES, fill_value=0)
         .rename_axis(index='Bin', columns=None))
    active = c.sum(axis=1)
    return c.assign(active=active, m=order_param(c).where(active >= min_active))


def daily_classes(posts, days):
    """Per day of `days`: active accounts per class, each account classed from its own posts that day (the
    comparison slide: net index 100 m per day and the composition bars)."""
    u = author_units(posts.assign(Day=posts['Date'].dt.floor('1D')), period='Day')
    return (pd.crosstab(u['Day'], u['Sentiment']).reindex(index=days, columns=CLASSES, fill_value=0)
            .rename_axis(index='Day', columns=None))


def net_index(counts):
    """m with its standard error per row: se = sqrt((p + q - m^2) / N), p, q = positive, negative shares.
    Interpretation: m is the mean of a +1/0/-1 score per account, se its sampling error."""
    n = counts[CLASSES].sum(axis=1)
    m = order_param(counts)
    p, q = counts['positive'] / n, counts['negative'] / n
    return pd.DataFrame({'m': m, 'se': np.sqrt((p + q - m ** 2) / n), 'N': n})


def describe(posts, threshold=THRESHOLD):
    """The four descriptive tables of a sentiment slide, all over accounts of the whole range:
    shares (accounts per class), per_media (class shares within each platform), platforms (accounts per platform)."""
    u = author_units(posts, threshold=threshold)
    shares = u['Sentiment'].value_counts().reindex(CLASSES, fill_value=0)
    per_media = pd.crosstab(u['Media'], u['Sentiment']).reindex(columns=CLASSES, fill_value=0)
    platforms = u['Media'].value_counts()
    return {'shares': shares, 'per_media': per_media, 'platforms': platforms, 'accounts': len(u)}
