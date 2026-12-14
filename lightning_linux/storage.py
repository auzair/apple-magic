"""Private on-disk state, recovery journals and atomic writes."""

import json
import os
import tempfile
import time
from pathlib import Path

STATE_ROOT = Path("/var/lib/apple-magic")
BLUEZ_ROOT = Path("/var/lib/bluetooth")


def private_dir(path):
    if path.is_symlink():
        raise RuntimeError("Refusing a symlink for private pairing storage")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def atomic_bytes(path, data):
    """Write private state or a stopped BlueZ daemon's info file atomically."""
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise RuntimeError("Refusing symlinked pairing storage")
    private_dir(path.parent)
    fd, temporary = tempfile.mkstemp(prefix=".apple-magic-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def private_json(path, data):
    atomic_bytes(path, (json.dumps(data, indent=2) + "\n").encode())


def read_bytes_optional(path):
    if path.is_symlink():
        raise RuntimeError("Refusing symlinked pairing storage")
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def backup(operation, device, reports, **extra):
    root = STATE_ROOT / "backups"
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(root, 0o700)
    p = root / f"{time.time_ns()}-{device['kind']}-{operation}.json"
    data = {
        "operation": operation,
        "device": device,
        "reports": {f"{k:02x}": v.hex() for k, v in reports.items()},
        **extra,
    }
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    return str(p)


def registry():
    raw = read_bytes_optional(STATE_ROOT / "pairings.json")
    if raw is None:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise RuntimeError("Malformed local pairing registry")
    return data
