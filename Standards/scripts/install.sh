#!/usr/bin/env bash
#
# install.sh — set up a target repo to use these standards, with the correct topology.
#
# Topology (see README "Deployment & Portability"):
#   <repo>/Standards/        ← the vendored standards docs + tooling (re-pullable; git-ignored)
#   <repo>/.claude/agents/   ← the design/review agents AT THE REPO ROOT (Claude Code resolves them here)
#   <repo>/.talus/           ← suite doctrine overlay (top) + .talus/journal/ working artifacts
#
# Dual-use git (the install sets up the "internal dev" mode):
#   - the vendored /Standards/ is git-ignored (re-pullable, not committed)
#   - .claude/agents + .talus/ (incl. journal) are committed as the team's shared build context
#   For a PUBLIC post, do NOT use git state — run `strip-proprietary.sh --public` to emit a tree with
#   .claude/ and .talus/ removed.
#
# Usage:
#   scripts/install.sh <target-repo-dir> [harness] [--no-hook] [--no-precommit]
#     harness (optional): claude (default; agents used natively) | roo | codex | chatgpt | generic
#       A non-Claude harness is derived immediately via project-agents.py (skills/.roomodes/AGENTS.md).
#   By DEFAULT the installer adds two durability layers (opt out per below):
#     - a per-turn reminder hook (Claude .claude/settings.json or Codex .codex/hooks.json UserPromptSubmit)
#       that re-states the core rule every turn, so it survives compaction.     opt out: --no-hook
#     - a git pre-commit gate that runs the language-detected CI gates and blocks a FAIL.  opt out: --no-precommit
#
#   The installer also writes/extends the repo's root CLAUDE.md (and AGENTS.md for codex) with a directive
#   that points the coding agent at the standards. It is APPEND-ONLY and never overwrites an existing file.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TARGET=""
HARNESS=""
HOOK=1          # per-turn reminder hook: default-ON (opt out with --no-hook)
PRECOMMIT=1     # git pre-commit gate: default-ON (opt out with --no-precommit)
for arg in "$@"; do
  case "$arg" in
    --hook)         HOOK=1 ;;          # explicit on (back-compat; it is the default)
    --no-hook)      HOOK=0 ;;
    --no-precommit) PRECOMMIT=0 ;;
    -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//; s/^#//'; exit 0 ;;
    -*)        echo "Error: unknown option '$arg'." >&2; exit 2 ;;
    *)         if [[ -z "$TARGET" ]]; then TARGET="$arg"; elif [[ -z "$HARNESS" ]]; then HARNESS="$arg"; fi ;;
  esac
done

if [[ -z "$TARGET" ]]; then
  sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//; s/^#//'; exit 0
fi
if [[ ! -d "$TARGET" ]]; then
  echo "Error: target '$TARGET' is not a directory." >&2; exit 1
