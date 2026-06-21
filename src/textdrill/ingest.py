"""
textdrill.ingest — load a TiddlyWiki JSON array and classify every tiddler.

Classes:
  * paragraph  — tag:paragraph, text + transclusions (the spine of the doc)
  * object     — a transcludable non-textual thing (formula/image/table/...)
  * template   — tag:template, a render-set entry
  * structure  — TOC / abstract / introduction / author-bib (the CONTEXT)
  * other      — anything else (kept, ignored by most phases)

Classification is by tag first, then by title pattern ($Bibkey_FO0012 -> formula),
then by an explicit `code`/`type` field. Each tiddler is content-hashed for
idempotency.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .model import Tiddler, NodeType, CODE_TO_TYPE

_TITLE_CODE = re.compile(r"_([A-Z]{2,5})\d")
_STRUCT_TAGS = {"toc", "abstract", "introduction", "preamble", "bibinfo",
                "author", "frontmatter", "$:/tags/toc"}


@dataclass
class Corpus:
    bibkey: str
    paragraphs: list[Tiddler] = field(default_factory=list)
    objects: list[Tiddler] = field(default_factory=list)
    templates: list[Tiddler] = field(default_factory=list)
    structure: list[Tiddler] = field(default_factory=list)
    other: list[Tiddler] = field(default_factory=list)
    by_title: dict[str, Tiddler] = field(default_factory=dict)

    def resolve(self, title: str) -> Optional[Tiddler]:
        return self.by_title.get(title)

    def object_type(self, t: Tiddler) -> Optional[NodeType]:
        code = str(t.get("code", "")).strip() or _code_from_title(t.title)
        return CODE_TO_TYPE.get(code)


def _code_from_title(title: str) -> str:
    m = _TITLE_CODE.search(title)
    return m.group(1) if m else ""


def _looks_like_object(t: Tiddler) -> bool:
    if str(t.get("code", "")).strip() in CODE_TO_TYPE:
        return True
    return _code_from_title(t.title) in CODE_TO_TYPE


def _is_structure(t: Tiddler) -> bool:
    tags = {x.lower() for x in t.tags}
    if tags & _STRUCT_TAGS:
        return True
    role = str(t.get("role", "")).lower()
    return role in {"toc", "abstract", "introduction", "bibinfo", "author"}


def classify(tiddlers: list[Tiddler], bibkey: str = "") -> Corpus:
    if not bibkey:
        bibkey = _guess_bibkey(tiddlers)
    c = Corpus(bibkey=bibkey)
    for t in tiddlers:
        c.by_title[t.title] = t
        if t.has_tag("template"):
            c.templates.append(t)
        elif t.has_tag("paragraph"):
            c.paragraphs.append(t)
        elif _is_structure(t):
            c.structure.append(t)
        elif _looks_like_object(t):
            c.objects.append(t)
        else:
            c.other.append(t)
    return c


def _guess_bibkey(tiddlers: list[Tiddler]) -> str:
    # most common Bibkey prefix among $Bibkey_TYPE#### titles
    counts: dict[str, int] = {}
    for t in tiddlers:
        m = re.match(r"([A-Za-z][\w-]*?)_[A-Z]{2,5}\d", t.title)
        if m:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    if counts:
        return max(counts, key=counts.get)
    return "doc"


def load_json_array(path: str | Path) -> list[Tiddler]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):                 # a {title: tiddler} map is allowed
        data = list(data.values())
    return [Tiddler.from_obj(o) for o in data]


def load_objs(objs: list[dict]) -> list[Tiddler]:
    return [Tiddler.from_obj(o) for o in objs]
