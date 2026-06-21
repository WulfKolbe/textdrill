"""textdrill test suite — stdlib only, no pytest required (run directly)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from textdrill import Compiler, load_json_array, NodeType, EdgeType
from textdrill.transclude import parse, Text, Transclusion, Link, transclusions
from textdrill.templates import TemplateRegistry, render_paragraph
from textdrill.ingest import classify
from textdrill import emit

EX = Path(__file__).resolve().parent.parent / "examples" / "heim_demo.tw.json"


def _load():
    return load_json_array(EX)


def test_transclusion_parser():
    spans = parse("a {{X_FO0012||FO}} b {{Y!!caption}} c [[Disp|Tgt]] d {{Z}}")
    kinds = [type(s).__name__ for s in spans]
    assert kinds == ["Text", "Transclusion", "Text", "Transclusion", "Text",
                     "Link", "Text", "Transclusion"], kinds
    fo = spans[1]
    assert fo.title == "X_FO0012" and fo.code == "FO" and fo.serial == "12"
    fld = spans[3]
    assert fld.title == "Y" and fld.field == "caption"
    lk = spans[5]
    assert lk.target == "Tgt" and lk.display == "Disp"


def test_classification():
    c = classify(_load())
    assert c.bibkey == "Heim1979"
    assert {p.title for p in c.paragraphs} >= {"Heim1979_p001", "Heim1979_p004"}
    assert any(o.title == "Heim1979_FO0001" for o in c.objects)
    assert len(c.templates) == 5


def test_render_modes_differ():
    tids = _load()
    reg = TemplateRegistry().load(tids)
    by = {t.title: t for t in tids}
    p = by["Heim1979_p001"]
    tw = render_paragraph(p.text, "tiddlywiki", reg, by.get)
    sp = render_paragraph(p.text, "spoken", reg, by.get)
    ty = render_paragraph(p.text, "typed", reg, by.get)
    assert "{{Heim1979_FO0001||FO}}" in tw          # canonical pass-through
    assert "{{" not in sp and "the equation for" in sp  # data-driven spoken set
    assert "[FORMULA:" in ty                          # typed gloss


def test_compile_builds_graph():
    res = Compiler(max_iter=4).compile(_load())
    g = res.graph
    assert len(g.of_type(NodeType.PARAGRAPH)) == 5
    assert len(g.of_type(NodeType.FORMULA)) == 2
    assert len(g.of_type(NodeType.CONCEPT)) >= 1
    # transclusion edges exist and point to objects
    te = [e for e in g.edges if e.type == EdgeType.TRANSCLUDES]
    assert any(e.dst == "Heim1979_FO0002" for e in te)
    # citation wired to paper
    assert any(e.type == EdgeType.CITES and e.dst == "mirzakhani2008" for e in g.edges)
    # reading order present
    assert any(e.type == EdgeType.NEXT for e in g.edges)


def test_idempotent_fixpoint():
    a = Compiler(max_iter=6).compile(_load())
    b = Compiler(max_iter=6).compile(_load())
    assert a.graph.fingerprint() == b.graph.fingerprint()   # deterministic
    assert a.iterations <= 6


def test_write_modes():
    res = Compiler().compile(_load())
    ann = emit.emit_tiddlers(res, "annotate")
    rep = emit.emit_tiddlers(res, "replace")
    sde = emit.emit_tiddlers(res, "sidecar")
    # annotate keeps original text; replace swaps it for spoken
    p_ann = next(t for t in ann if t["title"] == "Heim1979_p001")
    p_rep = next(t for t in rep if t["title"] == "Heim1979_p001")
    assert "{{Heim1979_FO0001||FO}}" in p_ann["text"]
    assert "{{" not in p_rep["text"]
    assert "td.concepts" in p_ann and "tdhash" in p_ann
    # sidecar leaves originals untouched (titles suffixed)
    assert all(t["title"] != "Heim1979_p001" or "textdrill" in t["title"]
               for t in sde if t.get("tags", "").find("paragraph") >= 0)
    # concept tiddlers present in every mode
    assert any(t["title"].startswith("Heim1979_CON") for t in ann)


def test_graph_exports():
    res = Compiler().compile(_load())
    gj = emit.graph_json(res.graph)
    assert gj["nodes"] and gj["edges"] and gj["stats"]
    gml = emit.graph_graphml(res.graph)
    assert gml.startswith("<?xml") and "graphml" in gml


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = []
    for t in tests:
        try:
            t(); print(f"PASS {t.__name__}")
        except AssertionError as e:
            failed.append(t.__name__); print(f"FAIL {t.__name__}: {e}")
        except Exception as e:
            failed.append(t.__name__); print(f"ERROR {t.__name__}: {e!r}")
    print(f"\n{len(tests)-len(failed)}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
