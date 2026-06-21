#!/usr/bin/env bash
# resume.sh — resume the Claude Code session for the TEXTDRILL project.
#
# ── WHERE THE HISTORY WENT (this is what "the history is gone" was about) ──────
# The conversation that actually BUILT this project was launched from the wrong
# directory: /home/wkolbe/TESTDRILL  (a typo — TESTDRILL, not TEXTDRILL).
# So Claude Code filed that history under the *sibling* project folder:
#
#     ~/.claude/projects/-home-wkolbe-TESTDRILL/
#         c79d0c49-2ba9-4dde-a715-bcd7d492bb7e.jsonl   (129 msgs, ~754 KB — the real work)
#
# The session living in THIS folder (-home-wkolbe-TEXTDRILL) is a fresh one,
#     e43afa66-7d68-4dec-8c06-f49e2a42a62e
# carrying only a dangling resume pointer (leafUuid 607f3d2c…) that resolves to
# nothing here — which is why this folder looked empty of history.
#
# Nothing was deleted. To get the full context back, resume the TESTDRILL
# session (default below). To continue the thread started in this folder,
# pass:  ./resume.sh here
#
# ── OPTIONS CHOSEN (captured from the session transcripts) ────────────────────
#   model            : claude-opus-4-8        (Opus 4.8, 1M context)
#   permission mode  : bypassPermissions  ->  --dangerously-skip-permissions
#   mode             : normal
#   Claude Code ver  : 2.1.185
# ──────────────────────────────────────────────────────────────────────────────
set -euo pipefail

# Session ids
FULL_HISTORY_SESSION="c79d0c49-2ba9-4dde-a715-bcd7d492bb7e"   # the real work (cwd was ~/TESTDRILL)
THIS_FOLDER_SESSION="e43afa66-7d68-4dec-8c06-f49e2a42a62e"    # fresh session started in ~/TEXTDRILL

# Set the terminal window/tab title to the repo name.
printf '\033]0;TEXTDRILL\007'

# The options chosen, applied to every resume below.
OPTS=(--model claude-opus-4-8 --dangerously-skip-permissions)

case "${1:-full}" in
  here)   # continue the session created in this folder
    cd /home/wkolbe/TEXTDRILL
    exec claude --resume "$THIS_FOLDER_SESSION" "${OPTS[@]}" ;;
  full|*) # resume the full-history session (run from the dir where it lives)
    cd /home/wkolbe/TESTDRILL
    exec claude --resume "$FULL_HISTORY_SESSION" "${OPTS[@]}" ;;
esac

# One-liner equivalent (full history):
#   cd /home/wkolbe/TESTDRILL && claude --resume c79d0c49-2ba9-4dde-a715-bcd7d492bb7e --model claude-opus-4-8 --dangerously-skip-permissions
