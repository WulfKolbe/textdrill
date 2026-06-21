"""
textdrill.cli — command-line interface.

    textdrill compile   IN.json [--bibkey K] [--mode annotate|replace|sidecar]
                                 [--render spoken|tiddlywiki|typed|plain]
                                 [--out DIR] [--iters N] [--llm]
    textdrill render    IN.json --title T [--mode spoken|...]
    textdrill graph     IN.json [--format json|graphml|stats]
    textdrill concepts  IN.json
    textdrill modes     IN.json          # list available template sets

`--llm` wires the optional LLM engine through pdfdrill.llm_delegate if importable
(keys from .env). Without it the stdlib heuristic engine is used.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .compiler import Compiler, MODES
from .emit import graph_graphml, graph_json, write_all
from .ingest import load_json_array
from .model import EdgeType, NodeType
from .templates import TemplateRegistry, render_paragraph


def _llm_complete():
    """Best-effort: borrow pdfdrill's LLM delegate if it's on the path."""
    try:
        from pdfdrill import llm_delegate  # type: ignore
        return lambda prompt: llm_delegate.complete(prompt)
    except Exception:
        return None


def _compiler(args) -> Compiler:
    llm = _llm_complete() if getattr(args, "llm", False) else None
    return Compiler(llm_complete=llm, max_iter=getattr(args, "iters", 4))


def cmd_compile(args):
    tids = load_json_array(args.infile)
    res = _compiler(args).compile(tids, bibkey=args.bibkey or "")
    outdir = args.out or f"./textdrill_out/{res.context.bibkey}"
    paths = write_all(res, outdir, mode=args.mode, render_mode=args.render)
    print(f"compiled {res.context.bibkey}  ({res.iterations} iteration(s))")
    print("  context:", res.context.context_header().replace("\n", " | "))
    print("  stats:  ", json.dumps(res.graph.stats()))
    for k, v in paths.items():
        print(f"  {k:10s} -> {v}")


def cmd_render(args):
    tids = load_json_array(args.infile)
    reg = TemplateRegistry().load(tids)
    by = {t.title: t for t in tids}
    para = by.get(args.title)
    if not para:
        sys.exit(f"no tiddler titled {args.title!r}")
    print(render_paragraph(para.text, args.mode, reg, by.get))


def cmd_graph(args):
    tids = load_json_array(args.infile)
    res = _compiler(args).compile(tids, bibkey=args.bibkey or "")
    if args.format == "graphml":
        print(graph_graphml(res.graph))
    elif args.format == "stats":
        print(json.dumps(res.graph.stats(), indent=2))
    else:
        print(json.dumps(graph_json(res.graph), indent=2, ensure_ascii=False))


def cmd_concepts(args):
    tids = load_json_array(args.infile)
    res = _compiler(args).compile(tids, bibkey=args.bibkey or "")
    g = res.graph
    for c in sorted(g.of_type(NodeType.CONCEPT),
                    key=lambda n: -n.props.get("weight", 0)):
        about = [e.src for e in g.into(c.id, EdgeType.ABOUT)]
        print(f"\n● {c.label}   [{c.id}]  weight={c.props.get('weight')}")
        print(f"   members : {', '.join(c.props.get('members', []))}")
        print(f"   covers  : {', '.join(sorted(about))}")


def cmd_modes(args):
    tids = load_json_array(args.infile)
    reg = TemplateRegistry().load(tids)
    print("available render modes / template sets:")
    for s in reg.sets():
        print("  -", s)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="textdrill",
                                description="semantic compiler for transcluded TiddlyWiki docs")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compile"); c.set_defaults(fn=cmd_compile)
    c.add_argument("infile"); c.add_argument("--bibkey", default="")
    c.add_argument("--mode", choices=["annotate", "replace", "sidecar"], default="annotate")
    c.add_argument("--render", choices=list(MODES), default="spoken")
    c.add_argument("--out", default=""); c.add_argument("--iters", type=int, default=4)
    c.add_argument("--llm", action="store_true")

    r = sub.add_parser("render"); r.set_defaults(fn=cmd_render)
    r.add_argument("infile"); r.add_argument("--title", required=True)
    r.add_argument("--mode", choices=list(MODES), default="spoken")

    gp = sub.add_parser("graph"); gp.set_defaults(fn=cmd_graph)
    gp.add_argument("infile"); gp.add_argument("--bibkey", default="")
    gp.add_argument("--format", choices=["json", "graphml", "stats"], default="json")
    gp.add_argument("--iters", type=int, default=4); gp.add_argument("--llm", action="store_true")

    cp = sub.add_parser("concepts"); cp.set_defaults(fn=cmd_concepts)
    cp.add_argument("infile"); cp.add_argument("--bibkey", default="")
    cp.add_argument("--iters", type=int, default=4); cp.add_argument("--llm", action="store_true")

    m = sub.add_parser("modes"); m.set_defaults(fn=cmd_modes); m.add_argument("infile")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
