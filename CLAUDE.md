# Maintained failover fork

User approval, 2026-11-27: „session id, transcript path, cwd předávej,
nálezy oprav, a zkusme tedy začít používat“.

This repository maintains the reviewed Claude Code → Codex handoff. Preserve
explicit hook-recorded identity, complete requests and confirmed group cleanup.
The installed runtime version is 0.3.0 from commit `60c76c8`; later documentation
commits do not change that installed runtime.

## Index

- [Maintenance skill](.claude/skills/maintain-failover/SKILL.md): use for installation,
  updates, regression verification and installed-cache integrity checks.
- [Safety contract](docs/safe-handoff.md): guarantees, failure behavior and limits.
- [Verification](docs/verification.md): reviewed behavior, tests and initial activation.
- [Plugin handoff skill](skills/handoff/SKILL.md): explicit session identity.
- [Plugin setup skill](skills/setup/SKILL.md): runtime configuration.

Run `bash tests/test.sh` and `python3 -m unittest discover -s tests -p 'test_*.py'`
after code changes. The shell suite requires a localhost socket; a sandbox
socket denial is an environment failure. All fixture data must remain synthetic.

The local marketplace is `lukas-failover`. It must not silently track upstream.
The installed commit and runtime hashes live in `~/.claude/failover/installation.json`.
