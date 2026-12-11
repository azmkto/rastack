"""Charts in the GREAT-Tools house style: SciencePlots 'science' + 'no-latex' (great.viz.style.apply_style),
with the panels and grid of great/viz/overview.py.

Differences from GREAT-Tools, on purpose: counts are active accounts, not mentions; trend lines join
observed bins straight (no smoothing)."""
import json
import logging
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: E402,F401  registers the 'science' style

# ponytail: copied from great/palette.py and great/labels.py so the skill runs standalone; keep in sync by hand.
SENT_ORDER = ['positive', 'negative', 'neutral']        # great.labels.sent_class: stack and legend order
SENT_COLORS = {'positive': '#7AD1FF', 'negative': '#EE4B2B', 'neutral': '#818589'}
PLAT_ORDER = ['News', 'Facebook', 'Twitter', 'Youtube', 'Instagram', 'Tiktok', 'Threads']
PLAT_COLORS = {'News': '#2ecc71', 'Facebook': '#2980b9', 'Twitter': '#5b9bd5', 'Youtube': '#e74c3c',
               'Instagram': '#9b59b6', 'Tiktok': '#1abc9c', 'Threads': '#818589'}
DPI = 150

plt.style.use(['science', 'no-latex'])
logging.getLogger('matplotlib.font_manager').setLevel(logging.ERROR)   # STIX has no 'semibold'; falls back to bold


LABELS = '.labels.json'             # beside a figure: the annotations the deck puts back as text boxes


def labels_path(path):
    return Path(f'{path}{LABELS}')


def _save_figure(fig, path, dpi, lift=False):
    """Save a figure (always on its tight frame: the style saves so). Every annotation stays in the picture (user,
    20 Nov: value, share and name labels are part of the visualization), except with lift=True, used only for the
    peak notes of the topic trend (which topics an event day highlights): then every text placed on an axes is left
    transparent in the picture and written to labels_path(path) as {'width_in', 'height_in', 'labels': [{'text',
    'box' (left, top, right, bottom as fractions of the saved picture), 'size' (pt at full size), 'color', 'bold',
    'ha', 'rotation'}], 'lines': [{'from', 'to' (x, y fractions), 'color', 'width' (pt), 'label' (its text's index)}]}, and deck.place_image puts
    each back as an editable text box where the text was, and an annotation's leader line as an editable line (user,
    20 Nov)."""
    from matplotlib.colors import to_hex
    from matplotlib.text import Text
    _place_legends(fig)
    lp = labels_path(path)
    if not lift:
        fig.savefig(path, dpi=dpi, bbox_inches='tight')
        lp.unlink(missing_ok=True)
        return
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    box = fig.get_tightbbox(r).padded(plt.rcParams['savefig.pad_inches'])
    out, lines = [], []
    for t in [t for ax in fig.axes for t in ax.texts]:
        if not t.get_visible() or not t.get_text().strip() or t.get_alpha() == 0:   # datamapplot leaves alpha-0
            continue                                                                # copies it measured labels with
        e = Text.get_window_extent(t, r).transformed(fig.dpi_scale_trans.inverted())   # inches; the text alone (an
                                                                                    # Annotation's own extent holds its arrow)
        out.append({'text': t.get_text(), 'size': float(t.get_fontsize()), 'color': to_hex(t.get_color()),
                    'box': [round((e.x0 - box.x0) / box.width, 5), round((box.y1 - e.y1) / box.height, 5),
                            round((e.x1 - box.x0) / box.width, 5), round((box.y1 - e.y0) / box.height, 5)],
                    'bold': str(t.get_fontweight()) in ('bold', 'semibold', 'heavy', 'black', '600', '700', '800',
                                                        '900'),
                    'ha': t.get_horizontalalignment(), 'rotation': float(t.get_rotation())})
        t.set_alpha(0)
        arrow = getattr(t, 'arrow_patch', None)                 # an annotation's leader line goes with its text
        if arrow is not None and arrow.get_visible():
            v = arrow.get_transform().transform_path(arrow.get_path()).vertices
            (ax0, ay0), (ax1, ay1) = fig.dpi_scale_trans.inverted().transform(v[[0, -1]])
            lines.append({'from': [round((ax0 - box.x0) / box.width, 5), round((box.y1 - ay0) / box.height, 5)],
                          'to': [round((ax1 - box.x0) / box.width, 5), round((box.y1 - ay1) / box.height, 5)],
                          'color': to_hex(arrow.get_edgecolor()), 'width': float(arrow.get_linewidth()),
                          'label': len(out) - 1})
            arrow.set_visible(False)
    fig.savefig(path, dpi=dpi, bbox_inches='tight')
    if out:
        lp.write_text(json.dumps({'width_in': box.width, 'height_in': box.height, 'labels': out, 'lines': lines},
                                 ensure_ascii=False), encoding='utf-8')
    else:
        lp.unlink(missing_ok=True)


