---
name: maintain-failover
description: Maintain this repository's reviewed Claude Code failover installation, verify its cached runtime, or evaluate an upstream update.
---

# Maintain the local failover installation

Read `docs/safe-handoff.md` for the safety contract and `docs/verification.md`
for the initial tests and configuration. The plugin itself exposes
`skills/handoff/SKILL.md`, `skills/setup/SKILL.md` and `skills/selftest/SKILL.md`;
keep their entry points consistent when behavior changes.

- Work on a feature branch. Fetch upstream for an update and inspect the actual
  diff; do not replace the local fork with upstream HEAD or enable auto-updates.
- Preserve explicit `session_id`, canonical `transcript_path` and `cwd`. Missing
  or mismatching context must prevent fallback launch. Never infer identity from
  similar task text, modification time or a global transcript search.
- Preserve the complete latest request separately from the bounded digest;
  transcript writes can lag. Source JSONL and logs stay outside Git.
- Test both process-group cleanup and no late writes, including timeout,
  normal shell exit and interruption. A failed cleanup must prevent auto-wake.
- Run both suites listed in `CLAUDE.md`, `bash -n scripts/*.sh tests/test.sh`
  and `claude plugin validate .`. Use synthetic fixture data. The real CLI
  selftest is `bash scripts/selftest.sh --force`; it uses a localhost mock and
  a stub fallback, so it does not need a paid provider call.
- Install only the reviewed clean commit. The local install is
  `claude plugin install failover --marketplace "$PWD" --scope user --json`.
  For an existing installation, use an explicit versioned update after approval
  covered by the current task; preserve the user's configuration and sandbox.
- Obtain the installed path from `claude plugin list --json`. Compare the
  manifest, hooks, scripts and plugin skills by SHA-256 with the reviewed
  source; record commit/path/hashes in `~/.claude/failover/installation.json`.
  Do not change that receipt to a documentation-only commit and imply the
  installed runtime was rebuilt.
- Verify the installed cache with its own `scripts/selftest.sh --force`.
  Report what was tested separately from interactive provider-outage behavior.

Initial installation: `failover@lukas-failover`, runtime 0.3.0 at `60c76c8`,
fallback `codex exec --sandbox workspace-write -`, automatic availability-error
handoff. No other provider or account is implicitly authorized by this skill.
