"""
textdrill.transclude — the transclusion parser.

Turns a `paragraph` tiddler's text into an AST: an ordered list of spans, each
one of:

    Text(s)                       — literal prose
    Transclusion(title, code, field)   — {{Title}} / {{Title||CODE}} / {{Title!!field}}
    Link(target, display)         — [[Target]] / [[Display|Target]]

This is the front-end the rest of the compiler builds on. The grammar is the
real (subset of) TiddlyWiki transclusion/link syntax, so the SAME canonical
text the wiki renders for free is what we compile — no second source of truth.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Union

# {{ ... }} — non-greedy, no nested braces (TW transclusions don't nest in text)
_TRANSCLUDE = re.compile(r"\{\{([^{}]*?)\}\}")
# [[Display|Target]] or [[Target]]
_LINK = re.compile(r"\[\[([^\]]+?)\]\]")
_SERIAL = re.compile(r"(\d+)")


@dataclass
class Text:
    s: str


@dataclass
class Transclusion:
    title: str          # the transcluded tiddler ("" for a bare {{||TEMPLATE}})
    code: str = ""      # template code after || (FO, DIA, CIT, ...)
    field: str = ""     # field after !! ({{Title!!caption}})

    @property
    def serial(self) -> str:
        """The trailing number used as the spoken ordinal ('formula 12')."""
        m = _SERIAL.findall(self.title.split("_")[-1]) or _SERIAL.findall(self.title)
        return m[-1].lstrip("0") or m[-1] if m else ""


@dataclass
class Link:
    target: str
    display: str = ""


Span = Union[Text, Transclusion, Link]


def _parse_transclusion(body: str) -> Transclusion:
    body = body.strip()
    code = field = ""
    if "||" in body:
        body, code = body.split("||", 1)
        body, code = body.strip(), code.strip()
    if "!!" in body:
        body, field = body.split("!!", 1)
        body, field = body.strip(), field.strip()
    return Transclusion(title=body, code=code, field=field)


def parse(text: str) -> list[Span]:
    """Tokenise *text* into a flat AST of Text / Transclusion / Link spans."""
    spans: list[Span] = []
    i, n = 0, len(text)
    while i < n:
        m_t = _TRANSCLUDE.search(text, i)
        m_l = _LINK.search(text, i)
        # pick the earliest match
        nxt = None
        if m_t and m_l:
            nxt = m_t if m_t.start() <= m_l.start() else m_l
        else:
            nxt = m_t or m_l
        if nxt is None:
            if i < n:
                spans.append(Text(text[i:]))
            break
        if nxt.start() > i:
            spans.append(Text(text[i:nxt.start()]))
        if nxt is m_t:
            spans.append(_parse_transclusion(nxt.group(1)))
        else:
            inner = nxt.group(1)
            if "|" in inner:
                disp, tgt = inner.split("|", 1)
                spans.append(Link(target=tgt.strip(), display=disp.strip()))
            else:
                spans.append(Link(target=inner.strip()))
        i = nxt.end()
    return spans


def transclusions(text: str) -> list[Transclusion]:
    return [s for s in parse(text) if isinstance(s, Transclusion)]


def links(text: str) -> list[Link]:
    return [s for s in parse(text) if isinstance(s, Link)]
