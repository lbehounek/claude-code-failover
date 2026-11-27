#!/usr/bin/env python3
"""Record hook identity or return verified source context as a JSON object."""

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile


def session_id(value):
    """Return a validated ID string; reject placeholders and colliding sanitization."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value) or value == "unknown":
        raise ValueError("an explicit, valid session ID is required")
    return value


def atomic_json(path, value):
    """Write one owner-only JSON document atomically, preserving concurrent readers."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix="context-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, ensure_ascii=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def record(args):
    """Store identity from one hook payload; allow a not-yet-created transcript."""
    payload = json.load(sys.stdin)
    sid = session_id(payload.get("session_id", ""))
    cwd = payload.get("cwd", "")
    transcript = payload.get("transcript_path", "")
    if not os.path.isabs(cwd) or not os.path.isabs(transcript):
        raise ValueError("hook cwd and transcript_path must be absolute")
    value = {
        "session_id": sid,
        "cwd": os.path.realpath(cwd),
        "transcript_path": os.path.realpath(transcript),
        "hostname": socket.gethostname(),
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    atomic_json(Path(args.state) / "sessions" / sid / "context.json", value)


def verify(args):
    """Print verified context JSON; refuse wrong sessions, directories and escaping paths."""
    sid = session_id(args.session)
    path = Path(args.state) / "sessions" / sid / "context.json"
    with path.open() as stream:
        value = json.load(stream)
    if value.get("session_id") != sid:
        raise ValueError("stored context does not match the requested session")
    cwd = os.path.realpath(args.cwd)
    if value.get("cwd") != cwd or not os.path.isdir(cwd):
        raise ValueError("working directory does not match the source session")
    transcript = Path(value["transcript_path"]).resolve(strict=True)
    root = Path(args.root).resolve(strict=True)
    if root not in transcript.parents or transcript.name != sid + ".jsonl":
        raise ValueError("transcript is outside the source projects root or has the wrong ID")
    if str(transcript) != value["transcript_path"] or not transcript.is_file():
        raise ValueError("transcript path changed or is not a regular file")
    # Open only the verified source file; the prompt itself is captured separately
    # because Claude may not yet have flushed its final JSONL record.
    with transcript.open("rb") as stream:
        value["transcript_bytes"] = os.fstat(stream.fileno()).st_size
    print(json.dumps(value, ensure_ascii=True))


def main():
    """Dispatch record/verify and return a nonzero exit for unusable source context."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--state", required=True)
    parser.add_argument("--session")
    parser.add_argument("--cwd")
    parser.add_argument("--root")
    args = parser.parse_args()
    try:
        (record if args.action == "record" else verify)(args)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print("failover: source context unavailable: " + str(error), file=sys.stderr)
        return 66
    return 0


if __name__ == "__main__":
    sys.exit(main())
