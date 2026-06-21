"""
textdrill.concepts — inducing the HIGHER-LEVEL concepts (the payoff).

This is the GraphRAG-style move, done in stdlib: paragraphs mention terms; terms
that co-occur across paragraphs form a weighted co-occurrence graph; communities
in that graph are coherent topics; each community becomes a CONCEPT node, named
by its strongest members and linked `about` to the paragraphs/objects it covers.

Pipeline:
  1. per-paragraph term sets come from the enrichment engines.
  2. build a term-term co-occurrence graph (weight = #paragraphs sharing both).
  3. detect communities by label propagation (deterministic, seed-ordered).
  4. each community -> one Concept node; name = top terms by total weight.
  5. ABOUT edges: paragraph -> concept if the paragraph carries >=1 member term;
     object -> concept if a paragraph that transcludes it is about the concept.
  6. SUBSUMES edges: a concept whose members are a superset of another's becomes
     its parent (a cheap hierarchy; the connectedpapers-style nesting).

Deterministic so the recursion fixpoint is meaningful.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional


@dataclass
class Concept:
    cid: str
    name: str
    members: list[str]                       # member terms
    paragraphs: set[str] = field(default_factory=set)
    weight: float = 0.0


def _cooccurrence(para_terms: dict[str, list[str]]
                  ) -> tuple[dict[str, float], dict[frozenset, float]]:
    node_w: dict[str, float] = defaultdict(float)
    edge_w: dict[frozenset, float] = defaultdict(float)
    for terms in para_terms.values():
        uniq = sorted(set(terms))
        for t in uniq:
            node_w[t] += 1.0
        for a, b in combinations(uniq, 2):
            edge_w[frozenset((a, b))] += 1.0
    return node_w, edge_w


def _label_propagation(nodes: list[str], edge_w: dict[frozenset, float],
                       max_iter: int = 20) -> dict[str, str]:
    adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for pair, w in edge_w.items():
        a, b = tuple(pair)
        adj[a].append((b, w)); adj[b].append((a, w))
    label = {n: n for n in nodes}            # seed: each its own
    order = sorted(nodes)                     # deterministic
    for _ in range(max_iter):
        changed = False
        for n in order:
            if not adj[n]:
                continue
            tally: dict[str, float] = defaultdict(float)
            for nb, w in adj[n]:
                tally[label[nb]] += w
            # pick max weight, tie-break by smallest label for determinism
            best = min((-w, lab) for lab, w in tally.items())[1]
            if label[n] != best:
                label[n] = best; changed = True
        if not changed:
            break
    return label


def induce(para_terms: dict[str, list[str]], bibkey: str,
           min_members: int = 1) -> list[Concept]:
    node_w, edge_w = _cooccurrence(para_terms)
    nodes = list(node_w)
    if not nodes:
        return []
    label = _label_propagation(nodes, edge_w)

    groups: dict[str, list[str]] = defaultdict(list)
    for term, lab in label.items():
        groups[lab].append(term)

    concepts: list[Concept] = []
    serial = 0
    # stable order: by group size desc then label
    for lab in sorted(groups, key=lambda L: (-len(groups[L]), L)):
        members = sorted(groups[lab], key=lambda t: (-node_w[t], t))
        if len(members) < min_members:
            continue
        serial += 1
        cid = f"{bibkey}_CON{serial:04d}"
        name = " / ".join(members[:3])
        covers = {p for p, terms in para_terms.items()
                  if set(terms) & set(members)}
        weight = sum(node_w[m] for m in members)
        concepts.append(Concept(cid=cid, name=name, members=members,
                                 paragraphs=covers, weight=weight))
    return concepts


def subsumption(concepts: list[Concept]) -> list[tuple[str, str]]:
    """parent_cid, child_cid where child's paragraph-cover ⊂ parent's."""
    edges: list[tuple[str, str]] = []
    for a in concepts:
        for b in concepts:
            if a.cid == b.cid:
                continue
            if b.paragraphs and b.paragraphs < a.paragraphs:
                edges.append((a.cid, b.cid))
    # keep only the nearest parent per child (smallest proper superset)
    best: dict[str, tuple[int, str]] = {}
    size = {c.cid: len(c.paragraphs) for c in concepts}
    for parent, child in edges:
        cand = (size[parent], parent)
        if child not in best or cand < best[child]:
            best[child] = cand
    return [(p, c) for c, (_, p) in best.items()]