LEGEND_MIN_COLS = 3                 # user, 20 Nov: legends below the plot, at least 3 columns


def _legend_below(ax, handles=None, labels=None, fontsize=12, anchor=None, **kw):
    """The legend outside the plot, centred below `anchor` (default ax) and below its tick and axis labels: at least
    LEGEND_MIN_COLS columns (fewer only with fewer entries), more when the longest label leaves room across the
    axes' width. Re-anchored by _place_legends once the layout is final."""
    if handles is None:
        handles, labels = ax.get_legend_handles_labels()
    if not handles:
        return None
    anchor = anchor or ax
    width_in = anchor.get_position().width * anchor.figure.get_figwidth()
    slot_in = max(len(str(s)) for s in labels) * fontsize * 0.55 / 72 + 0.7     # text + marker and padding
    ncol = min(len(labels), max(LEGEND_MIN_COLS, int(width_in // slot_in)))
    leg = anchor.legend(handles, labels, loc='upper center', bbox_to_anchor=(0.5, -0.12), ncol=ncol,
                        frameon=False, fontsize=fontsize, **kw)
    leg._rastack_below = True
    return leg


def _place_legends(fig):
    """Put every below-legend just under its axes' tick and axis labels, for the layout as it now is."""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    for ax in fig.axes:
        leg = ax.get_legend()
        if leg is None or not getattr(leg, '_rastack_below', False):
            continue
        leg.set_visible(False)
        bb = ax.get_tightbbox(r).transformed(ax.transAxes.inverted())
        leg.set_visible(True)
        leg.set_bbox_to_anchor((0.5, bb.y0 - 0.02), transform=ax.transAxes)


def _clean(ax):
    for spine in ['top', 'right']:
        ax.spines[spine].set_visible(False)


def panel_trend(ax, bins, robj, period, freq):
    """Active accounts per bin for each sentiment (great overview _panel_sentiment_trend, accounts)."""
    for s in SENT_ORDER:
        ax.plot(bins.index, bins[s], label=s.capitalize(), color=SENT_COLORS[s],
                linewidth=3, marker='o', ms=9, alpha=0.8)
    ax.set_title(f'Sentiment Trend of {robj}\n{period}', fontsize=20, fontweight='bold', pad=20)
    ax.set_xlabel('Time', fontsize=18, fontweight='semibold')
    ax.set_ylabel(f'Active accounts per {freq}', fontsize=18, fontweight='semibold')
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%d %b'))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(bins.index.normalize().unique()) // 15)))
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f'{v:,.0f}'))
    ax.tick_params(axis='x', rotation=0, labelsize=12)
    _clean(ax)
    _legend_below(ax, fontsize=14)


def panel_media(ax, table, robj, period):
    """Sentiment share of accounts within each platform (great overview _panel_media_sentiment)."""
    plats = [p for p in PLAT_ORDER if p in table.index]
    pct = table.reindex(plats).div(table.reindex(plats).sum(axis=1), axis=0) * 100
    y, left = np.arange(len(plats)), np.zeros(len(plats))
    for s in SENT_ORDER:
        values = pct[s].to_numpy()
        ax.barh(y, values, left=left, height=0.5, label=s, color=SENT_COLORS[s])
        for i, v in enumerate(values):
            if v > 5:
                ax.text(left[i] + v / 2, y[i], f'{v:.1f}%', ha='center', va='center',
                        color='black' if s == 'positive' else 'white', fontsize=16, fontweight='semibold')
        left += values
    _clean(ax)
    ax.set_yticks(y, labels=plats, fontsize=18, fontweight='semibold')
    ax.set_xlabel('Accounts (%)', fontsize=18, fontweight='semibold')
    ax.set_title(f'Sentiment share per Media of {robj}\n{period}', fontsize=20, fontweight='bold')
    ax.set_xlim(0, 100)
    _legend_below(ax, fontsize=14)


def panel_shares(ax, counts, robj, period):
    """Overall sentiment share of accounts, one stacked bar (great overview _panel_overall_sentiment)."""
    total = counts.reindex(SENT_ORDER, fill_value=0)
    pct = total / total.sum() * 100
    left = 0
    for s in SENT_ORDER:
        ax.barh(0, pct[s], left=left, height=0.6, color=SENT_COLORS[s], edgecolor='white', linewidth=0.5,
                label=f'{s.capitalize()}: {int(total[s]):,}')
        if pct[s] > 5:
            ax.text(left + pct[s] / 2, 0, f'{pct[s]:.1f}%', ha='center', va='center',
                    color='black' if s == 'positive' else 'white', fontsize=18, fontweight='semibold')
        left += pct[s]
    ax.set_xlim(0, 100)
    ax.set_yticks([])
    ax.set_xlabel('Share of Accounts (%)', fontsize=12)
    ax.set_title(f'Sentiment Shares of {robj}\n{period}', fontsize=20, pad=12, fontweight='semibold')
    _clean(ax)
    ax.tick_params(axis='x', labelsize=10)
    _legend_below(ax, fontsize=18)


def panel_platforms(ax, counts, robj, period):
    """Each platform's share of accounts, one stacked bar (great overview _panel_platform_share)."""
    totals = counts.sort_values(ascending=False)
    pct = totals / totals.sum() * 100
    left = 0
    for p in totals.index:
        ax.barh(0, pct[p], left=left, height=0.6, color=PLAT_COLORS[p], edgecolor='white', linewidth=0.5)
        if pct[p] >= 5:
            ax.text(left + pct[p] / 2, 0, f'{pct[p]:.1f}%', ha='center', va='center', color='white',
                    fontsize=20, fontweight='bold')
        left += pct[p]
    ax.set_xlim(0, 100)
    ax.set_title(f'Platform Contribution Share of {robj}\n {period}', fontsize=20, fontweight='semibold')
    ax.set_yticks([])
    ax.set_xlabel('Share of Accounts (%)', fontsize=12)
    _clean(ax)
    handles = [plt.Rectangle((0, 0), 1, 1, color=PLAT_COLORS[p]) for p in totals.index]
    labels = [f'{p}: {int(totals[p]):,} ({pct[p]:.1f}%)' for p in totals.index]
    _legend_below(ax, handles, labels, fontsize=18)


def sentiment_overview(bins, desc, robj, period, freq, path):
    """The sentiment slide as one figure: great overview `monthly_overview` grid (30 x 14, trend on top,
    per-media bottom left, sentiment and platform shares bottom right). Saved at its exact size so it
    fills the slide body edge to edge."""
    fig = plt.figure(figsize=(30, 14))
    gs = fig.add_gridspec(3, 2, width_ratios=[0.9, 1], height_ratios=[0.8, 0.3, 0.3])
    panel_trend(fig.add_subplot(gs[0, :]), bins, robj, period, freq)
    panel_media(fig.add_subplot(gs[1:, 0]), desc['per_media'], robj, period)
    panel_shares(fig.add_subplot(gs[1, 1]), desc['shares'], robj, period)
    panel_platforms(fig.add_subplot(gs[2, 1]), desc['platforms'], robj, period)
    fig.tight_layout()
    _save_figure(fig, path, DPI)
    plt.close(fig)
    return str(path)


# ---------- Percakapan: what each side talks about (layout of an earlier hand-made deck, Nov 2026) ----------
TALK_COLORS = {'positive': '#2B6CA3', 'negative': '#E0533D'}
TALK_TITLES = {'positive': 'Positif', 'negative': 'Negatif'}
PERCAKAPAN_SIZE = (20, 8.6)


def _id_num(v):
    return f'{v:,.0f}'.replace(',', '.')       # Indonesian thousands separator, as the reference deck


def percakapan(bars, path):
    """Two horizontal bar panels, positive and negative mentions per topic label, largest on top and 'Lainnya' last,
    each bar labelled 'count (share of n)'. `bars` is topics.percakapan()."""
    import textwrap
    fig, axes = plt.subplots(1, 2, figsize=PERCAKAPAN_SIZE)
    for ax, c in zip(axes, ('positive', 'negative')):
        d = bars[c]
        labels = [textwrap.fill(k, 28) for k, _ in d['bars']]
        values = np.array([v for _, v in d['bars']], dtype=float)
        y = np.arange(len(values))[::-1]
        ax.barh(y, values, height=0.62, color=TALK_COLORS[c])
        top = max(values.max(), 1)
        for yi, v in zip(y, values):
            ax.text(v + top * 0.015, yi, f'{_id_num(v)}  ({v / max(d["n"], 1):.0%})', va='center',
                    fontsize=17, fontweight='bold')
        ax.set_yticks(y, labels=labels, fontsize=16, fontweight='bold')
        ax.set_xlim(0, top * 1.3)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: _id_num(v)))
        ax.tick_params(axis='x', labelsize=14, top=False)
        ax.tick_params(axis='y', length=0, right=False)
        ax.minorticks_off()
        ax.set_xlabel('Jumlah mention', fontsize=16, fontweight='bold')
        ax.set_title(f'{TALK_TITLES[c]} Membicarakan Apa (n={_id_num(d["n"])})', fontsize=21, fontweight='bold',
                     pad=18)
        ax.spines[['top', 'right', 'left']].set_visible(False)
    fig.tight_layout(w_pad=4)
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)


