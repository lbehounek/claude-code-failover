# Verification of local version 0.3.0

This version is based on upstream `78c4eaa3e30bdf9f50a284ebed5066f4636c480d`.
The approved implementation is on local branch `fix/safe-context-handoff`.

## Completed checks

- Shell hook suite: 53 passed, 0 failed. The local mock API needs permission
  to bind a localhost socket; no provider is contacted by this suite.
- Python behavioral regressions: 17 passed. These cover all four original
  findings plus source metadata validation, long Unicode text, symlink ancestors,
  process cancellation/background workers and visible automatic failures.
- Shell syntax, Python compilation, Git whitespace and plugin manifest validation passed.
- Independent security and code re-reviews approved the resulting implementation.
  Review-discovered ancestor symlink reading, hidden preflight failure and fresh
  state wake-file initialization were fixed and independently rechecked.
- Real Claude Code 2.1.332 selftest against a local mock API passed, plugin 0.3.0.
- A real Codex handoff succeeded in a synthetic isolated repository. It recovered
  a random proof value present only in the source JSONL, then wrote the exact
  expected value into `handover-proof.txt`. Handoff exit 0. No real conversation
  or sensitive project data was used. Artifact: `/tmp/failover-codex-smoke-xeu8mqye/smoke-result.json`.

## Initial local configuration

The selected fallback is `codex exec --sandbox workspace-write -`. Automatic
handoff and wake are enabled for `rate_limit`, `overloaded` and `server_error`.
Refusal nudges are disabled. Existing Claude model-recovery settings are
preserved. The private configuration lives in `~/.claude/failover.json`.

The marketplace is `lukas-failover`, sourced from this reviewed local checkout.
It is distinct from upstream and has automatic updates disabled. Installation
records the tested commit and verifies the installed runtime files by SHA-256.
No push, public release or pull request is part of this local activation.

## Limits

macOS runtime and an actual interactive asyncRewake after a provider outage
have not been exercised here. Headless hook delivery, a real local-mock Claude
failure and real Codex transcript reading have been checked separately.
POSIX group cleanup does not contain programs deliberately escaping their group.
The prompt's request to read a large transcript is not proof that every future
successor reads and retains every record. Missing context must be reported.
