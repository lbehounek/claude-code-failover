# Safe local handoff

The approved change fixes four reproduced upstream defects: surviving child
processes after timeout, truncated requests, heuristic session selection, and
missing staged changes in the result. It also carries the source session ID,
canonical transcript path and working directory into every handoff.

The manual skill passes Claude's `${CLAUDE_SESSION_ID}` substitution explicitly.
Hooks atomically record identity; a handoff fails before launching a command
when that identity or its readable transcript cannot be verified. The complete
latest request is separate from the bounded recent-message digest. The brief
instructs the successor to read the transcript in chunks, including records
before compaction, and to report unavailable context.

A Python standard-library supervisor creates a separate POSIX process group
and cleans it on timeout, interruption and normal leader exit. The result is
deliverable only once no live group members remain. This manages ordinary
CLI children; it is not a containment sandbox for programs that deliberately
escape with setsid. The configured fallback keeps its own sandbox and account.

Git snapshots include working-tree content and index metadata for dirty paths,
with NUL-safe path parsing. Both directions are compared to catch staging,
deletion and dirty-to-clean transitions. Protected credential paths are never
opened by the snapshotter; their metadata is reported without content hashes.

Tests cover the original hook flow and the four reproduced failures, explicit
identity/mismatches, missing or escaping transcripts, full long requests,
normal-exit orphan cleanup, interruption and unusual Git filenames.

Installation uses a distinct local marketplace and a tested clean commit.
The installed cache is verified against its source. Upstream updates are
reviewed and tested before explicitly replacing that installed version.