MAP_SIZE = (9, 10)


def topic_map(coords, names, path, other='Lainnya'):
    """Topic space in the datamapplot style: one point per sampled unique text, coloured and labelled by its topic's
    slide label; 'Lainnya' (outliers and topics folded into it) in grey. System fonts only, so it works offline."""
    import datamapplot
    q = coords[['x', 'y']].quantile([0.005, 0.995])
    keep = coords[['x', 'y']].ge(q.iloc[0]).all(axis=1) & coords[['x', 'y']].le(q.iloc[1]).all(axis=1)
    coords = coords[keep]                              # a few stray points would shrink the map to the middle
    labels = coords['topic'].map(names).fillna(other).to_numpy()
    fig, ax = datamapplot.create_plot(coords[['x', 'y']].to_numpy(), labels, noise_label=other,
                                      use_system_fonts=True, font_family='DejaVu Sans', label_wrap_width=20,
                                      label_font_size=14, font_weight=700, color_label_text=False,
                                      point_size=6, figsize=MAP_SIZE, dpi=DPI)
    lo, hi = coords[['x', 'y']].min(), coords[['x', 'y']].max()
    pad = (hi - lo) * 0.04
    ax.set_xlim(lo['x'] - pad['x'], hi['x'] + pad['x'])        # datamapplot pads wide; crop to the points
    ax.set_ylim(lo['y'] - pad['y'], hi['y'] + pad['y'])
    ax.set_axis_off()
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)


