# Bridging pdfdrill → textdrill

`textdrill` consumes TiddlyWiki JSON arrays. `pdfdrill` produces them from PDFs.
This is the seam between the two: how to drill a paper with MathPix OCR and hand
the resulting tiddlers to textdrill's concept compiler.

```
paper.pdf ──pdfdrill (MathPix OCR)──▶ Bibkey.tw.json ──textdrill──▶ concept graph
            paragraphs + objects        (paragraph tiddlers +        + spoken.md
            + transclusion syntax         object tiddlers +           + graph.graphml
                                          template tiddlers)
```

---

## 1. Drill the PDF with pdfdrill

```bash
git clone https://github.com/WulfKolbe/pdfdrill && cd pdfdrill
pip install -e .
cp .env.example .env          # then paste MathPix creds into .env (see §Security)
```

pdfdrill reads credentials through `src/pdfdrill/env.py` (real environment
variables override `.env`, which overrides nothing → hard error). It never logs
key values. Drill a paper into transcluded tiddlers:

```bash
pdfdrill drill pdfs/Heim1979.pdf --bibkey Heim1979 --out drill/
```

This emits paragraph tiddlers (tag `paragraph`) whose text carries `{{Title||CODE}}`
transclusions, plus one object tiddler per formula/figure/table/citation, named
`$Bibkey_$type_$serial` (e.g. `Heim1979_FO0001`, `Heim1979_DIA0003`). MathPix
handles the equation OCR; when MathPix is unavailable pdfdrill can fall back to
vision-based equation OCR.

Export the drill result as a single JSON array textdrill can read:

```bash
pdfdrill export drill/ --format tw-json --out Heim1979.tw.json
```

## 2. (Optional) add a spoken template set

textdrill renders four modes out of the box, but the **spoken** surface is only
as good as its templates — and those templates live *in the input data*, so you
control them per-document without touching code. Add tiddlers carrying a `set`
field and an `applies` field listing the codes they cover:

```json
{
  "title": "spoken/formula",
  "set": "spoken",
  "applies": "FO FREF",
  "text": "the equation for $(gloss)$"
}
```

The placeholder mini-language is `$(field)$` (any tiddler field of the target),
`$(n)$` (the serial), `$(gloss)$` (a short natural-language label). See
`examples/heim_demo.tw.json` for a complete five-template spoken set. With no
such tiddlers present, textdrill's built-in `_DEF_SPOKEN` / `_DEF_TYPED`
fallbacks still produce sensible output.

## 3. Compile with textdrill

```bash
cd ../textdrill && pip install -e .
textdrill compile ../pdfdrill/Heim1979.tw.json --out out/
```

Outputs in `out/`:

| file | what |
|---|---|
| `Heim1979.textdrill.tw.json` | original tiddlers + induced `concept` tiddlers, idempotent |
| `Heim1979.graph.json` | the typed knowledge graph (nodes + edges) |
| `Heim1979.graph.graphml` | same graph for Gephi / yEd / Cytoscape |
| `Heim1979.spoken.md` | a presentation script with every object spoken aloud |

Inspect without writing:

```bash
textdrill render ../pdfdrill/Heim1979.tw.json --mode spoken   # read the script
textdrill concepts ../pdfdrill/Heim1979.tw.json               # list induced concepts
textdrill graph ../pdfdrill/Heim1979.tw.json --format graphml
```

## 4. Let textdrill borrow pdfdrill's LLM delegate (optional)

If pdfdrill is importable, `textdrill compile --llm` wires
`pdfdrill.llm_delegate` into the grounded `LLMEngine`, so concept extraction can
use the same sandbox-aware delegation pdfdrill already uses. Without `--llm`, or
without pdfdrill on the path, the stdlib heuristic engine carries the run and no
keys are touched.

---

## Round-trip note

The tiddler identity convention is shared, so the loop is closed: textdrill's
`concept` tiddlers and graph edges use the same `$Bibkey_…` namespace and
blake2b content identity as pdfdrill's objects. You can write the enriched array
back into a TiddlyWiki, drill more PDFs into the same bibkey space, and recompile
— the induced graph grows monotonically across documents that share authors,
citations, or seed terms.

---

## Security

The uploaded `.env` style file holds **live** MathPix / OpenAI / Perplexity /
DeepL keys. Both repos git-ignore `.env` and commit only `.env.example`. Keep it
that way: never commit real keys, and **rotate any key that has touched a chat or
transcript**. See the README's Security section and the top-level reminder in the
final handoff.
