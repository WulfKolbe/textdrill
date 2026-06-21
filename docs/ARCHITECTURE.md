# textdrill architecture

This document describes what each compilation pass does, why it exists, and
which prior art it was bootstrapped from. The guiding stance is the one
`pdfdrill`'s `src/semantic/` already takes: **the graph is primary, the
extractors are sensors**. Engines propose; the graph is the durable artifact;
the compiler is a deterministic assembler that anyone can re-run and get the
same bytes.

---

## The pipeline at a glance

```
tiddlers ─▶ 0 INGEST ─▶ 1 CONTEXT ─▶ 2 PARSE ─▶ 3 RESOLVE ─┐
                                                            │
            ┌───────────────────────────────────────────────┘
            ▼
        4 ENRICH ◀──┐
            │       │  loop until graph.fingerprint() stops changing
        5 INDUCE    │  (concept names fed back into the seed-term set)
            │       │
        6 RECURSE ──┘
            ▼
         Result ─▶ emit (annotate | replace | sidecar; +graph.json/.graphml/.spoken.md)
```

`Compiler.compile(tiddlers, bibkey)` runs phases 0–3 once, then loops 4–6 to a
fixpoint. `MODES = ("tiddlywiki", "spoken", "typed", "plain")` are rendered for
every paragraph in phase 3 so downstream consumers can pick a surface without
recompiling.

---

## Phase 0 — INGEST  (`ingest.py`)

`classify()` sorts the raw tiddler list into a `Corpus`: **paragraphs** (tag
`paragraph`), **objects** (formulas/images/diagrams/tables/footnotes/citations,
recognised by tag → title pattern → field), **templates** (tiddlers in a render
`set`), **structure** (TOC / abstract / intro / bibinfo), and **other**.
`_guess_bibkey` recovers the `$Bibkey` prefix from `$Bibkey_$type_$serial`
names when one isn't passed in. This is the same naming identity convention used
across the pdfdrill ecosystem (blake2b content hashing lives in `model.blake`).

Nothing here is lossy — every input tiddler is retained and addressable. The
classifier only decides *which pass will look at it first*.

## Phase 1 — CONTEXT  (`context.py`)

> *Context is everything.* Document structure is a semantic roadmap.

`build_context()` reads the structure tiddlers and produces a `DocContext`:
`reading_order`, `sections` + `section_of` (so any object knows its home
section), `seed_terms` harvested from TOC/abstract/title, `authors` and a coarse
`domain` (physics / math / cs) chosen by lexical vote over `_DOMAIN_LEX`. The
`context_header()` it produces is exactly the grounding preamble an LLM engine
gets in phase 4 — TOC, abstract, author, domain — so extraction decisions are
made *with the roadmap in hand* rather than per-sentence in a vacuum.

This is the cheap, deterministic analogue of what STORM (Stanford OVAL) does
expensively with perspective-guided question generation: establish the
document's conceptual frame before writing anything into it.

## Phase 2 — PARSE  (`transclude.py`)

