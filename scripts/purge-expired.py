"""Delete only expired tombstones named by postfix/opsd.py, never live mail."""
import re
import shutil
import sys
import time
from pathlib import Path


def expire(trash: Path, now: float) -> None:
    if trash.is_symlink():
        raise ValueError("Unexpected symlink for .purged")
    if not trash.exists():
        return
    for path in trash.iterdir():
        match = re.fullmatch(r"([0-9]{10})-[a-zA-Z0-9._+-]+", path.name)
        if match and int(match[1]) <= now - 30 * 86400 and not path.is_symlink() and path.is_dir():
            shutil.rmtree(path)


if __name__ == "__main__":
    expire(Path(sys.argv[1]), time.time())
