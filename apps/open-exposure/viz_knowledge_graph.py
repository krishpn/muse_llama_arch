#!/usr/bin/env python3
"""Publication-quality visualization of the literature knowledge graph (graph.json).

Produces THREE figures next to graph.json (titles intentionally omitted — captions live in
the paper):
  graph.png            — the network: nodes colored by methodological SUPER-FAMILY (a 7-way
                         semantic rollup of the fine `method` tags), degree-scaled, every work
                         labelled (de-overlapped with adjustText if available), curved faint
                         edges (within-family tinted / cross-family grey), bottom legend.
  graph_dendrogram.png — hierarchical-clustering dendrogram of the works (right-oriented),
                         branch & leaf colored by super-family (grey = cross-family joins).
  graph_stats.png      — works-by-era STACKED by super-family; the legend carries each
                         family's total count (doubles as the super-family-size summary).

igraph is used for layout + metrics + the hop-distance matrix; scipy for the hierarchical
clustering; drawing is pure matplotlib for control and aesthetics. One FAMILY_COLORS palette
is shared across all three figures so the color message is identical everywhere.

Run:  python viz_knowledge_graph.py
Deps: python-igraph, matplotlib, scipy, numpy; adjustText optional (label de-overlap).
"""

import json
import re
import colorsys
from collections import Counter
from pathlib import Path

import igraph as ig
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import FancyArrowPatch, Patch

# resolve relative to this script so it runs on any machine / from any CWD (reproducible)
JSON_FILE = Path(__file__).resolve().parent / "graph.json"
OUT_GRAPH = JSON_FILE.with_name("graph.png")
OUT_DENDRO = JSON_FILE.with_name("graph_dendrogram.png")
OUT_STATS = JSON_FILE.with_name("graph_stats.png")

GREY = "#c9c9c9"
ERA_ORDER = ["pre-1990", "1990-2005", "2006-12", "2013-17", "2018-", "frontier", "application"]

# dendrogram mode: True = family-blocked (same-family works always cluster first, so each
# super-family is one contiguous colored block matching the network); False = pure
# data-driven hop-distance clustering (families may interleave, more grey/bridges shown).
FAMILY_AWARE = True

# ---- methodological super-families: a 7-way semantic rollup of the fine `method` tags,
# aligned with the survey's era x method cross-cut. One color per family (muted, distinct).
F_FOUND = "Causal foundations (PO/DAG)"
F_PEER = "Peer effects / identification"
F_INTERF = "Interference & exposure"
F_DESIGN = "Design-based (marketplace/panels)"
F_NET = "Networks: higher-order & endogenous"
F_ML = "Causal ML / GNN / reviews"
F_APP = "Insider / financial application"
F_OTHER = "other"

FAMILY_ORDER = [F_FOUND, F_PEER, F_INTERF, F_DESIGN, F_NET, F_ML, F_APP, F_OTHER]

# PALETTE_MODE toggle keeps BOTH palettes so no color choice is ever lost:
#   "contrast" (default) = high-contrast, darkened orange/green (small-text legible, print-safe)
#   "muted"              = the original muted seaborn-style palette
PALETTE_MODE = "contrast"
_CONTRAST = {
    F_FOUND:  "#0066CC",  # blue
    F_PEER:   "#0E7E39",  # green (darkened from #119944 for small-text contrast)
    F_INTERF: "#E6194B",  # red
    F_DESIGN: "#6E6E6E",  # grey
    F_NET:    "#C25E00",  # orange (darkened from #FF8C00 for small-text contrast)
    F_ML:     "#911EB4",  # purple
    F_APP:    "#000000",  # black (the author's own application cluster — max contrast)
    F_OTHER:  "#C8C8C8",  # light grey fallback
}
_MUTED = {
    F_FOUND:  "#4c72b0", F_PEER: "#55a868", F_INTERF: "#c44e52", F_DESIGN: "#8c8c8c",
    F_NET:    "#dd8452", F_ML:   "#8172b3", F_APP:    "#937860", F_OTHER:  "#c8c8c8",
}
FAMILY_COLORS = _CONTRAST if PALETTE_MODE == "contrast" else _MUTED