TREND_SIZE = (20, 8.6)
TOPIC_PALETTE = ['#4C72B0', '#DD8452', '#55A868', '#C44E52', '#8172B3', '#937860', '#DA8BC3', '#8C8C8C']


def topic_trend(bins, shares, peaks, path):
    """Sentiment & Topic Trend (Monthly Brief layout): active accounts per bin for each sentiment, with a short note
    above each peak (Claude's note, or the bin's dominant topic labels until written), and below it the share of
    each bin's mentions per topic label."""
    import textwrap
    fig, (ax, bx) = plt.subplots(2, 1, figsize=TREND_SIZE, sharex=True, gridspec_kw={'height_ratios': [3, 1.1]})
    for c in SENT_ORDER:
        ax.plot(bins.index, bins[c], label=c.capitalize(), color=SENT_COLORS[c], lw=3, marker='o', ms=8, alpha=0.85)
    top = max(bins[SENT_ORDER].to_numpy().max(), 1)
    ax.set_ylim(0, top * 1.85)
    for i, pk in enumerate(peaks):
        when = pd.Timestamp(pk['bin'])
        note = pk.get('note') or ' & '.join(t['label'] for t in pk.get('topics', []))
        if not note or when not in bins.index:
            continue
        y = bins.loc[when, SENT_ORDER].max()
        ax.annotate(textwrap.fill(note, 30), xy=(when, y), xytext=(when, top * (1.28 + 0.3 * (i % 2))),
                    ha='center', va='bottom', fontsize=12, fontweight='bold',
                    arrowprops={'arrowstyle': '-', 'color': '#555555', 'lw': 0.8})
    ax.set_ylabel('Akun aktif', fontsize=15, fontweight='semibold')
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f'{v:,.0f}'.replace(',', '.')))
    _legend_below(ax, fontsize=12)
    bx.stackplot(shares.index, (shares * 100).T.to_numpy(), labels=list(shares.columns), alpha=0.9,
                 colors=TOPIC_PALETTE[:shares.shape[1] - 1] + ['#D9D9D9'])
    bx.set_ylim(0, 100)
    bx.set_ylabel('Topik (% mention)', fontsize=13, fontweight='semibold')
    _legend_below(bx, fontsize=11)
    bx.xaxis.set_major_formatter(mdates.DateFormatter('%d %b'))
    for a in (ax, bx):
        a.spines[['top', 'right']].set_visible(False)
        a.tick_params(which='both', top=False, right=False, labelsize=12)
    fig.tight_layout()
    _save_figure(fig, path, DPI * 2, lift=True)      # peak notes stay editable text
    plt.close(fig)
    return str(path)


