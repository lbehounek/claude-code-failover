#!/usr/bin/env python3
"""Run a fallback in a separate POSIX group and confirm cleanup before returning."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def group_alive(group):
    """Return whether a group has live members; zombies cannot keep writing files."""
    result = subprocess.run(
        ["ps", "-axo", "pgid=,stat="], check=True, stdout=subprocess.PIPE, text=True
    )
    for line in result.stdout.splitlines():
        columns = line.split()
        if len(columns) >= 2 and columns[0] == str(group) and not columns[1].startswith("Z"):
            return True
    return False


def signal_group(group, number):
    """Signal the complete child group; an already-exited group needs no action."""
    try:
        os.killpg(group, number)
    except ProcessLookupError:
        pass


def cleanup(child):
    """Terminate remaining children and return confirmed cleanup, including normal exit."""
    signal_group(child.pid, signal.SIGTERM)
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        child.poll()
        if not group_alive(child.pid):
            return True
        time.sleep(0.05)
    # Do not cancel this escalation just because the group leader has exited.
    signal_group(child.pid, signal.SIGKILL)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        child.poll()
        if not group_alive(child.pid):
            return True
        time.sleep(0.05)
    return False


def main():
    """Return the agent exit status, 124 on timeout, or 75 if cleanup is unconfirmed."""
    limit, status_path, command = int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    interrupted = []

    def interrupted_by(number, _frame):
        """Record a termination request; defer exit until the whole group is stopped."""
        interrupted.append(number)

    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, interrupted_by)
    child = None
    contained = True
    rc = 75
    try:
        child = subprocess.Popen(["bash", "-c", command], start_new_session=True)
        deadline = time.monotonic() + limit
        while child.poll() is None and not interrupted and time.monotonic() < deadline:
            time.sleep(0.05)
        if interrupted:
            rc = 128 + interrupted[0]
        elif child.poll() is None:
            rc = 124
        else:
            rc = child.returncode if child.returncode >= 0 else 128 - child.returncode
    except OSError as error:
        print("failover: could not run agent: " + str(error), file=sys.stderr)
    finally:
        if child is not None:
            try:
                contained = cleanup(child)
            except (OSError, subprocess.SubprocessError) as error:
                contained = False
                print("failover: could not verify process cleanup: " + str(error), file=sys.stderr)
        # A caller may publish or wake only after this explicit confirmation.
        status_path.write_text(json.dumps({"contained": contained, "exit_code": rc}) + "\n")
    if not contained:
        print("failover: cleanup unconfirmed; do not resume editing this directory", file=sys.stderr)
        return 75
    return rc


if __name__ == "__main__":
    sys.exit(main())
