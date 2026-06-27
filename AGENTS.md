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
