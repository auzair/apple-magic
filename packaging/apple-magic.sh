#!/bin/sh
# Resolve the bundle, including when launched through a symlink or from a path
# containing spaces. Python -I ignores PYTHONPATH and user site-packages.
set -eu
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) ;;
    *) echo 'This bundle requires Linux x86_64 (glibc).' >&2; exit 1 ;;
esac
APPLE_MAGIC_LAUNCHER=$(readlink -f -- "$0")
APPLE_MAGIC_ROOT=$(dirname -- "$APPLE_MAGIC_LAUNCHER")
exec "$APPLE_MAGIC_ROOT/python/bin/python3" -I "$APPLE_MAGIC_ROOT/app/apple-magic.pyz" "$@"