# ---------- SNA, word cloud, comparison (T10) ----------
NET_SIZE = (9, 10)                  # left half of the slide body, as the topic map
NET_TOP = 300                       # nodes drawn (author_network_extractor TOP_FIG)
NET_SLOTS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#4a3aa7', '#e34948']
NET_OTHER = '#b8b7b0'


def _layout(H):
    """ForceAtlas2, the Gephi layout the team uses (LinLog, hubs pushed out)."""
    import networkx as nx
    with np.errstate(divide='ignore', invalid='ignore'):        # coincident nodes divide by zero once; harmless
        return nx.forceatlas2_layout(H.to_undirected() if H.is_directed() else H, max_iter=300, scaling_ratio=4.0,
                                     gravity=1.0, distributed_action=True, linlog=True, weight='Weight', seed=42)


def _tone_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list('tone', [SENT_COLORS['negative'], '#d9d9d9', TALK_COLORS['positive']])


def _tone_bar(fig, ax):
    """Colour bar of the edge colours: the sentiment of the posts behind each relation."""
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    cb = fig.colorbar(ScalarMappable(norm=Normalize(-1, 1), cmap=_tone_cmap()), ax=ax, orientation='horizontal',
                      shrink=0.35, pad=0.01, aspect=30)
    cb.set_label('Sentimen relasi (negatif → positif)', fontsize=10)
    cb.ax.tick_params(labelsize=8)
    return cb


def _save(fig, ax, title, path):
    ax.margins(0.08)                                        # room for the labels of nodes at the edge
    ax.set_title(title, fontsize=16, fontweight='bold')
    ax.axis('off')
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)


GIANT_LAYOUT_MAX = 3_000            # ForceAtlas2 in networkx is O(n^2) per iteration


def network(G, nodes, robj, path, top=NET_TOP, n_labels=10):
    """Influence network, every platform: positions from ForceAtlas2 on the whole largest connected part (its
    GIANT_LAYOUT_MAX accounts with the highest Reach when larger), then only its `top` accounts by Reach drawn, with
    the relations among them. Node size ~ sqrt(Reach), colour = community (8 largest, the rest grey), edge colour =
    sentiment of the take-ups."""
    import networkx as nx
    from matplotlib.lines import Line2D
    giant = G.subgraph(max(nx.weakly_connected_components(G), key=len))
    if len(giant) > GIANT_LAYOUT_MAX:
        keep = nodes.loc[nodes.index.isin(giant)].nlargest(GIANT_LAYOUT_MAX, 'Reach').index
        giant = giant.subgraph(max(nx.weakly_connected_components(giant.subgraph(keep)), key=len))
    pos = _layout(giant)
    sub = nodes.loc[nodes.index.isin(giant)].nlargest(top, 'Reach')
    H = giant.subgraph(sub.index)
    colour = {c: NET_SLOTS[i] for i, c in enumerate(sorted(sub['Community'].unique())[:len(NET_SLOTS)])}
    fig, ax = plt.subplots(figsize=NET_SIZE)
    nx.draw_networkx_edges(H, pos, ax=ax, width=0.6, alpha=0.55, arrows=False,
                           edge_color=[H.edges[e]['Tone'] for e in H.edges], edge_cmap=_tone_cmap(),
                           edge_vmin=-1, edge_vmax=1)
    nx.draw_networkx_nodes(H, pos, ax=ax, nodelist=list(sub.index), linewidths=0.5, edgecolors='white',
                           node_size=(15 + 600 * np.sqrt(sub['Reach'] / sub['Reach'].max())).to_numpy(),
                           node_color=[colour.get(c, NET_OTHER) for c in sub['Community']])
    nx.draw_networkx_labels(H, pos, labels=sub.head(n_labels)['Label'].to_dict(), ax=ax, font_size=11,
                            font_weight='bold', bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.7))
    handles = [Line2D([], [], ls='none', marker='o', ms=9, color=v, label=f'Komunitas {c + 1}')
               for c, v in colour.items()]
    cb = _tone_bar(fig, ax)
    _legend_below(ax, handles, [h.get_label() for h in handles], fontsize=10, anchor=cb.ax)
    return _save(fig, ax, f'Jaringan Pengaruh (semua platform): {robj}', path)