Each paragraph's text is parsed into an AST of `Text` / `Transclusion(title,
code, field, serial)` / `Link(target, display)` nodes. Transclusion syntax is
`{{Title||CODE}}` with codes `FO FREF PIC DIA TAB FN CIT` (formula, formula-ref,
picture, diagram, table, footnote, citation) — the same surface `pdfdrill`'s
`docops/transclusion_render.py` emits. Parsing is pure and regex-driven; no
graph mutation happens here.

## Phase 3 — RESOLVE  (`compiler._resolve`, `templates.py`)

The structural spine of the graph is laid down here:

- Every paragraph becomes a `paragraph` node; `part_of` edges link it to its
  section, `next` edges chain reading order.
- Every transclusion target becomes (or finds) a typed object node
  (`CODE_TO_TYPE`), with a `transcludes` edge from paragraph → object. `FREF`
  and `CIT` additionally draw `references` / `cites` edges.
- Each paragraph is rendered in **all four modes**. `tiddlywiki` passes
  `{{…||FO}}` through untouched; `typed` yields `[FORMULA: …]` glosses;
  `spoken` substitutes the words a presenter would say; `plain` strips to bare
  text.

The render templates are **data-driven**: `TemplateRegistry` loads any tiddler
carrying a `set` field (e.g. `spoken`) and an `applies` field (which codes it
covers), and interprets a tiny placeholder language — `$(field)$`, `$(n)$`,
`$(gloss)$`. Built-in `_DEF_SPOKEN` / `_DEF_TYPED` fallbacks mean the compiler
works with **zero** authored templates, but the moment the input data contains a
template set, that set wins. This is the key generalisation over pdfdrill's two
fixed policies (`detranscluded`, `typed_gloss`): the template vocabulary is part
of the corpus, not the code.

## Phase 4 — ENRICH  (`enrich.py`)

Engines implement a single `Engine` Protocol and propose `(term, weight)` spans
per paragraph. Three ship:

- **HeuristicEngine** — stdlib only. Noun-phrase-ish spans with `_is_noise`
  filtering: drops bare identifiers (`_IDENTIFIER`) and gerund/verb-capital
  false positives (`_VERB_CAP`).
- **SpacyEngine** — lights up if spaCy is importable; noun chunks + entities.
- **LLMEngine** — grounded with the phase-1 `context_header()`; the `complete()`
  callable is injectable, so it borrows `pdfdrill.llm_delegate` when present and
  is otherwise inert. It is never required and reads no keys on its own.

`run_engines()` fuses proposals by lowercased term so the heuristic floor is
always present and better engines only sharpen it. This is the WikiChat lesson
from OVAL applied locally: ground every generative step in retrieved
document context to keep it from hallucinating terms the paper never used.

## Phase 5 — INDUCE  (`concepts.py`)

`induce()` builds a term co-occurrence graph over paragraphs and runs
deterministic `_label_propagation` to find communities; each community becomes a
`concept` node named after its highest-weight members, with `about` edges to the
paragraphs that evidence it. `subsumption()` adds `subsumes` edges where one
concept's members are a superset of another's, giving a shallow hierarchy.

This is the GraphRAG move — community detection over an entity graph, then
summarise each community into a higher-level node — but kept deterministic and
dependency-free so the same input always yields the same concept set.

## Phase 6 — RECURSE  (`compiler.compile` loop)

> *Bootstrap first, then close the loop.*

After enrich+induce, the induced concept names are folded back into
`ctx.seed_terms` and the enrich→induce passes run again. The loop halts when
`graph.fingerprint()` (a blake2b over the sorted node/edge set) stops changing —
a true fixpoint, not a fixed iteration count. On the demo corpus this settles in
3 iterations. New concepts can surface terms that were below threshold on the
first pass; the fingerprint guarantees termination and reproducibility.

---

## Emission  (`emit.py`)

Three idempotent write modes, keyed by a per-tiddler `tdhash` so re-running never
duplicates: **annotate** (add fields to existing tiddlers), **replace** (rewrite
text to a chosen mode), **sidecar** (emit new `concept`/graph tiddlers alongside
the originals). `write_all()` produces `{bib}.textdrill.tw.json`,
`{bib}.graph.json`, `{bib}.graph.graphml`, and `{bib}.spoken.md` (a
ready-to-read presentation script).

---

## Research lineage

- **Stanford OVAL (Monica S. Lam)** — STORM (frame-the-topic-before-writing →
  our phase 1), WikiChat (ground generation in retrieved context → our LLM
  engine preamble), SUQL/SPAGHETTI/SPINACH (query over mixed structured +
  unstructured knowledge → the typed-graph-over-prose target).
- **GraphRAG** — entity graph → community detection → community summaries →
  higher-level nodes (our phases 5–6).
- **AMR / amrlib** — sentence-level predicate-argument structure; the optional
  hook where deeper relation extraction can replace the heuristic co-occurrence
  signal.
- **Connected Papers** — the *shape* of the target: a navigable similarity/
  citation neighbourhood rather than a flat list. textdrill induces that shape
  from a single document's internal structure instead of a citation corpus.
- **pdfdrill `src/semantic/`** — graph-primary design, deterministic
  validator-style compiler, identity resolution, `$Bibkey_$type_$serial`
  naming, blake2b content identity.
