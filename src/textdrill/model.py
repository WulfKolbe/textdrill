"""
textdrill.model — the data model.

Two layers:

  * Tiddler        — the raw input record (a TiddlyWiki tiddler: fields + text).
  * KnowledgeGraph — the compiled artifact: typed Nodes + typed Edges.

The graph is PRIMARY and the parsers/enrichers are SENSORS that feed it — the
same inversion pdfdrill's semantic package uses. A Node accumulates evidence
(properties with provenance); an Edge is a typed, confidence-weighted, grounded
assertion. Everything is content-addressable (blake2b) so the whole pipeline is
idempotent: re-running over unchanged input produces byte-identical output.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Optional


# --------------------------------------------------------------------------- #
#  content identity (mirrors the blake2b convention used across the ecosystem) #
# --------------------------------------------------------------------------- #
def blake(*parts: Any, n: int = 16) -> str:
    """Stable short blake2b digest over the canonical JSON of *parts*."""
    h = hashlib.blake2b(digest_size=n)
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, ensure_ascii=False,
                            default=str).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


# --------------------------------------------------------------------------- #
#  node / edge vocabulary                                                      #
# --------------------------------------------------------------------------- #
class NodeType(str, Enum):
    PARAGRAPH = "paragraph"   # a text unit (tag:paragraph)
    SECTION   = "section"     # a structural grouping (from TOC)
    FORMULA   = "formula"     # FO — a transcluded equation
    IMAGE     = "image"       # PIC — a transcluded picture
    DIAGRAM   = "diagram"     # DIA — a transcluded diagram
    TABLE     = "table"       # TAB — a transcluded table
    FOOTNOTE  = "footnote"    # FN
    CITATION  = "citation"    # CIT — a bibliographic reference
    PAPER     = "paper"       # the document itself
    AUTHOR    = "author"      # author of the paper
    CONCEPT   = "concept"     # an INDUCED higher-level concept (the payoff)


class EdgeType(str, Enum):
    TRANSCLUDES = "transcludes"   # paragraph -> object  (a {{..||CODE}})
    REFERENCES  = "references"    # paragraph -> target  (a [[..]] link)
    PART_OF     = "part_of"       # paragraph -> section (TOC structure)
    NEXT        = "next"          # paragraph -> paragraph (reading order)
    ABOUT       = "about"         # paragraph/object -> concept
    SUBSUMES    = "subsumes"      # concept -> concept (hierarchy)
    AUTHORED_BY = "authored_by"   # paper -> author
    CITES       = "cites"         # paper -> citation
    DERIVED_FROM = "derived_from" # object -> object (provenance, optional)


# transclusion CODE -> NodeType  (bootstrapped from pdfdrill's vocabulary).
CODE_TO_TYPE: dict[str, NodeType] = {
    "FO": NodeType.FORMULA, "FREF": NodeType.FORMULA,
    "PIC": NodeType.IMAGE,  "DIA": NodeType.DIAGRAM,
    "TAB": NodeType.TABLE,  "FN": NodeType.FOOTNOTE,
    "CIT": NodeType.CITATION,
}


# --------------------------------------------------------------------------- #
#  tiddler                                                                     #
# --------------------------------------------------------------------------- #
@dataclass
class Tiddler:
    """A single TiddlyWiki record. `text` is the body; everything else a field."""
    title: str
    text: str = ""
    fields: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_obj(cls, o: dict[str, Any]) -> "Tiddler":
        o = dict(o)
        title = o.pop("title", "")
        text = o.pop("text", "")
        return cls(title=title, text=text, fields=o)

    @property
    def tags(self) -> list[str]:
        return _split_tags(self.fields.get("tags", ""))

    def has_tag(self, t: str) -> bool:
        return t in self.tags

    def get(self, key: str, default: Any = None) -> Any:
        if key == "title":
            return self.title
        if key == "text":
            return self.text
        return self.fields.get(key, default)

    def content_hash(self) -> str:
        return blake(self.title, self.text,
                     {k: v for k, v in self.fields.items() if k != "tdhash"})

    def to_obj(self) -> dict[str, Any]:
        o = {"title": self.title, "text": self.text}
        o.update(self.fields)
        return o


def _split_tags(raw: Any) -> list[str]:
    """Parse a TiddlyWiki tags string: space-separated, [[bracketed phrases]]."""
    if isinstance(raw, list):
        return [str(t) for t in raw]
    s = str(raw or "")
    out, i, n = [], 0, len(s)
    while i < n:
        if s[i].isspace():
            i += 1
            continue
        if s.startswith("[[", i):
            j = s.find("]]", i + 2)
            if j == -1:
                out.append(s[i + 2:]); break
            out.append(s[i + 2:j]); i = j + 2
        else:
            j = i
            while j < n and not s[j].isspace():
                j += 1
            out.append(s[i:j]); i = j
    return out


# --------------------------------------------------------------------------- #
#  graph                                                                       #
# --------------------------------------------------------------------------- #
@dataclass
class Node:
    id: str                       # canonical id == tiddler title where one exists
    type: NodeType
    label: str = ""               # human label (caption / title / concept name)
    props: dict[str, Any] = field(default_factory=dict)
    gloss: str = ""               # best textual representation (for "spoken" mode)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type.value, "label": self.label,
                "gloss": self.gloss, **{f"prop_{k}": v for k, v in self.props.items()}}


@dataclass
class Edge:
    src: str
    type: EdgeType
    dst: str
    confidence: float = 1.0
    produced_by: str = ""
    grounding: Optional[dict[str, Any]] = None

    def key(self) -> tuple:
        return (self.src, self.type.value, self.dst)

    def to_dict(self) -> dict[str, Any]:
        d = {"src": self.src, "type": self.type.value, "dst": self.dst,
             "confidence": round(self.confidence, 4)}
        if self.produced_by:
            d["produced_by"] = self.produced_by
        if self.grounding:
            d["grounding"] = self.grounding
        return d


class KnowledgeGraph:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self._edges: dict[tuple, Edge] = {}
        self._counter: dict[str, int] = {}

    # -- nodes -------------------------------------------------------------- #
    def add(self, node: Node) -> Node:
        if node.id in self.nodes:                    # merge props on re-add
            cur = self.nodes[node.id]
            cur.props.update(node.props)
            cur.label = cur.label or node.label
            cur.gloss = cur.gloss or node.gloss
            return cur
        self.nodes[node.id] = node
        return node

    def get(self, nid: str) -> Optional[Node]:
        return self.nodes.get(nid)

    def of_type(self, t: NodeType) -> list[Node]:
        return [n for n in self.nodes.values() if n.type == t]

    def mint_id(self, bibkey: str, type_code: str) -> str:
        self._counter[type_code] = self._counter.get(type_code, 0) + 1
        return f"{bibkey}_{type_code}{self._counter[type_code]:04d}"

    # -- edges -------------------------------------------------------------- #
    def link(self, src: str, type: EdgeType, dst: str, confidence: float = 1.0,
             produced_by: str = "", grounding: Optional[dict] = None) -> Edge:
        e = Edge(src, type, dst, confidence, produced_by, grounding)
        prev = self._edges.get(e.key())
        if prev is None or confidence > prev.confidence:
            self._edges[e.key()] = e
        return self._edges[e.key()]

    @property
    def edges(self) -> list[Edge]:
        return list(self._edges.values())

    def out(self, nid: str, type: Optional[EdgeType] = None) -> list[Edge]:
        return [e for e in self._edges.values()
                if e.src == nid and (type is None or e.type == type)]

    def into(self, nid: str, type: Optional[EdgeType] = None) -> list[Edge]:
        return [e for e in self._edges.values()
                if e.dst == nid and (type is None or e.type == type)]

    # -- identity ----------------------------------------------------------- #
    def fingerprint(self) -> str:
        """A hash of the whole graph — drives the recursion fixpoint test."""
        nodes = sorted(json.dumps(n.to_dict(), sort_keys=True, default=str)
                       for n in self.nodes.values())
        edges = sorted(json.dumps(e.to_dict(), sort_keys=True, default=str)
                       for e in self._edges.values())
        return blake(nodes, edges)

    def stats(self) -> dict[str, int]:
        s = {f"node:{t.value}": len(self.of_type(t)) for t in NodeType}
        for et in EdgeType:
            s[f"edge:{et.value}"] = sum(1 for e in self._edges.values() if e.type == et)
        return {k: v for k, v in s.items() if v}
