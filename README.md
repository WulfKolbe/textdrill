# textdrill

**A semantic compiler for TiddlyWiki‑transcluded documents.**

`textdrill` reads a TiddlyWiki JSON array in which `paragraph` tiddlers carry
**transclusion syntax** for every non‑textual object (formulas, diagrams,
tables, citations…), resolves those transclusions through **swappable template
sets** — including a *spoken‑presentation* set that replaces each object with the
words a presenter would say — and compiles the whole thing into a **typed
knowledge graph with induced higher‑level concepts**.

It is the transclusion front‑end and concept‑induction back‑end that sits on top
of [`pdfdrill`](https://github.com/WulfKolbe/pdfdrill): `pdfdrill` turns a PDF
into transcluded paragraph/object tiddlers (MathPix OCR for the math);
`textdrill` turns those tiddlers into a navigable concept graph.

```
PDF ──pdfdrill(MathPix)──▶ TiddlyWiki JSON ──textdrill──▶ concept graph
                          (paragraphs + objects        (+ spoken script,
                           + templates)                 GraphML, tiddlers)
```

The core is **stdlib‑only** — it boots and runs with zero dependencies. spaCy,
amrlib and an LLM engine light up automatically when present (bootstrap first,
scale later). **No API keys are read by anything except the optional engines**,
and keys live only in a git‑ignored `.env`.

---

## Quick start

```bash
pip install -e .                       # or: just put src/ on PYTHONPATH
textdrill compile examples/heim_demo.tw.json --out out/
```

This prints the document context roadmap and graph statistics and writes four
artifacts to `out/`:

| file | what |
|------|------|
| `Heim1979.textdrill.tw.json` | enhanced paragraph tiddlers + new `_CON####` concept tiddlers |
| `Heim1979.graph.json` | the full typed graph (nodes + edges + stats) |
| `Heim1979.graph.graphml` | same graph for Gephi / yEd |
| `Heim1979.spoken.md` | the whole document rendered as a spoken script, in reading order |

Other commands:

```bash
textdrill render   examples/heim_demo.tw.json --title Heim1979_p001 --mode spoken
textdrill concepts examples/heim_demo.tw.json
textdrill graph    examples/heim_demo.tw.json --format graphml > g.graphml
textdrill modes    examples/heim_demo.tw.json      # list template sets in the input
```

---

## Input format

A JSON array of tiddlers (the TiddlyWiki "tiddlers" export). Five roles are
recognised, by tag → title pattern → field:

* **paragraph** — `tags: paragraph`; `text` is prose + transclusions. The spine.
* **object** — a transcludable thing. Recognised by a `code` field or a
  `…_FO0012`‑style title. Codes: `FO` formula, `FREF` formula‑reference,
  `PIC` picture, `DIA` diagram, `TAB` table, `FN` footnote, `CIT` citation.
* **template** — `tags: template`, with `set` and `applies` fields (see below).
* **structure** — `tags`/`role` of `toc | abstract | introduction | bibinfo |
  author`. This is the **context roadmap**.
* everything else is kept and ignored.

### Transclusion syntax (a subset of real TiddlyWiki)

```
{{Title}}             transclude an object (type inferred from its title/field)
{{Title||CODE}}       transclude through template CODE        → e.g. {{Heim1979_FO0002||FO}}
{{Title!!field}}      transclude one field                    → e.g. {{Heim1979_FO0002!!caption}}
[[Target]]            a reference link                        → becomes a `references` edge
[[Display|Target]]    a reference link with display text
```

### Template sets are data — they live in the input

The headline requirement: the templates that turn a transclusion into text are
**not hard‑coded**; they are tiddlers in the input, grouped into named *sets*.
A "spoken" set entry:

```json
{ "title": "$:/tpl/spoken/FO", "tags": "template",
  "set": "spoken", "applies": "FO",
  "text": "the equation for $(gloss)$" }
```

Placeholders resolve against the **transcluded object's** fields:
`$(caption)$`, `$(latex)$`, `$(authors)$`, `$(title)$`, plus computed
`$(n)$` (the serial number) and `$(gloss)$` (best caption/label/text).

Render **modes**: `tiddlywiki` (canonical pass‑through, or an input `tw`/
`tiddlywiki` set), `spoken` (your spoken set, falling back to a built‑in
natural‑language gloss), `typed` (`[FORMULA: …]` for LLM prompts), `plain`
(bare caption). Any custom set name in the input becomes a selectable mode.

---

## What it produces

A `KnowledgeGraph` of typed nodes — `paragraph, section, formula, image,
diagram, table, footnote, citation, paper, author, concept` — and typed edges —
`transcludes, references, part_of, next, about, subsumes, authored_by, cites,
derived_from`. Concept nodes are **induced**, not given: terms that co‑occur
across paragraphs form communities (label propagation), and each community
becomes a higher‑level concept linked `about` to the elements it covers, with a
cheap `subsumes` hierarchy. This is the connectedpapers‑style structure — a
graph you can walk from a concept down to the exact paragraph and equation that
ground it.

Three idempotent write modes (`--mode`): `annotate` (add fields + concept
tiddlers, keep originals), `replace` (swap paragraph text for the chosen render
mode — build a talk script), `sidecar` (originals untouched, everything in a
separate array). Idempotency is by `blake2b` content hash in a `tdhash` field —
re‑running on unchanged input is a no‑op.

---

## Design principles (and where each lives)

* **Bootstrapping** — the transclusion vocabulary, render‑policy idea,
  `$Bibkey_$type_$serial` naming and the graph‑primary stance are lifted from
  `pdfdrill`'s own `semantic/` package and `docops/transclusion_render.py`, then
  generalised. The built‑in fallback template set means it works before you
  author a single template.
* **Recursion / self‑reinforcement** — `compiler.py` loops enrich→induce, feeds
  the induced concept names back into the context seeds, and stops at a graph
  **fixpoint** (fingerprint stable). Deterministic, so the fixpoint is real.
* **Context is everything** — `context.py` reads TOC/abstract/author *first* and
  builds a `DocContext` (reading order, sections, seed terms, domain) that
  conditions enrichment and concept induction.
* **PDF ingestion via pdfdrill/MathPix** — see `docs/PDFDRILL_BRIDGE.md`.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the phase‑by‑phase pass
structure and the research lineage (Stanford OVAL: STORM, WikiChat, SUQL;
GraphRAG community summarisation; AMR).

---

## Tests

```bash
python tests/test_textdrill.py        # stdlib, no pytest needed
```

## Security

`textdrill` never reads API keys except in the optional LLM engine, and only
from a **git‑ignored `.env`** (see `.env.example`). Never paste live keys into a
chat, an issue, or a commit. If a key has ever been pasted somewhere logged,
rotate it.