CENTRALITY_NAMES = {'Reach': 'Reach (out-degree)', 'Degree': 'Degree', 'PageRank': 'PageRank',
                    'Eigenvector': 'Eigenvector', 'Betweenness': 'Betweenness', 'ShapleyDegree': 'Shapley (degree)',
                    'ShapleyKHop': 'Shapley (2-hop)', 'CurrentFlowBetweenness': 'Current-flow betweenness',
                    'Information': 'Information (current-flow closeness)'}


def centrality_distributions(nodes, robj, path, top=3):
    """The notebook's plot_distributions as a 3 x 3 grid, one centrality per panel: the log-binned density as bars
    (left axis) and the CCDF P(X >= x) as dots (right axis), log-log, the `top` accounts named on the CCDF.
    Heavy tails = a few accounts carry the conversation."""
    cols = list(CENTRALITY_NAMES)
    fig, axes = plt.subplots(3, 3, figsize=(13, 10.5))
    for ax, col in zip(axes.flat, cols):
        x = nodes[col][nodes[col] > 0].sort_values(ascending=False)
        ax.set_title(CENTRALITY_NAMES[col], fontsize=12, fontweight='bold')
        ax.tick_params(which='both', top=False, labelsize=8)
        if x.empty:
            ax.text(0.5, 0.5, 'tidak dihitung', ha='center', va='center', transform=ax.transAxes, fontsize=11)
            continue
        bins = np.logspace(np.log10(x.min()), np.log10(x.max()), 25) if x.max() > x.min() else 5
        ax.hist(x, bins=bins, density=True, color=NET_SLOTS[0], alpha=0.35, edgecolor='white', linewidth=0.4)
        ax.set(xscale='log', yscale='log')
        ax.set_ylabel('p(x)', fontsize=9, color=NET_SLOTS[0])
        cc = ax.twinx()
        p = np.arange(1, len(x) + 1) / len(x)
        cc.plot(x, p, ls='none', marker='o', ms=2.2, color=NET_SLOTS[1])
        cc.set_yscale('log')
        cc.set_ylabel('P(X ≥ x)', fontsize=9, color=NET_SLOTS[1])
        cc.tick_params(which='both', labelsize=8)
        for k, (idx, val) in enumerate(x.head(top).items()):
            cc.annotate(nodes.at[idx, 'Label'], (val, p[k]), xytext=(-6, 9 + 10 * k), textcoords='offset points',
                        ha='right', fontsize=7, arrowprops=dict(arrowstyle='-', lw=0.4, color='0.4'))
    fig.suptitle(f'Statistik Jaringan: {robj}  (batang: densitas p(x); titik: CCDF)', fontsize=14, fontweight='bold')
    fig.tight_layout()
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)


