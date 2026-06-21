"""
textdrill.templates — data-driven transclusion rendering.

The user's key requirement: the transclusion templates are THEMSELVES in the
input data, and there is more than one set — at minimum the native TiddlyWiki
widget set and a "spoken presentation" set that replaces each non-textual
object with a spoken textual gloss (what a presenter would *say* instead of
showing the figure).

A template tiddler looks like:

    {"title": "$:/tpl/spoken/FO", "tags": "template",
     "set": "spoken", "applies": "FO",
     "text": "the equation $(gloss)$"}

Placeholders in a template body, resolved against the TRANSCLUDED object's
tiddler fields (plus a few computed helpers):

    $(field)$     -> that field of the object  ($(caption)$, $(text)$, ...)
    $(title)$     -> the object's title
    $(n)$         -> the trailing serial number ("12")
    $(gloss)$     -> object's caption|label|text, whichever exists (best gloss)

If the input supplies no template for a (set, code) pair, we fall back to a
built-in default set bootstrapped from pdfdrill's render policies so the
compiler always works out of the box ("boots with nothing, scales with data").
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from .model import Tiddler
from .transclude import Span, Text, Transclusion, Link, parse

_PLACEHOLDER = re.compile(r"\$\(([^)]+)\)\$")

# Built-in fallbacks (bootstrap). Keyed by (set, code) -> python format fn.
# `obj` is a dict of the transcluded object's fields (+ computed n/gloss).
_DEF_SPOKEN: dict[str, Callable[[dict], str]] = {
    "FO":   lambda o: f"the equation {o['gloss']}" if o.get("gloss") else
                      (f"formula {o['n']}" if o["n"] else "a formula"),
    "FREF": lambda o: f"referenced formula number {o['n']}" if o["n"] else "a referenced formula",
    "PIC":  lambda o: f"the figure showing {o['gloss']}" if o.get("gloss") else
                      (f"picture {o['n']}" if o["n"] else "a picture"),
    "DIA":  lambda o: f"the diagram of {o['gloss']}" if o.get("gloss") else
                      (f"diagram {o['n']}" if o["n"] else "a diagram"),
    "TAB":  lambda o: f"the table of {o['gloss']}" if o.get("gloss") else
                      (f"table {o['n']}" if o["n"] else "a table"),
    "FN":   lambda o: f"footnote {o['n']}" if o["n"] else "a footnote",
    "CIT":  lambda o: f"the work by {o['gloss']}" if o.get("gloss") else "a citation",
}
_DEF_TYPED: dict[str, str] = {
    "FO": "FORMULA", "FREF": "FORMULA-REF", "PIC": "PICTURE", "DIA": "DIAGRAM",
    "TAB": "TABLE", "FN": "FOOTNOTE", "CIT": "CITATION",
}


class TemplateRegistry:
    """Holds template sets discovered in the input plus the built-in fallbacks."""

    def __init__(self) -> None:
        # set_name -> code -> template body string
        self._sets: dict[str, dict[str, str]] = {}

    # -- discovery ---------------------------------------------------------- #
    def load(self, tiddlers: list[Tiddler]) -> "TemplateRegistry":
        for t in tiddlers:
            if not t.has_tag("template"):
                continue
            set_name = str(t.get("set", "")).strip()
            code = str(t.get("applies", "")).strip()
            if set_name and code:
                self._sets.setdefault(set_name, {})[code] = t.text
        return self

    def sets(self) -> list[str]:
        return sorted(set(self._sets) | {"spoken", "typed", "tiddlywiki", "plain"})

    # -- field resolution --------------------------------------------------- #
    @staticmethod
    def _object_view(obj: Optional[Tiddler], tr: Transclusion) -> dict:
        view: dict[str, str] = {}
        if obj is not None:
            view.update({k: str(v) for k, v in obj.fields.items()})
            view["title"] = obj.title
            view["text"] = obj.text
            gloss = (obj.get("caption") or obj.get("label")
                     or obj.get("name") or obj.text or "")
            view["gloss"] = " ".join(str(gloss).split())[:140]
        else:
            view["title"] = tr.title
            view.setdefault("gloss", "")
        view["n"] = tr.serial
        return view

    def _apply_body(self, body: str, view: dict) -> str:
        return _PLACEHOLDER.sub(lambda m: str(view.get(m.group(1), "")), body)

    # -- the core: render one transclusion in a given mode ------------------ #
    def render_transclusion(self, tr: Transclusion, obj: Optional[Tiddler],
                            mode: str) -> str:
        view = self._object_view(obj, tr)
        code = tr.code or _infer_code(tr, obj)

        # field transclusion {{Title!!field}} is mode-independent
        if tr.field:
            return str(view.get(tr.field, ""))

        if mode == "tiddlywiki":
            # canonical pass-through (the wiki renders it); or input 'tw' set
            body = self._sets.get("tiddlywiki", {}).get(code) or self._sets.get("tw", {}).get(code)
            if body:
                return self._apply_body(body, view)
            tail = f"||{tr.code}" if tr.code else ""
            return "{{" + tr.title + tail + "}}"

        if mode == "plain":
            return view.get("gloss", "") or view.get("title", "")

        if mode == "typed":
            body = self._sets.get("typed", {}).get(code)
            if body:
                return self._apply_body(body, view)
            label = _DEF_TYPED.get(code, code or "OBJECT")
            g = view.get("gloss", "")
            return f"[{label}: {g}]" if g else (f"[{label} {view['n']}]" if view['n'] else f"[{label}]")

        # default: spoken (the headline feature) ------------------------------
        body = self._sets.get(mode, {}).get(code)
        if body:
            return self._apply_body(body, view)
        fn = _DEF_SPOKEN.get(code)
        return fn(view) if fn else (view.get("gloss") or view.get("title", ""))


def _infer_code(tr: Transclusion, obj: Optional[Tiddler]) -> str:
    """Recover a type code when {{Title}} has no ||CODE (use the title or object)."""
    if obj is not None:
        c = str(obj.get("code", "")).strip()
        if c:
            return c
    # title pattern Bibkey_FO0012 -> FO
    m = re.search(r"_([A-Z]{2,5})\d", tr.title)
    return m.group(1) if m else ""


# --------------------------------------------------------------------------- #
#  render a whole paragraph                                                    #
# --------------------------------------------------------------------------- #
def render_paragraph(text: str, mode: str, reg: TemplateRegistry,
                     resolve: Callable[[str], Optional[Tiddler]]) -> str:
    """Render *text* into one of: tiddlywiki | spoken | typed | plain | <custom set>."""
    out: list[str] = []
    for span in parse(text):
        if isinstance(span, Text):
            out.append(span.s)
        elif isinstance(span, Transclusion):
            out.append(reg.render_transclusion(span, resolve(span.title), mode))
        elif isinstance(span, Link):
            out.append(span.display or span.target)
    # tidy doubled spaces created by gloss substitution
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()
