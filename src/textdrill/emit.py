"""
textdrill.emit — write the compiled knowledge back out.

Three write modes (mirroring semtw.py), all idempotent via the `tdhash` field:

  * annotate — enhanced copies of the paragraph tiddlers (extra fields:
               td.spoken / td.concepts / tdhash) PLUS new $Bibkey_CON#### concept
               tiddlers. Existing fields are preserved.
  * replace  — same set, but paragraph `text` is replaced by the chosen render
               mode (default: spoken) — for building a talk script.
  * sidecar  — inputs untouched; everything lands in a separate JSON array.

Plus graph exports: a JSON graph (nodes+edges) and GraphML for Gephi/yEd, and a
concept-tiddler set you can drop straight into a TiddlyWiki.
"""
from __future__ import annotations

import json
import xml.sax.saxutils as sx
from pathlib import Path
from typing import Optional

from .compiler import Result
from .model import EdgeType, KnowledgeGraph, NodeType, Tiddler


# --------------------------------------------------------------- tiddler emit
def _concept_tiddlers(res: Result) -> list[dict]:
    g = res.graph
    out = []
    for c in g.of_type(NodeType.CONCEPT):
        about = [e.src for e in g.into(c.id, EdgeType.ABOUT)]
        parents = [e.src for e in g.into(c.id, EdgeType.SUBSUMES)]
        children = [e.dst for e in g.out(c.id, EdgeType.SUBSUMES)]
        text = (f"Higher-level concept induced from {len(about)} elements.\n\n"
                f"Members: {', '.join(c.props.get('members', []))}\n\n"
                + "".join(f"* [[{a}]]\n" for a in sorted(about)))
        out.append({
            "title": c.id, "tags": "concept td.generated",
            "caption": c.label, "members": ", ".join(c.props.get("members", [])),
            "weight": c.props.get("weight", 0),
            "subsumes": " ".join(f"[[{x}]]" for x in children),
            "parent": " ".join(f"[[{x}]]" for x in parents),
            "text": text,
        })
    return out


def _enhanced_paragraphs(res: Result, mode: str, render_mode: str) -> list[dict]:
    out = []
    for p in res.corpus.paragraphs:
        renders = res.renders.get(p.title, {})
        concepts = sorted({e.dst for e in res.graph.out(p.title, EdgeType.ABOUT)})
        base = p.to_obj()
        extra = {
            "td.spoken": renders.get("spoken", ""),
            "td.typed": renders.get("typed", ""),
            "td.concepts": " ".join(f"[[{c}]]" for c in concepts),
            "tdhash": p.content_hash(),
        }
        if mode == "replace":
            base["text"] = renders.get(render_mode, base["text"])
        base.update(extra)
        out.append(base)
    return out


def emit_tiddlers(res: Result, mode: str = "annotate",
                  render_mode: str = "spoken") -> list[dict]:
    if mode not in ("annotate", "replace", "sidecar"):
        raise ValueError(f"unknown write mode {mode!r}")
    paras = _enhanced_paragraphs(res, mode, render_mode)
    cons = _concept_tiddlers(res)
    if mode == "sidecar":
        return cons + [{**p, "title": p["title"] + " (textdrill)",
                        "tags": (p.get("tags", "") + " td.sidecar").strip()}
                       for p in paras]
    return paras + cons


# ------------------------------------------------------------- graph exports
def graph_json(g: KnowledgeGraph) -> dict:
    return {"nodes": [n.to_dict() for n in g.nodes.values()],
            "edges": [e.to_dict() for e in g.edges],
            "stats": g.stats()}


def graph_graphml(g: KnowledgeGraph) -> str:
    def esc(x): return sx.escape(str(x))
    rows = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
            '<key id="type" for="node" attr.name="type" attr.type="string"/>',
            '<key id="label" for="node" attr.name="label" attr.type="string"/>',
            '<key id="etype" for="edge" attr.name="type" attr.type="string"/>',
            '<key id="w" for="edge" attr.name="confidence" attr.type="double"/>',
            '<graph edgedefault="directed">']
    for n in g.nodes.values():
        rows.append(f'<node id="{esc(n.id)}">'
                    f'<data key="type">{esc(n.type.value)}</data>'
                    f'<data key="label">{esc(n.label)}</data></node>')
    for i, e in enumerate(g.edges):
        rows.append(f'<edge id="e{i}" source="{esc(e.src)}" target="{esc(e.dst)}">'
                    f'<data key="etype">{esc(e.type.value)}</data>'
                    f'<data key="w">{e.confidence}</data></edge>')
    rows.append('</graph></graphml>')
    return "\n".join(rows)


def write_all(res: Result, outdir: str | Path, *, mode: str = "annotate",
              render_mode: str = "spoken") -> dict[str, str]:
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    bib = res.context.bibkey
    paths: dict[str, str] = {}

    tids = emit_tiddlers(res, mode, render_mode)
    p1 = outdir / f"{bib}.textdrill.tw.json"
    p1.write_text(json.dumps(tids, indent=2, ensure_ascii=False), encoding="utf-8")
    paths["tiddlers"] = str(p1)

    p2 = outdir / f"{bib}.graph.json"
    p2.write_text(json.dumps(graph_json(res.graph), indent=2, ensure_ascii=False),
                  encoding="utf-8")
    paths["graph_json"] = str(p2)

    p3 = outdir / f"{bib}.graph.graphml"
    p3.write_text(graph_graphml(res.graph), encoding="utf-8")
    paths["graphml"] = str(p3)

    # a ready-to-read "spoken script" of the whole doc in reading order
    lines = [f"# {res.context.title or bib} — spoken rendering\n"]
    for t in res.context.reading_order:
        sp = res.renders.get(t, {}).get("spoken")
        if sp:
            lines.append(sp + "\n")
    p4 = outdir / f"{bib}.spoken.md"
    p4.write_text("\n".join(lines), encoding="utf-8")
    paths["spoken"] = str(p4)
    return paths
