#!/usr/bin/env bash
# bootstrap.sh — set up textdrill, run the test suite, and compile the demo.
# stdlib-only core: this works with nothing but Python 3.10+ installed.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "==> Python: $($PY --version)"

# 1. Tests run directly off the source tree — no install needed.
echo "==> Running test suite (stdlib only)"
PYTHONPATH=src "$PY" tests/test_textdrill.py

# 2. Compile the bootstrap corpus (Heim mass-formula demo).
echo "==> Compiling demo corpus"
PYTHONPATH=src "$PY" -m textdrill.cli compile examples/heim_demo.tw.json --out out/

echo
echo "==> Demo outputs in ./out/"
ls -1 out/ 2>/dev/null || true

cat <<'EOF'

Next, optionally:
  pip install -e .                 # exposes the `textdrill` command + nlp/amr extras
  textdrill render examples/heim_demo.tw.json --mode spoken
  textdrill concepts examples/heim_demo.tw.json

To drill real PDFs into input tiddlers, see docs/PDFDRILL_BRIDGE.md.
Before pushing anywhere public: keep .env git-ignored and ROTATE any key
that has touched a chat/transcript.
EOF