SUPERFAMILY = {
    "potential-outcomes": F_FOUND, "foundations-graphical": F_FOUND,
    "foundations-bridge": F_FOUND, "structure-discovery": F_FOUND, "dynamic-causal": F_FOUND,
    "peer-effects-econometrics": F_PEER, "homophily-confound": F_PEER,
    "network-models": F_PEER, "design-exogeneity": F_PEER,
    "partial-interference": F_INTERF, "exposure-mapping": F_INTERF,
    "randomization-inference": F_INTERF, "neighborhood-ANI": F_INTERF,
    "design-marketplace": F_DESIGN, "dynamics-panels": F_DESIGN,
    "higher-order-hypergraph": F_NET, "endogenous-network": F_NET,
    "networks-policy": F_NET, "observational-network": F_NET,
    "ML-heterogeneity": F_ML, "causal-ml-bridge": F_ML, "gnn-causal": F_ML, "reviews": F_ML,
    "application-insider": F_APP, "financial-networks": F_APP,
}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#888888",
    "axes.linewidth": 0.8,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
})


def short_label(name: str) -> str:
    parts = re.findall(r"[A-Za-z]+|\d+", name)
    return parts[0] + parts[1][-2:] if len(parts) >= 2 else name


# ------------------------------------------------------------------ load + build
data = json.loads(JSON_FILE.read_text())
all_nodes = data["nodes"]

# a citation graph is about relations: drop degree-0 isolates so they don't float
# as dangling single authors on the margins (they remain in graph.json)
_edeg = Counter()
for e in data["edges"]:
    _edeg[e["source"]] += 1
    _edeg[e["target"]] += 1
isolates = sorted(n["id"] for n in all_nodes if _edeg[n["id"]] == 0)
nodes = [n for n in all_nodes if _edeg[n["id"]] > 0]

id2node = {n["id"]: n for n in nodes}
names = [n["id"] for n in nodes]
idx = {n: i for i, n in enumerate(names)}

rel_counts = Counter(e.get("rel") for e in data["edges"])

g = ig.Graph(directed=True)
g.add_vertices(names)
g.vs["era"] = [id2node[n].get("era", "?") for n in names]
g.vs["method"] = [id2node[n].get("method", "?") for n in names]
g.vs["label"] = [id2node[n].get("label") or short_label(n) for n in names]

elist = [(idx[e["source"]], idx[e["target"]]) for e in data["edges"]]
g.add_edges(elist)
g.es["weight"] = [rel_counts.get(e.get("rel"), 1) for e in data["edges"]]
g.es["rel"] = [e.get("rel", "unknown") for e in data["edges"]]

# ------------------------------------------------------------------ families + metrics
fam = [SUPERFAMILY.get(id2node[n].get("method", ""), F_OTHER) for n in names]
colors = [FAMILY_COLORS[f] for f in fam]
fam_count = Counter(fam)

g_und = g.as_undirected(combine_edges={"weight": "sum"})
deg = g.degree(mode="all")
# Fruchterman-Reingold spreads this graph far better than DRL (which collapses it into a
# central pile).
layout = g.layout_fruchterman_reingold(weights="weight", niter=700)
xs = [p[0] for p in layout.coords]
ys = [p[1] for p in layout.coords]
order = sorted(range(len(deg)), key=lambda i: deg[i], reverse=True)

# ------------------------------------------------------------------ FIGURE 1: network
fig, ax = plt.subplots(figsize=(20, 20))
ax.set_axis_off()

# edges: arc, within-family tinted / cross-family grey, width ~ sqrt(weight)
wmax = max(g.es["weight"]) if g.ecount() else 1
for e in g.es:
    s, t = e.source, e.target
    same = fam[s] == fam[t]
    col = colors[s] if same else GREY
    lw = 0.4 + (e["weight"] / wmax) ** 0.5 * 2.0
    ax.add_patch(FancyArrowPatch(
        (xs[s], ys[s]), (xs[t], ys[t]),
        connectionstyle="arc3,rad=0.09", arrowstyle="-|>",
        mutation_scale=6, lw=lw, color=col,
        alpha=0.85 if same else 0.45, zorder=1,
        shrinkA=4, shrinkB=4,
    ))

# nodes
sizes = [60 + (deg[i] ** 0.85) * 55 for i in range(len(deg))]
ax.scatter(xs, ys, s=sizes, c=colors, edgecolors="white", linewidths=1.0, zorder=2)

# node labels with white halo; font scales with degree so hubs read big and leaves
# stay quiet. adjustText (if installed) repels overlapping labels for a clean layout.
texts = []
for i in range(len(names)):
    fs = 6.3 + min(deg[i], 9) * 0.42
    txt = ax.text(xs[i], ys[i], g.vs[i]["label"], fontsize=fs, ha="center",
                  va="center", zorder=3, color="#1a1a1a")
    txt.set_path_effects([pe.withStroke(linewidth=2.3, foreground="white")])
    texts.append(txt)
