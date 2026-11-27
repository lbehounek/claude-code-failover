---
name: handoff
description: Hand one piece of work to the fallback agent configured for the failover plugin and report what it did. Runs only when the user invokes it.
disable-model-invocation: true
argument-hint: <task to hand off>
---

# Hand off to the fallback agent

The user wants this piece of work done by their configured fallback agent instead of in this session:

$ARGUMENTS

## Steps

1. If the text above is empty, ask the user what to hand off and stop.
2. Run the handoff from the project's working directory, passing the user's text verbatim as the task. The session ID below is substituted by Claude Code when loading this local skill. Pass it explicitly; never guess an ID from prompt text, another session, a filename glob or modification times. If the placeholder is not expanded, stop and report the unavailable identity. The script verifies the stored transcript path and cwd for this exact session before launching the agent.

   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/handoff.sh" --session '${CLAUDE_SESSION_ID}' --cwd "$PWD" <<'FAILOVER_TASK'
   <the user's text, verbatim>
   FAILOVER_TASK
   ```

   Agent runs can take several minutes, so start the command in the background and wait for it to finish.
3. Report what the script printed: the exit code, the files it changed, and the end of the agent's output. If the exit code is non-zero, say so and point to the log directory; do not retry on your own. Exit code 78 means no handoff command is configured: tell the user to run `/failover:setup`.
4. Check the result against the current files and the user's requirements before continuing. A successful process exit alone does not establish that the task is complete.
5. Carry on with whatever part of the user's task is still open in this session.