fi
TARGET="$(cd "$TARGET" && pwd)"
case "$TARGET" in
  "$ROOT"|"$ROOT"/*|"$(dirname "$ROOT")") echo "Error: target must be a separate repo, not the Standards tree itself." >&2; exit 1;;
esac

# append_directive FILE — add the standards directive once, APPEND-ONLY. Never overwrites: if FILE exists
# and already carries the marker, it is left untouched; otherwise the block is appended (>> creates FILE if
# absent). This is the auto-loaded orientation that actually points the coding agent at the standards.
append_directive() {
  local f="$1"
  if [[ -f "$f" ]] && grep -q 'talus-standards' "$f"; then return 0; fi
  { [[ -s "$f" ]] && echo; cat <<'EOF'
<!-- >>> talus-standards (added by install.sh; safe to edit, keep the markers) >>> -->
## Engineering standards

This project follows the **TALUS engineering standards** (vendored in `Standards/`). Before non-trivial code:

- Consult the relevant standard. Start at `Standards/A_TALUS_Coding_Standard.md`; language rules live in `Standards/languages/`. Read its Contents/section map, then the specific section you need; do not load a whole large standard into context.
- For a new component or non-trivial feature, use the design agents (`talus-architect`, then `talus-scribe`; validate contracts with `talus-cartographer`).
- At each phase boundary (not just at the end): run the `talus-gates` skill (the project's CI gates), and run the `talus-auditor` subagent **diff-scoped to that phase's changes**. Do not defer review to the end. Run a whole-repo `talus-auditor` pass before calling the build done. (The auditor also covers any language without a standard yet.)
- Follow the AI Coding Phase Guidelines: plan, do one phase, verify (gates + diff-scoped auditor), then stop for review. Do not one-shot a non-trivial build.
- A quick throwaway can be one-shotted. Say so explicitly when you do.

Resume context for any session: `.talus/journal/STATUS.md`.
<!-- <<< talus-standards <<< -->
EOF
  } >> "$f"
}

# 1) Vendor the standards docs + tooling under <repo>/Standards/ (minus the root-bound dotfolders).
mkdir -p "$TARGET/Standards"
( cd "$ROOT" && tar --exclude='./.git' --exclude='./.claude' --exclude='./.talus' -cf - . ) \
  | ( cd "$TARGET/Standards" && tar -xf - )

# 2) Install the canonical Claude agents + suite doctrine at the repo ROOT (reuses the canonical sync).
#    Other harnesses derive from these via `project-agents.py` (see below).
"$ROOT/scripts/sync-agents.sh" --suite "$TARGET" >/dev/null

# 3) Scaffold the working-context journal if absent (per the AI Coding Phase Guidelines §7).
mkdir -p "$TARGET/.talus/journal"
if [[ ! -f "$TARGET/.talus/journal/STATUS.md" ]]; then
  cat > "$TARGET/.talus/journal/STATUS.md" <<'EOF'
# STATUS — project phase ledger

**The canonical phase ledger** (AI Coding Phase Guidelines §7). Each phase carries its state, what it
delivered, and what verified it; the trailing section is the forward plan. Updated at every phase stop.

## Phases

- [ ] (no phases recorded yet)

## Next

- (describe the next phase: entry · scope in/out · objective · exit · verify)
EOF
fi
if [[ ! -f "$TARGET/.talus/journal/JOURNAL_INDEX.md" ]]; then
  cat > "$TARGET/.talus/journal/JOURNAL_INDEX.md" <<'EOF'
# Journal Index

Rolling "where are we" + links (AI Coding Phase Guidelines §7).

## Where we are (current)

- (one paragraph)

## Artifacts

- Phase ledger: [STATUS.md](STATUS.md)
- Sub-compacts: *(add COMPACTED_<effort>.md per major effort and link here)*
EOF
fi

# 4) Mark the vendored standards as git-ignored (internal-dev mode), idempotently.
GI="$TARGET/.gitignore"
if ! grep -q 'talus-standards (vendored' "$GI" 2>/dev/null; then
  {
    echo ''
    echo '# >>> talus-standards (vendored; re-pullable, not committed) >>>'
    echo '/Standards/'
    echo '# <<< talus-standards <<<'
  } >> "$GI"
fi

# 5) Optionally derive a non-Claude harness's agents now (Claude reads .claude/agents directly).
case "$HARNESS" in
  ""|claude) ;;  # nothing to derive
  roo|codex|chatgpt|generic)
    echo "Deriving '$HARNESS' agents from .claude/agents/ ..."
    python3 "$ROOT/scripts/project-agents.py" "$HARNESS" --out "$TARGET"
    ;;
  *)
    echo "Warning: unknown harness '$HARNESS' (use: claude|roo|codex|chatgpt|generic); skipping." >&2
    ;;
esac

# 6) Write/extend the auto-loaded orientation file so the coding agent is actually DIRECTED to the standards
#    (this is what makes installed standards take effect instead of sitting inert). Append-only.
append_directive "$TARGET/CLAUDE.md"
case "$HARNESS" in
  codex|chatgpt) append_directive "$TARGET/AGENTS.md" ;;  # Codex auto-reads AGENTS.md
esac

# 7) Per-turn reminder hook (default-ON; opt out --no-hook). Re-states the core rule EVERY turn — the salience
#    layer that survives compaction and a full window. Both harnesses expose a UserPromptSubmit hook with the
#    same JSON shape (stdout is injected as context): Claude → .claude/settings.json; Codex → .codex/hooks.json.
if [[ "$HOOK" == "1" ]]; then
  case "$HARNESS" in
    codex|chatgpt) HOOK_FILE="$TARGET/.codex/hooks.json" ;;
    ""|claude)     HOOK_FILE="$TARGET/.claude/settings.json" ;;
    *)             HOOK_FILE="" ;;  # roo/generic: no per-turn hook mechanism — the directive is the layer
  esac
  if [[ -n "$HOOK_FILE" ]]; then
    python3 - "$HOOK_FILE" <<'PY'
import json, os, sys
path = sys.argv[1]
reminder = ("TALUS: follow the standards in Standards/ (read by section, not whole files). Work in small "
            "reviewed phases: at EACH phase boundary run the talus-gates skill and a diff-scoped talus-auditor "
            "on that phase's changes — do not defer review to the end. Use the design agents for non-trivial "
            "work. Do not one-shot.")
cmd = "echo " + json.dumps(reminder)
data = {}
if os.path.exists(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = {}
hooks = data.setdefault("hooks", {})
ups = hooks.setdefault("UserPromptSubmit", [])
present = any("TALUS:" in h.get("command", "") for grp in ups for h in grp.get("hooks", []))
if not present:
    ups.append({"hooks": [{"type": "command", "command": cmd}]})
os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2)
    fh.write("\n")
print("Per-turn reminder hook:", path)
PY
  else
    echo "Note: no per-turn hook mechanism for harness '$HARNESS'; the CLAUDE.md/AGENTS.md directive is the orientation layer." >&2
  fi
fi

# 8) Pre-commit gate (default-ON; opt out --no-precommit). The context-independent backstop: runs the
#    language-detected gates on every commit and blocks on a FAIL, regardless of what the model remembers.
#    Non-destructive — never clobbers an existing pre-commit. Bypass once with `git commit --no-verify`.
if [[ "$PRECOMMIT" == "1" ]]; then
  if [[ -d "$TARGET/.git" ]]; then
    HOOKF="$TARGET/.git/hooks/pre-commit"
    if [[ -e "$HOOKF" ]]; then
      echo "Note: a pre-commit hook already exists; left untouched. Add 'python3 Standards/scripts/run-gates.py --fast .' to it for the TALUS gate." >&2
    else
      mkdir -p "$TARGET/.git/hooks"
      cat > "$HOOKF" <<'HOOK'
#!/usr/bin/env bash
# >>> talus-standards pre-commit gate (added by install.sh; bypass once with: git commit --no-verify) >>>
if [[ -f Standards/scripts/run-gates.py ]]; then
  python3 Standards/scripts/run-gates.py --fast . || {
    echo "talus-gates: a gate FAILED — commit blocked (bypass once: git commit --no-verify)." >&2
    exit 1
  }
fi
# <<< talus-standards <<<
HOOK
      chmod +x "$HOOKF"
      echo "Pre-commit gate installed: $HOOKF"
    fi
  else
    echo "Note: '$TARGET' is not a git repo; skipped the pre-commit gate (--no-precommit to silence)." >&2
  fi
fi

echo "Installed standards into: $TARGET"
echo "  Standards/        vendored docs + tooling (git-ignored)"
echo "  .claude/agents/   design/review agents"
echo "  CLAUDE.md         standards directive for your coding agent (appended, never overwritten)"
echo "  .talus/           journal/ (phase ledger, build records)"
[[ "$HOOK" == "1" ]]      && echo "  per-turn hook     re-states the core rule every turn (--no-hook to skip)"
[[ "$PRECOMMIT" == "1" ]] && echo "  pre-commit gate   runs the CI gates on commit, blocks a FAIL (--no-precommit to skip)"
echo
echo "Restart your coding-agent app so CLAUDE.md and the agents load."
echo "Commit .claude/ and .talus/ (shared build context); the vendored /Standards/ is ignored."
echo "Another harness? From the repo root:  python3 Standards/scripts/project-agents.py roo | codex | generic"
echo "  (codex/chatgpt -> .agents/skills/<agent>/SKILL.md for the OpenAI Codex CLI)"
# The release-machinery hint is only meaningful where that machinery is present (not in a stripped tree).
if [[ -f "$ROOT/scripts/strip-proprietary.sh" ]]; then
  echo "Public post: run  Standards/scripts/strip-proprietary.sh --public <out>  (drops .claude/ + .talus/)."
fi