try:
    from adjustText import adjust_text
    adjust_text(texts, ax=ax, expand=(1.05, 1.15), force_text=(0.3, 0.5),
                arrowprops=dict(arrowstyle="-", color="#cfcfcf", lw=0.4))
    print(f"adjustText: de-overlapped {len(texts)} labels")
except Exception as exc:
    print(f"adjustText not applied ({exc}); install 'adjustText' for clean label spacing")

# bottom legend: super-family color -> family (works), in the fixed survey order
handles = [
    Patch(facecolor=FAMILY_COLORS[f], edgecolor="white", label=f"{f}  ({fam_count[f]})")
    for f in FAMILY_ORDER if fam_count.get(f)
]
ax.legend(handles=handles, title="Thematic Families",
          loc="lower center", bbox_to_anchor=(0.5, -0.03), frameon=False,
          fontsize=9.5, title_fontsize=10.5, ncols=(len(handles) + 1) // 2)
fig.tight_layout()
fig.savefig(OUT_GRAPH, dpi=220, bbox_inches="tight")

# ------------------------------------------------------------------ hierarchical clustering
# average-linkage on citation-graph hop distance (disconnected pairs capped to max+1)
Z, link_color_func = None, None
try:
    import numpy as np
    from scipy.cluster.hierarchy import linkage, dendrogram
    from scipy.spatial.distance import squareform
    D = np.array(g_und.distances(), dtype=float)
    finite = D[np.isfinite(D)]
    D[~np.isfinite(D)] = (finite.max() if finite.size else 1.0) + 1.0
    np.fill_diagonal(D, 0.0)
    D = (D + D.T) / 2.0
    if FAMILY_AWARE:
        # add a separation larger than any within-family distance to every cross-family
        # pair => every within-family merge happens before any cross-family merge, so each
        # super-family becomes a contiguous colored block (within-family structure preserved)
        sep = float(D.max()) + 1.0
        fam_arr = np.array([FAMILY_ORDER.index(f) for f in fam])
        D = D + sep * (fam_arr[:, None] != fam_arr[None, :])
        np.fill_diagonal(D, 0.0)
    Z = linkage(squareform(D, checks=False), method="average")

    # color each merge by its subtree's DOMINANT super-family (strict majority), so the
    # family color climbs the verticals as far as it honestly can; grey only where a merge
    # is genuinely mixed/tied (the high cross-family bridges). Matches the network's palette.
    _n = len(names)
    _subcnt = {i: Counter([fam[i]]) for i in range(_n)}
    for _i, (_a, _b, _, _) in enumerate(Z):
        _subcnt[_n + _i] = _subcnt[int(_a)] + _subcnt[int(_b)]

    def link_color_func(k):
        cnt = _subcnt[k]
        fname, c = cnt.most_common(1)[0]
        return FAMILY_COLORS[fname] if c / sum(cnt.values()) > 0.5 else GREY
except Exception as exc:
    print(f"scipy dendrogram skipped ({exc}); install scipy+numpy for the clustering panel")

# ------------------------------------------------------------------ FIGURE 2: dendrogram
if Z is not None:
    fig2 = plt.figure(figsize=(10, 20))
    ax_d = fig2.add_subplot(1, 1, 1)
    dendrogram(
        Z, labels=[g.vs[i]["label"] for i in range(len(names))],
        leaf_rotation=0, leaf_font_size=7.0, ax=ax_d,
        link_color_func=link_color_func, orientation="right",
    )
    # right-oriented => leaves live on the Y axis: color the Y tick labels by super-family
    fam_of_short = {g.vs[i]["label"]: fam[i] for i in range(len(names))}
    for tl in ax_d.get_ymajorticklabels():
        tl.set_color(FAMILY_COLORS.get(fam_of_short.get(tl.get_text()), "#333333"))
    ax_d.set_ylabel("Cited work (author–year key)")
    ax_d.set_xlabel("Merge distance (citation-graph hops)")
    ax_d.tick_params(axis="y", pad=5)  # larger gap from the plot
    for s in ("top", "right"):
        ax_d.spines[s].set_visible(False)
    fig2.tight_layout()
    fig2.savefig(OUT_DENDRO, dpi=200, bbox_inches="tight")

# ------------------------------------------------------------------ FIGURE 3: works by era
# stacked by super-family; the legend carries each family's TOTAL count (so this one panel
# replaces the separate super-family-size bar)
fig3 = plt.figure(figsize=(10, 10))
ax_e = fig3.add_subplot(1, 1, 1)

eras = Counter(g.vs["era"])
ordered = [e for e in ERA_ORDER if e in eras] + [e for e in eras if e not in ERA_ORDER]
era_fam = {e: Counter() for e in ordered}
for i in range(len(names)):
    era_fam[g.vs[i]["era"]][fam[i]] += 1
bottoms = [0] * len(ordered)
for f in FAMILY_ORDER:
    if not fam_count.get(f):
        continue
    vals = [era_fam[e].get(f, 0) for e in ordered]
    if not any(vals):
        continue
    ax_e.bar(range(len(ordered)), vals, bottom=bottoms, color=FAMILY_COLORS[f],
             edgecolor="white", linewidth=0.5, zorder=3,
             label=f"{f.split(' (')[0]} ({fam_count[f]})")
    bottoms = [b + v for b, v in zip(bottoms, vals)]
ax_e.set_xticks(range(len(ordered))); ax_e.set_xticklabels(ordered, rotation=0, ha="center", fontsize=9)
ax_e.set_xlabel("Publication era")
ax_e.set_ylabel("Number of works")
ax_e.legend(fontsize=8, frameon=False, loc="upper left",
            title="Thematic Families", title_fontsize=8.5)
ax_e.spines["top"].set_visible(False); ax_e.spines["right"].set_visible(False)
ax_e.grid(axis="y", color="#eeeeee", zorder=0)

fig3.tight_layout(rect=[0, 0, 1, 0.96])
fig3.savefig(OUT_STATS, dpi=200, bbox_inches="tight")

# ------------------------------------------------------------------ network indices
# Compact descriptive statistics / centralities of the citation graph. Computed with igraph
# and printed only (not drawn) so the figures stay uncluttered; they substantiate the
# "hub"/"bridge" reading of the corpus and the thematic-family partition.
comps = g_und.connected_components()
_giant = comps.giant()
betw = g_und.betweenness()                               # unweighted, undirected (bridging)
pr = g.pagerank()                                        # directed citation influence
fam_modularity = g_und.modularity([FAMILY_ORDER.index(f) for f in fam])  # of the family split
INDICES = {
    "nodes": g.vcount(),
    "edges": g.ecount(),
    "density": g.density(),
    "mean_degree": sum(deg) / len(deg),
    "max_degree": max(deg),
    "components": len(comps),
    "giant_fraction": _giant.vcount() / g.vcount(),
    "diameter_giant": _giant.diameter(directed=False),
    "global_clustering": g_und.transitivity_undirected(mode="zero"),
    "family_modularity": fam_modularity,
}
_top_betw = sorted(range(len(names)), key=lambda i: betw[i], reverse=True)[:5]
_top_pr = sorted(range(len(names)), key=lambda i: pr[i], reverse=True)[:5]

# ------------------------------------------------------------------ console summary
print(f"wrote {OUT_GRAPH.name}, {OUT_DENDRO.name} and {OUT_STATS.name}")
print(f"{g.vcount()} connected nodes · {g.ecount()} edges · "
      f"{len([f for f in FAMILY_ORDER if fam_count.get(f)])} super-families "
      f"({len(all_nodes)} works in corpus; {len(isolates)} isolates omitted)")
for f in FAMILY_ORDER:
    if fam_count.get(f):
        print(f"  {f}: {fam_count[f]}")
if isolates:
    print("omitted isolates (0 edges):", ", ".join(isolates))
print("network indices: "
      f"density={INDICES['density']:.3f} · mean degree={INDICES['mean_degree']:.2f} · "
      f"max degree={INDICES['max_degree']} · components={INDICES['components']} "
      f"(giant {INDICES['giant_fraction']:.0%}) · giant diameter={INDICES['diameter_giant']} · "
      f"global clustering={INDICES['global_clustering']:.3f} · "
      f"family modularity={INDICES['family_modularity']:.3f}")
print("top hubs (degree):", ", ".join(f"{g.vs[i]['label']}({deg[i]})" for i in order[:10]))
print("top betweenness:", ", ".join(f"{g.vs[i]['label']}({betw[i]:.0f})" for i in _top_betw))
print("top PageRank:", ", ".join(f"{g.vs[i]['label']}({pr[i]:.3f})" for i in _top_pr))
try:
    plt.show()
except Exception:
    pass