def topic_bipartite(B, robj, path, top=NET_TOP):
    """Topic-author map on the topic model's topics: id squares (size ~ sqrt(posts)) with the full names in the
    legend, and the `top` accounts by posts as circles coloured by the topic they post in most; edge colour =
    sentiment of those posts."""
    import networkx as nx
    from matplotlib.patches import Patch
    topics_ = sorted((n for n, d in B.nodes(data=True) if d['kind'] == 'topic'), key=lambda t: -B.nodes[t]['posts'])
    acc = sorted((n for n, d in B.nodes(data=True) if d['kind'] == 'account'),
                 key=lambda n: -B.degree(n, weight='Weight'))[:top]
    H = B.subgraph(topics_ + acc)
    colour = {t: TOPIC_PALETTE[i % len(TOPIC_PALETTE)] for i, t in enumerate(topics_)}
    home = {a: max(H[a], key=lambda t: H.edges[a, t]['Weight']) for a in acc}
    pos = _layout(H)
    fig, ax = plt.subplots(figsize=(13, 10))
    nx.draw_networkx_edges(H, pos, ax=ax, width=0.4, alpha=0.4, edge_color=[H.edges[e]['Tone'] for e in H.edges],
                           edge_cmap=_tone_cmap(), edge_vmin=-1, edge_vmax=1)
    nx.draw_networkx_nodes(H, pos, ax=ax, nodelist=acc, node_size=25, linewidths=0.3, edgecolors='white',
                           node_color=[colour[home[a]] for a in acc])
    posts = np.array([B.nodes[t]['posts'] for t in topics_], dtype=float)
    nx.draw_networkx_nodes(H, pos, ax=ax, nodelist=topics_, node_shape='s', linewidths=1.5, edgecolors='black',
                           node_size=350 + 1500 * np.sqrt(posts / posts.max()), node_color=[colour[t] for t in topics_])
    nx.draw_networkx_labels(H, pos, ax=ax, font_size=12, font_weight='bold',
                            labels={t: str(B.nodes[t]['topic']) for t in topics_})
    handles = [Patch(facecolor=colour[t], edgecolor='black', label=f'{B.nodes[t]["topic"]}: {B.nodes[t]["name"]}')
               for t in topics_]
    cb = _tone_bar(fig, ax)
    _legend_below(ax, handles, [h.get_label() for h in handles], fontsize=10, anchor=cb.ax, title='Topik',
                  title_fontsize=11)
    return _save(fig, ax, f'Jaringan Topik-Akun: {robj}', path)


def topic_projection(P, robj, path, n_labels=10):
    """Account projection of the topic-author network: backbone links of topic-mix similarity (width ~ cosine),
    edge colour = mean sentiment of the two accounts on their shared topics, node colour = Louvain community (topic
    camps), size ~ sqrt(degree)."""
    import networkx as nx
    from matplotlib.lines import Line2D
    fig, ax = plt.subplots(figsize=NET_SIZE)
    if P.number_of_edges():
        pos = _layout(P)
        comm = nx.get_node_attributes(P, 'community')
        colour = {c: NET_SLOTS[i] for i, c in enumerate(sorted(set(comm.values()))[:len(NET_SLOTS)])}
        deg = np.array([P.degree(n) for n in P], dtype=float)
        nx.draw_networkx_edges(P, pos, ax=ax, width=[2.0 * P.edges[e]['Weight'] for e in P.edges], alpha=0.6,
                               edge_color=[P.edges[e]['Tone'] for e in P.edges], edge_cmap=_tone_cmap(),
                               edge_vmin=-1, edge_vmax=1)
        nx.draw_networkx_nodes(P, pos, ax=ax, node_size=15 + 400 * np.sqrt(deg / deg.max()), linewidths=0.4,
                               edgecolors='white', node_color=[colour.get(comm[n], NET_OTHER) for n in P])
        top = sorted(P, key=lambda n: -P.nodes[n]['posts'])[:n_labels]
        nx.draw_networkx_labels(P, pos, ax=ax, labels={n: P.nodes[n]['label'] for n in top}, font_size=10,
                                font_weight='bold',
                                bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.7))
        handles = [Line2D([], [], ls='none', marker='o', ms=9, color=v, label=f'Kubu {c + 1}')
                   for c, v in colour.items()]
        cb = _tone_bar(fig, ax)
        _legend_below(ax, handles, [h.get_label() for h in handles], fontsize=10, anchor=cb.ax)
    else:
        ax.text(0.5, 0.5, 'Tidak ada akun yang berbagi cukup topik', ha='center', va='center', fontsize=14)
    return _save(fig, ax, f'Proyeksi Akun (kemiripan topik, backbone): {robj}', path)


