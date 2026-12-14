"""Publish a validated certificate directory under the existing /certs paths.

The caller holds the writer lock. Relative links work at every container's
mount point. On the first update, route the old files through the pointer
before switching it; an interruption during migration leaves the old pair.
"""
import os
from pathlib import Path
import sys
import tempfile


def replace_link(path, target):
    pending = path.with_name(path.name + ".next")
    pending.unlink(missing_ok=True)
    pending.symlink_to(target)
    os.replace(pending, path)


def publish(candidate):
    root = candidate.parent
    pointer = root / ".current"
    names = ("mail.key", "mail.crt", ".acme_issued")
    if not pointer.is_symlink():
        old = Path(tempfile.mkdtemp(prefix=".pair-", dir=root))
        for name in names:
            if (root / name).is_file():
                os.link(root / name, old / name)
        old.chmod(0o755)
        replace_link(pointer, old.name)

    previous = pointer.resolve()
    for name in names:
        target = Path(pointer.name) / name
        path = root / name
        if not path.is_symlink() or path.readlink() != target:
            replace_link(path, target)

    candidate.chmod(0o755)
    replace_link(pointer, candidate.name)
    if previous.parent == root and previous.name.startswith(".pair-"):
        for name in names:
            (previous / name).unlink(missing_ok=True)
        previous.rmdir()


if __name__ == "__main__":
    publish(Path(sys.argv[1]).absolute())
