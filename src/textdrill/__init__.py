"""
textdrill — a semantic compiler for TiddlyWiki-transcluded documents.

Reads a TiddlyWiki JSON array whose `paragraph` tiddlers contain transclusion
syntax for non-textual objects, resolves those transclusions through swappable
template sets (including a "spoken presentation" set), and builds a typed
knowledge graph with induced higher-level concepts.

Bootstrapped from WulfKolbe/pdfdrill conventions; stdlib-only core.
"""
from .compiler import Compiler, Result, MODES
from .ingest import load_json_array, classify, Corpus
from .model import (KnowledgeGraph, Node, Edge, NodeType, EdgeType, Tiddler,
                    blake)
from .templates import TemplateRegistry, render_paragraph
from . import emit

__version__ = "0.1.0"

__all__ = ["Compiler", "Result", "MODES", "load_json_array", "classify",
           "Corpus", "KnowledgeGraph", "Node", "Edge", "NodeType", "EdgeType",
           "Tiddler", "blake", "TemplateRegistry", "render_paragraph", "emit"]
