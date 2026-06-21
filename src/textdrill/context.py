"""
textdrill.context — "CONTEXT is everything".

Document structure IS a semantic roadmap. Before touching a single paragraph we
read the front-matter and TOC to build a DocContext that conditions every later
decision:

  * reading_order  — the linear paragraph sequence (from TOC or input order)
  * sections       — section title -> [member paragraph titles]
  * section_of     — paragraph title -> section title
  * seed_terms     — salient terms from title + abstract + introduction; these
                     are priors that bias concept induction toward the paper's
                     actual subject matter instead of generic noun soup
  * authors        — author names (for authored_by edges)
  * domain         — coarse domain hint (math/physics/cs/...) from seed terms

The seed terms are the bootstrap: the abstract tells us what the paper is about,
so the very first enrichment pass already has a topical prior.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .model import Tiddler
from .ingest import Corpus

_WORD = re.compile(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß-]{2,}")
_STOP = set("""the a an of and or to in on for with by is are was were be been being
this that these those it its as at from into than then thus we our their his her
which who whom whose can may might will would shall should must not no nor but if
each any all some such more most other another between within without using used
use uses based given paper section figure table equation shows show result results
""".split())

_DOMAIN_LEX = {
    "physics": {"field", "mass", "energy", "tensor", "metric", "quantum",
                "particle", "geometry", "spacetime", "lagrangian", "eigenvalue"},
    "math":    {"theorem", "lemma", "proof", "manifold", "operator", "algebra",
                "topology", "curvature", "measure", "vector", "matrix"},
    "cs":      {"model", "algorithm", "graph", "language", "neural", "embedding",
                "retrieval", "semantic", "parser", "agent", "dataset"},
}


@dataclass
class DocContext:
    bibkey: str
    title: str = ""
    abstract: str = ""
    reading_order: list[str] = field(default_factory=list)
    sections: dict[str, list[str]] = field(default_factory=dict)
    section_of: dict[str, str] = field(default_factory=dict)
    seed_terms: list[str] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    domain: str = "general"

    def context_header(self) -> str:
        """A compact textual roadmap — handy to prepend to an LLM prompt."""
        secs = "; ".join(self.sections) if self.sections else "(flat)"
        return (f"PAPER {self.bibkey}: {self.title}\n"
                f"domain={self.domain}; authors={', '.join(self.authors) or '?'}\n"
                f"sections: {secs}\n"
                f"about: {', '.join(self.seed_terms[:12])}")


def _struct(corpus: Corpus, *roles: str) -> Optional[Tiddler]:
    want = set(roles)
    for t in corpus.structure:
        tags = {x.lower() for x in t.tags}
        role = str(t.get("role", "")).lower()
        if tags & want or role in want:
            return t
    return None


def _toc_order(toc: Optional[Tiddler]) -> list[str]:
    """TOC text is a TW list: lines of '* [[Title]]' or '[[Title]]' or 'Title'."""
    if not toc:
        return []
    order: list[str] = []
    for line in toc.text.splitlines():
        line = line.strip().lstrip("*# ").strip()
        if not line:
            continue
        m = re.match(r"\[\[([^\]]+?)\]\]", line)
        order.append(m.group(1) if m else line)
    return order


def _terms(*texts: str) -> list[str]:
    freq: dict[str, int] = {}
    for txt in texts:
        for w in _WORD.findall(txt or ""):
            lw = w.lower()
            if lw in _STOP or len(lw) < 4:
                continue
            freq[lw] = freq.get(lw, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))]


def _domain(seed: list[str]) -> str:
    s = set(seed)
    scores = {d: len(s & lex) for d, lex in _DOMAIN_LEX.items()}
    best = max(scores, key=scores.get) if scores else "general"
    return best if scores.get(best, 0) >= 2 else "general"


def build_context(corpus: Corpus) -> DocContext:
    ctx = DocContext(bibkey=corpus.bibkey)

    paper = _struct(corpus, "bibinfo", "frontmatter", "paper")
    abstract = _struct(corpus, "abstract")
    intro = _struct(corpus, "introduction", "preamble")
    toc = _struct(corpus, "toc")

    if paper:
        ctx.title = str(paper.get("caption") or paper.get("name") or paper.title)
        authors = paper.get("authors") or paper.get("author") or ""
        if isinstance(authors, list):
            ctx.authors = [str(a) for a in authors]
        elif authors:
            ctx.authors = [a.strip() for a in re.split(r"[;,]| and ", str(authors)) if a.strip()]
    if abstract:
        ctx.abstract = abstract.text

    # reading order: TOC if present, else input order of paragraph tiddlers
    order = _toc_order(toc)
    para_titles = [p.title for p in corpus.paragraphs]
    if order:
        present = [t for t in order if t in set(para_titles)]
        ctx.reading_order = present + [t for t in para_titles if t not in set(present)]
    else:
        ctx.reading_order = para_titles

    # sections: from TOC structure ('! Heading' then its paragraphs), else one bucket
    ctx.sections, ctx.section_of = _sections_from_toc(toc, para_titles)

    ctx.seed_terms = _terms(ctx.title, ctx.abstract, intro.text if intro else "")
    ctx.domain = _domain(ctx.seed_terms)
    return ctx


def _sections_from_toc(toc: Optional[Tiddler], para_titles: list[str]
                       ) -> tuple[dict[str, list[str]], dict[str, str]]:
    sections: dict[str, list[str]] = {}
    section_of: dict[str, str] = {}
    if not toc:
        return sections, section_of
    cur = "Body"
    present = set(para_titles)
    for line in toc.text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("!") or (s.startswith("#") and "[[" not in s):
            cur = s.lstrip("!# ").strip()
            sections.setdefault(cur, [])
            continue
        m = re.search(r"\[\[([^\]]+?)\]\]", s)
        title = m.group(1) if m else s.lstrip("*# ").strip()
        if title in present:
            sections.setdefault(cur, []).append(title)
            section_of[title] = cur
    return sections, section_of
