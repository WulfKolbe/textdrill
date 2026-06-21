"""
textdrill.enrich — term/keyphrase extraction engines.

Four-engine architecture mirroring semtw.py — but only the heuristic engine is
implemented in stdlib so the compiler runs with ZERO dependencies. The other
three are registered behind the same interface and light up when their library
(or an API key) is present. Bootstrap first, scale later.

    Engine.extract(text, ctx) -> list[(term, weight)]

  * heuristic — capitalised phrases + context-seed matches + symbol names.
  * spacy     — noun-chunks + NER         (pip install spacy)              [hook]
  * amrlib    — AMR concept nodes          (pip install amrlib)            [hook]
  * llm       — LLM keyphrase/relation extraction over the SPOKEN gloss,
                grounded in the DocContext header (WikiChat-style grounding) [hook]

The LLM engine is intentionally the last resort and consumes the *spoken*
rendering (clean noun phrases, no raw LaTeX), grounded by the context header —
the same "ground the model, don't trust it raw" stance as Stanford OVAL's work.
"""
from __future__ import annotations

import re
from typing import Callable, Optional, Protocol

from .context import DocContext, _WORD, _STOP

_CAP_PHRASE = re.compile(r"\b([A-ZÄÖÜ][\w-]+(?:\s+[A-ZÄÖÜ][\w-]+){0,3})\b")
_IDENTIFIER = re.compile(r"[_/]|\d")          # IDs / titles leaking from links
# sentence-initial gerunds/verbs that capitalise but aren't concepts
_VERB_CAP = {"comparing", "solving", "using", "following", "applying",
             "considering", "noting", "letting", "setting", "taking", "given"}


def _is_noise(term: str) -> bool:
    low = term.lower()
    if low in _STOP or low in _VERB_CAP:
        return True
    if _IDENTIFIER.search(term):              # Heim1979_intro, fig/lattice.svg
        return True
    return len(term) < 4


class Engine(Protocol):
    name: str
    def available(self) -> bool: ...
    def extract(self, text: str, ctx: DocContext) -> list[tuple[str, float]]: ...


class HeuristicEngine:
    name = "heuristic"

    def available(self) -> bool:
        return True

    def extract(self, text: str, ctx: DocContext) -> list[tuple[str, float]]:
        scores: dict[str, float] = {}
        seeds = set(ctx.seed_terms[:40])
        # 1) capitalised multi-word phrases (proper concepts, named methods)
        for m in _CAP_PHRASE.finditer(text):
            phrase = m.group(1).strip()
            if _is_noise(phrase):
                continue
            scores[phrase] = scores.get(phrase, 0.0) + 1.6
        # 2) context-seed hits (the abstract told us what matters)
        for w in _WORD.findall(text):
            lw = w.lower()
            if _is_noise(w):
                continue
            if lw in seeds:
                scores[lw] = scores.get(lw, 0.0) + 1.2
            elif lw not in _STOP and len(lw) >= 6:
                scores[lw] = scores.get(lw, 0.0) + 0.3
        # normalise, drop singletons unless seed-backed
        out = [(t, w) for t, w in scores.items()
               if w >= 1.0 or t.lower() in seeds]
        out.sort(key=lambda kv: (-kv[1], kv[0]))
        return out[:12]


class SpacyEngine:
    name = "spacy"
    def __init__(self) -> None:
        self._nlp = None
    def available(self) -> bool:
        try:
            import spacy  # noqa: F401
            return True
        except Exception:
            return False
    def extract(self, text: str, ctx: DocContext) -> list[tuple[str, float]]:
        if self._nlp is None:
            import spacy
            self._nlp = spacy.load("en_core_web_sm")
        doc = self._nlp(text)
        terms: dict[str, float] = {}
        for ch in doc.noun_chunks:
            terms[ch.text.strip()] = terms.get(ch.text.strip(), 0.0) + 1.0
        for ent in doc.ents:
            terms[ent.text.strip()] = terms.get(ent.text.strip(), 0.0) + 1.5
        return sorted(terms.items(), key=lambda kv: -kv[1])[:12]


class LLMEngine:
    """Grounded keyphrase extraction. `complete(prompt) -> str` is injected so
    pdfdrill's llm_delegate (OpenAI/Perplexity from .env) can back it without
    textdrill importing any key. Returns [] if no backend wired."""
    name = "llm"
    def __init__(self, complete: Optional[Callable[[str], str]] = None) -> None:
        self.complete = complete
    def available(self) -> bool:
        return self.complete is not None
    def extract(self, text: str, ctx: DocContext) -> list[tuple[str, float]]:
        if not self.complete:
            return []
        prompt = (f"{ctx.context_header()}\n\n"
                  "Extract 3-8 key concepts (noun phrases) from the passage below. "
                  "Stay grounded in the passage; do not invent. One per line.\n\n"
                  f"PASSAGE:\n{text}")
        try:
            raw = self.complete(prompt)
        except Exception:
            return []
        out = []
        for ln in raw.splitlines():
            t = ln.strip(" -*\t")
            if t and len(t) < 60:
                out.append((t, 1.4))
        return out[:8]


def default_engines(llm_complete: Optional[Callable[[str], str]] = None) -> list[Engine]:
    engines: list[Engine] = [HeuristicEngine()]
    sp = SpacyEngine()
    if sp.available():
        engines.append(sp)
    if llm_complete is not None:
        engines.append(LLMEngine(llm_complete))
    return engines


def run_engines(text: str, ctx: DocContext, engines: list[Engine]
                ) -> list[tuple[str, float]]:
    """Fuse the engines: sum weights for the same (lowercased) term."""
    merged: dict[str, tuple[str, float]] = {}
    for eng in engines:
        try:
            pairs = eng.extract(text, ctx)
        except Exception:
            continue
        for term, w in pairs:
            key = term.lower()
            disp, acc = merged.get(key, (term, 0.0))
            merged[key] = (disp, acc + w)
    fused = sorted(merged.values(), key=lambda kv: -kv[1])
    return fused
