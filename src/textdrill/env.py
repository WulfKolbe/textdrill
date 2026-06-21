"""
textdrill.env — minimal .env loader (stdlib only), same contract as pdfdrill:

    real environment  >  .env file  >  (nothing)

Keys live ONLY in a git-ignored `.env`; `.env.example` documents the names. This
module never prints a key. textdrill's core runs with no keys at all; keys are
needed only for the optional LLM engine and for pdfdrill/MathPix PDF ingestion.
"""
from __future__ import annotations

import os
from pathlib import Path

_loaded = False


def _candidates() -> list[Path]:
    out = []
    explicit = os.environ.get("TEXTDRILL_ENV") or os.environ.get("PDFDRILL_ENV")
    if explicit:
        out.append(Path(explicit))
    out.append(Path(__file__).resolve().parents[2] / ".env")
    out.append(Path.cwd() / ".env")
    return out


def _load_once() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for path in _candidates():
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            os.environ.setdefault(k, v)   # real env wins
        break


def get(name: str, default: str | None = None) -> str | None:
    _load_once()
    return os.environ.get(name, default)


def require(name: str) -> str:
    val = get(name)
    if not val:
        raise RuntimeError(
            f"{name} not set. Put it in a git-ignored .env (see .env.example) "
            f"or export it. textdrill never reads keys from anywhere else.")
    return val
