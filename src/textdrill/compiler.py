"""
textdrill.compiler — the semantic compiler.

Phases (each pure-ish; the graph is the accumulator):

  0 INGEST     classify the JSON array; content-hash everything.
  1 CONTEXT    build the DocContext roadmap from TOC/abstract/author.
  2 PARSE      parse every paragraph into a transclusion AST.
  3 RESOLVE    materialise object nodes; render paragraphs in every mode
               (tiddlywiki / spoken / typed / plain) -> per-object knowledge rep.
  4 ENRICH     run the engines over the SPOKEN rendering (clean noun phrases).
  5 INDUCE     co-occurrence -> communities -> higher-level CONCEPT nodes.
  6 RECURSE    feed concept names back into the context seeds and re-run 4-5
               until the graph fingerprint stops changing (fixpoint) — the
               self-reinforcement loop.

Returns a KnowledgeGraph plus the resolved render table.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from . import concepts as C
from .context import DocContext, build_context
from .enrich import Engine, default_engines, run_engines
from .ingest import Corpus, classify
from .model import (CODE_TO_TYPE, EdgeType, KnowledgeGraph, Node, NodeType,
                    Tiddler)
from .templates import TemplateRegistry, render_paragraph
from .transclude import links, transclusions

MODES = ("tiddlywiki", "spoken", "typed", "plain")


@dataclass
class Result:
    graph: KnowledgeGraph
    context: DocContext
    corpus: Corpus
    registry: TemplateRegistry
    renders: dict[str, dict[str, str]] = field(default_factory=dict)  # title->mode->text
    para_terms: dict[str, list[str]] = field(default_factory=dict)
    iterations: int = 0


class Compiler:
    def __init__(self, *, engines: Optional[list[Engine]] = None,
                 llm_complete: Optional[Callable[[str], str]] = None,
                 max_iter: int = 4, min_concept_members: int = 1) -> None:
        self.engines = engines or default_engines(llm_complete)
        self.max_iter = max_iter
        self.min_members = min_concept_members

    # ---------------------------------------------------------------- compile
    def compile(self, tiddlers: list[Tiddler], bibkey: str = "") -> Result:
        corpus = classify(tiddlers, bibkey)                       # phase 0
        ctx = build_context(corpus)                               # phase 1
        reg = TemplateRegistry().load(tiddlers)
        g = KnowledgeGraph()

        self._seed_structure(g, corpus, ctx)
        renders = self._resolve(g, corpus, ctx, reg)              # phases 2-3

        # phases 4-6: enrich + induce, looped to a fixpoint -------------------
        para_terms: dict[str, list[str]] = {}
        iterations = 0
        prev_fp = None
        seeds_extra: list[str] = []
        for it in range(self.max_iter):
            iterations = it + 1
            ctx.seed_terms = _merge_seeds(ctx.seed_terms, seeds_extra)
            para_terms = self._enrich(corpus, ctx, renders)
            self._reset_concepts(g)
            self._induce(g, corpus, para_terms, ctx)
            fp = g.fingerprint()
            if fp == prev_fp:                 # graph stable -> stop
                break
            prev_fp = fp
            # self-reinforcement: induced concept names become next-round seeds
            seeds_extra = [w for c in g.of_type(NodeType.CONCEPT)
                           for w in c.props.get("members", [])][:60]

        self._reading_order(g, ctx)
        return Result(graph=g, context=ctx, corpus=corpus, registry=reg,
                      renders=renders, para_terms=para_terms, iterations=iterations)

    # ----------------------------------------------------------- phase 1 nodes
    def _seed_structure(self, g: KnowledgeGraph, corpus: Corpus, ctx: DocContext):
        g.add(Node(id=ctx.bibkey, type=NodeType.PAPER,
                   label=ctx.title or ctx.bibkey,
                   props={"domain": ctx.domain, "abstract": ctx.abstract[:280]}))
        for a in ctx.authors:
            aid = f"{ctx.bibkey}_AUTH_{_slug(a)}"
            g.add(Node(id=aid, type=NodeType.AUTHOR, label=a))
            g.link(ctx.bibkey, EdgeType.AUTHORED_BY, aid, produced_by="context")
        for sec in ctx.sections:
            sid = f"{ctx.bibkey}_SEC_{_slug(sec)}"
            g.add(Node(id=sid, type=NodeType.SECTION, label=sec))

    # --------------------------------------------------------- phases 2-3 core
    def _resolve(self, g: KnowledgeGraph, corpus: Corpus, ctx: DocContext,
                 reg: TemplateRegistry) -> dict[str, dict[str, str]]:
        resolve = corpus.resolve
        renders: dict[str, dict[str, str]] = {}

        for p in corpus.paragraphs:
            g.add(Node(id=p.title, type=NodeType.PARAGRAPH,
                       label=_first_words(p.text), props={"tdhash": p.content_hash()}))
            # render in every mode (this is the per-object knowledge representation)
            renders[p.title] = {m: render_paragraph(p.text, m, reg, resolve) for m in MODES}
            g.get(p.title).gloss = renders[p.title]["spoken"]

            # transclusion edges -> object nodes
            for tr in transclusions(p.text):
                if not tr.title:
                    continue
                obj = resolve(tr.title)
                ntype = (CODE_TO_TYPE.get(tr.code)
                         or (corpus.object_type(obj) if obj else None)
                         or NodeType.PARAGRAPH)
                label = ""
                gloss = ""
                if obj is not None:
                    label = str(obj.get("caption") or obj.get("label") or obj.title)
                    gloss = reg.render_transclusion(tr, obj, "spoken")
                g.add(Node(id=tr.title, type=ntype, label=label, gloss=gloss,
                           props=_obj_props(obj)))
                g.link(p.title, EdgeType.TRANSCLUDES, tr.title, produced_by="parse",
                       grounding={"code": tr.code, "para": p.title})
                if ntype == NodeType.CITATION:
                    g.link(ctx.bibkey, EdgeType.CITES, tr.title, produced_by="parse")

            # link edges
            for ln in links(p.text):
                g.link(p.title, EdgeType.REFERENCES, ln.target, confidence=0.9,
                       produced_by="parse")

            # part_of (section)
            sec = ctx.section_of.get(p.title)
            if sec:
                g.link(p.title, EdgeType.PART_OF, f"{ctx.bibkey}_SEC_{_slug(sec)}",
                       produced_by="context")
        return renders

    # ------------------------------------------------------------- phase 4
    def _enrich(self, corpus: Corpus, ctx: DocContext,
                renders: dict[str, dict[str, str]]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for p in corpus.paragraphs:
            spoken = renders[p.title]["spoken"]       # clean noun phrases, no LaTeX
            fused = run_engines(spoken, ctx, self.engines)
            out[p.title] = [_canon(t) for t, _ in fused[:10]]
        return out

    # ------------------------------------------------------------- phase 5
    def _induce(self, g: KnowledgeGraph, corpus: Corpus,
                para_terms: dict[str, list[str]], ctx: DocContext):
        concepts = C.induce(para_terms, ctx.bibkey, self.min_members)
        for c in concepts:
            g.add(Node(id=c.cid, type=NodeType.CONCEPT, label=c.name,
                       props={"members": c.members, "weight": round(c.weight, 2)}))
            for p in c.paragraphs:
                g.link(p, EdgeType.ABOUT, c.cid, confidence=0.8, produced_by="induce")
                # objects transcluded by an about-paragraph inherit the concept
                for e in g.out(p, EdgeType.TRANSCLUDES):
                    g.link(e.dst, EdgeType.ABOUT, c.cid, confidence=0.5,
                           produced_by="induce")
        for parent, child in C.subsumption(concepts):
            g.link(parent, EdgeType.SUBSUMES, child, produced_by="induce")

    def _reset_concepts(self, g: KnowledgeGraph):
        for n in list(g.nodes.values()):
            if n.type == NodeType.CONCEPT:
                del g.nodes[n.id]
        for key in [e.key() for e in g.edges
                    if e.type in (EdgeType.ABOUT, EdgeType.SUBSUMES)]:
            g._edges.pop(key, None)

    def _reading_order(self, g: KnowledgeGraph, ctx: DocContext):
        order = [t for t in ctx.reading_order if g.get(t)]
        for a, b in zip(order, order[1:]):
            g.link(a, EdgeType.NEXT, b, produced_by="context")


# --------------------------------------------------------------------------- #
def _canon(term: str) -> str:
    """Fold single-word Title-case tokens to lowercase so 'Heim'/'heim' merge;
    keep multiword phrases and internal-caps proper nouns as written."""
    if " " not in term and term.istitle():
        return term.lower()
    return term


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in s).strip("_")[:40] or "x"


def _first_words(text: str, n: int = 8) -> str:
    import re
    clean = re.sub(r"\{\{[^{}]*\}\}|\[\[[^\]]*\]\]", "", text)
    return " ".join(clean.split()[:n])


def _obj_props(obj: Optional[Tiddler]) -> dict:
    if obj is None:
        return {}
    keep = ("caption", "label", "latex", "code", "src", "page", "authors", "year")
    return {k: obj.get(k) for k in keep if obj.get(k) not in (None, "")}


def _merge_seeds(base: list[str], extra: list[str]) -> list[str]:
    seen, out = set(), []
    for w in list(base) + [e.lower() for e in extra]:
        if w not in seen:
            seen.add(w); out.append(w)
    return out
