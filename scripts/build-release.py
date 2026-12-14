#!/usr/bin/env python3
"""Build a portable Linux bundle and a stdlib-only zipapp. No pip required."""

import argparse
import gzip
import hashlib
import io
import json
import posixpath
import re
import tarfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def runtime_archive(lock):
    cache = ROOT / ".build-cache"
    cache.mkdir(exist_ok=True)
    target = cache / lock["asset"]
    if not target.exists():
        temporary = target.with_suffix(".download")
        try:
            request = urllib.request.Request(lock["url"], headers={"User-Agent": "apple-magic-build"})
            with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    output.write(block)
            if sha256(temporary) != lock["sha256"]:
                raise RuntimeError("Downloaded Python runtime checksum mismatch")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    if sha256(target) != lock["sha256"]:
        raise RuntimeError("Cached Python runtime checksum mismatch")
    return target


def add_bytes(archive, name, data, mode=0o644):
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), mode
    archive.addfile(info, io.BytesIO(data))


def add_runtime(archive, source, prefix):
    # Stream the pinned archive into our bundle without extracting files or
    # executing the third-party interpreter on the build machine.
    with tarfile.open(source, "r:gz") as incoming:
        for info in incoming:
            name = PurePosixPath(info.name)
            if name.is_absolute() or ".." in name.parts or name.parts[0] != "python":
                raise RuntimeError("Unsafe path in Python runtime archive")
            if not (info.isfile() or info.isdir() or info.issym() or info.islnk()):
                raise RuntimeError("Unsupported member in Python runtime archive")
            if info.issym() or info.islnk():
                target = (
                    posixpath.join(posixpath.dirname(info.name), info.linkname)
                    if info.issym()
                    else info.linkname
                )
                target = posixpath.normpath(target)
                if target != "python" and not target.startswith("python/"):
                    raise RuntimeError("Escaping link in Python runtime archive")
                if info.islnk():
                    info.linkname = prefix + "/" + info.linkname
            stream = incoming.extractfile(info) if info.isfile() else None
            info.name = prefix + "/" + info.name
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            info.pax_headers = {}
            archive.addfile(info, stream)
            if stream is not None:
                stream.close()


# Explicit allowlist: never package a local file merely because it is in the source tree.
MODULES = (
    "__init__",
    "__main__",
    "accessories",
    "airpods",
    "bluez",
    "cli",
    "hid",
    "invocation",
    "l2cap",
    "models",
    "output",
    "pairing",
    "settings",
    "storage",
    "usb",
)


def zipapp():
    output = io.BytesIO()
    output.write(b"#!/usr/bin/env python3\n")
    entries = {"__main__.py": b"from lightning_linux.cli import entrypoint\nentrypoint()\n"}
    for module in MODULES:
        name = f"lightning_linux/{module}.py"
        entries[name] = (ROOT / name).read_bytes()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in entries.items():
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check the legacy single-file download offline")
    mode.add_argument(
        "--update-cli", action="store_true", help="refresh the legacy single-file download offline"
    )
    args = parser.parse_args()
    source = (ROOT / "lightning_linux/__init__.py").read_text()
    version = re.search(r"""^VERSION = ['"]([^'"]+)['"]$""", source, re.MULTILINE).group(1)
    data = zipapp()
    legacy = ROOT / "apple-magic"
    if args.update_cli:
        legacy.write_bytes(data)
        legacy.chmod(0o755)
        return
    if legacy.read_bytes() != data:
        parser.error("Run python3 scripts/build-release.py --update-cli after editing the package")
    if args.check:
        return
    lock = json.loads((ROOT / "packaging/runtime-lock.json").read_text())
    runtime = runtime_archive(lock)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    app = dist / f"lightning-linux-{version}.pyz"
    app.write_bytes(data)
    app.chmod(0o755)
    prefix = f"lightning-linux-{version}-linux-x86_64"
    bundle = dist / f"{prefix}.tar.gz"
    with (
        bundle.open("wb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed,
    ):
        with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive:
            launcher = (ROOT / "packaging/lightning-linux.sh").read_bytes()
            for command in ("lightning-linux", "apple-magic"):
                add_bytes(archive, prefix + "/" + command, launcher, 0o755)
            add_bytes(archive, prefix + "/app/lightning-linux.pyz", app.read_bytes())
            # An allowlist keeps host state, credentials and build caches out.
            # The bundle moves this README up one directory.
            readme = (ROOT / "packaging/README.md").read_bytes().replace(b"](../docs/", b"](docs/")
            add_bytes(archive, prefix + "/README.md", readme)
            for path in (
                "docs/commands.md",
                "docs/airpods.md",
                "THIRD_PARTY_NOTICES.md",
                "docs/verification.md",
                "docs/portable.md",
                "packaging/runtime-lock.json",
            ):
                add_bytes(archive, prefix + "/" + path, (ROOT / path).read_bytes())
            for path in sorted((ROOT / "packaging/runtime-licenses").glob("LICENSE*")):
                add_bytes(
                    archive, prefix + "/licenses/python-build-standalone/" + path.name, path.read_bytes()
                )
            add_runtime(archive, runtime, prefix)

    assets = (app, bundle)
    (dist / "SHA256SUMS").write_text("".join(f"{sha256(path)}  {path.name}\n" for path in assets))
    for path in (*assets, dist / "SHA256SUMS"):
        print(f"{path.name}: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