def _ramp(hex_color, lo=0.75):
    """great.viz.wordcloud.ramp: light-to-saturated colormap from one colour."""
    from matplotlib.colors import LinearSegmentedColormap, to_rgb
    base = np.array(to_rgb(hex_color))
    return LinearSegmentedColormap.from_list('r', [base + (1 - base) * (1 - lo), base])


def wordcloud(terms, counts, robj, path, max_words=100):
    """One cloud per sentiment, side by side (great sentiment_wordclouds), tinted with the Percakapan colours."""
    from wordcloud import WordCloud
    fig, axes = plt.subplots(1, len(terms), figsize=(20, 8.6))
    for ax, (s, t) in zip(np.atleast_1d(axes), terms.items()):
        ax.axis('off')
        ax.set_title(f'{TALK_TITLES.get(s, s)} (n={_id_num(counts.get(s, 0))} teks unik)', fontsize=26, fontweight='bold')
        if t.empty:
            continue
        cloud = WordCloud(width=1600, height=1100, background_color='white', collocations=False, prefer_horizontal=0.9,
                          max_words=max_words, colormap=_ramp(TALK_COLORS.get(s, '#555555')), random_state=42)
        ax.imshow(cloud.generate_from_frequencies(t.to_dict()), interpolation='bilinear')
    fig.suptitle(f'Word Cloud: {robj}', fontsize=20, fontweight='bold')
    fig.tight_layout()
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)


COMPARE_COLORS = ('#2B6CA3', '#E0533D')


def comparison(daily, n, path):
    """An earlier hand-made deck's 'Perbandingan Sentimen', account-based and with straight lines: top, the net index
    100 (positive - negative) / active accounts per day for both entities with its value at each point; below, per
    entity, the daily class shares of active accounts (%). daily: {label: Day x class counts}; n: {label: accounts}."""
    from .features import order_param
    a, b = daily
    ca = daily[a]
    fig = plt.figure(figsize=(20, 9.5))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1], hspace=0.75, wspace=0.15)
    top = fig.add_subplot(gs[0, :])
    x = np.arange(len(ca))
    for (lab, c), col, dy in zip(daily.items(), COMPARE_COLORS, (12, -18)):
        m = 100 * order_param(c)
        top.plot(x, m, color=col, lw=3, marker='o', ms=9, label=lab)
        for xi, v in zip(x, m):
            if pd.notna(v):
                top.annotate(f'{v:+.0f}', (xi, v), xytext=(0, dy), textcoords='offset points', ha='center',
                             fontsize=12, fontweight='bold', color=col)
    top.axhline(0, color='0.3', ls='--', lw=1.2)
    top.set_ylim(-100, 100)
    top.set_xticks(x, [f'{d:%d %b}' for d in ca.index])
    top.set_ylabel('Net sentiment\n(Pos% − Neg%, akun)', fontsize=13)
    top.set_title(f'Indeks Net Sentiment per Hari: {a} vs {b}', fontsize=17, fontweight='bold')
    _legend_below(top, fontsize=13)
    for j, (lab, c) in enumerate(daily.items()):
        ax = fig.add_subplot(gs[1, j])
        pct = 100 * c[['positive', 'negative', 'neutral']].div(c.sum(axis=1).where(lambda s: s > 0), axis=0).fillna(0)
        bottom = np.zeros(len(pct))
        for s in ['positive', 'negative', 'neutral']:
            ax.bar(x, pct[s], bottom=bottom, color=SENT_COLORS[s], width=0.7)
            for xi, v, b0 in zip(x, pct[s], bottom):
                if v >= 12:
                    ax.text(xi, b0 + v / 2, f'{v:.0f}', ha='center', va='center', fontsize=11, fontweight='bold')
            bottom += pct[s].to_numpy()
        ax.set_ylim(0, 100)
        ax.set_xticks(x, [f'{d:%d}' for d in c.index])
        ax.set_xlabel(f'Tanggal ({c.index[0]:%B %Y})', fontsize=12)
        ax.set_ylabel('% akun', fontsize=12)
        ax.set_title(f'Komposisi Sentimen per Hari: {lab} (n={_id_num(n[lab])} akun)', fontsize=14, fontweight='bold')
        ax.tick_params(which='both', top=False, right=False)
        _clean(ax)
    top.tick_params(which='both', top=False, right=False)
    _clean(top)
    _save_figure(fig, path, DPI * 2)
    plt.close(fig)
    return str(path)
