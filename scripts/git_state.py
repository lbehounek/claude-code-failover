#!/usr/bin/env python3
"""Capture dirty worktree/index state and render changes between two JSON snapshots."""

import hashlib
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import sys


def git(*arguments):
    """Return raw Git stdout; use NUL-separated formats to preserve unusual paths."""
    return subprocess.run(["git", *arguments], check=True, stdout=subprocess.PIPE).stdout


def work_state(path):
    """Return confined worktree state, opening every ancestor without following links."""
    descriptor = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        # O_NOFOLLOW on the leaf alone is insufficient: a tracked directory may
        # have been replaced by a link to another tree between two snapshots.
        for part in path.parts[:-1]:
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            except OSError as error:
                if error.errno in (errno.ELOOP, errno.ENOTDIR):
                    return {"kind": "blocked-ancestor"}
                if error.errno == errno.ENOENT:
                    return {"kind": "missing"}
                raise
            os.close(descriptor)
            descriptor = child
        return leaf_state(path, descriptor)
    finally:
        os.close(descriptor)


def leaf_state(path, parent):
    """Return a leaf's state relative to an opened parent; never follow its symlink."""
    try:
        metadata = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return {"kind": "missing"}
    mode = stat.S_IMODE(metadata.st_mode)
    # Follow neither credential paths nor symlink targets: Git may track a link
    # pointing outside the checkout, and snapshotting must not read its target.
    protected = {".env", ".envrc", ".secrets", ".vault", "credentials.json", "secrets", "MEMORY.md"}
    if any(part in protected or part.startswith(".env.") for part in path.parts):
        return {"kind": "protected", "mode": mode, "size": metadata.st_size, "mtime": metadata.st_mtime_ns}
    if stat.S_ISLNK(metadata.st_mode):
        return {"kind": "symlink", "target": os.readlink(path.name, dir_fd=parent)}
    if not stat.S_ISREG(metadata.st_mode):
        return {"kind": "other", "mode": mode}
    digest = hashlib.sha256()
    descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise OSError("snapshot path changed while being opened")
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"kind": "file", "mode": mode, "sha256": digest.hexdigest()}


def snapshot():
    """Return dirty-path state including index entries; clean paths are represented by absence."""
    check = subprocess.run(["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if check.returncode:
        return {"repository": None, "head": "", "files": {}}
    root = Path(os.fsdecode(check.stdout).rstrip("\n"))
    os.chdir(root)
    fields = iter(git("status", "--porcelain=v1", "-z", "--untracked-files=all").split(b"\0"))
    paths = {}
    for field in fields:
        if not field:
            continue
        status_text = field[:2].decode("ascii")
        paths[os.fsdecode(field[3:])] = status_text
        if "R" in status_text or "C" in status_text:
            paths[os.fsdecode(next(fields))] = "rename-source"
    index = {}
    for entry in git("ls-files", "--stage", "-z").split(b"\0"):
        if entry:
            value, path = entry.split(b"\t", 1)
            index.setdefault(os.fsdecode(path), []).append(value.decode("ascii"))
    head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return {"repository": str(root), "head": head.stdout.decode("ascii").strip(), "files": {
        name: {"status": state, "index": index.get(name, []), "worktree": work_state(Path(name))}
        for name, state in paths.items()
    }}


def main():
    """Print a snapshot JSON or a Markdown list of changed paths; fail visibly on Git errors."""
    try:
        if len(sys.argv) == 1:
            print(json.dumps(snapshot(), ensure_ascii=True))
        else:
            before, after = (json.loads(Path(name).read_text()) for name in sys.argv[1:])
            if after["repository"] is None:
                print("(not a git repository, so changes were not tracked)")
                return 0
            left, right = before["files"], after["files"]
            changed = {name for name in set(left) | set(right) if left.get(name) != right.get(name)}
            if before["head"] and after["head"] and before["head"] != after["head"]:
                os.chdir(after["repository"])
                changed.update(os.fsdecode(name) for name in git("diff", "--name-only", "-z", before["head"], after["head"], "--").split(b"\0") if name)
            print("\n".join("- " + json.dumps(name, ensure_ascii=True) for name in sorted(changed)) or "(none)")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("failover: Git snapshot failed: " + str(error), file=sys.stderr)
        return 74
    return 0


if __name__ == "__main__":
    sys.exit(main())
