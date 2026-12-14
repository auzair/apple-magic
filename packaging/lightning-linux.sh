#!/bin/sh
# Resolve the bundle, including when launched through a symlink or from a path
# containing spaces. Python -I ignores PYTHONPATH and user site-packages.
set -eu
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) ;;
    *) echo 'This bundle requires Linux x86_64 (glibc).' >&2; exit 1 ;;
esac
LIGHTNING_LINUX_LAUNCHER=$(readlink -f -- "$0")
LIGHTNING_LINUX_ROOT=$(dirname -- "$LIGHTNING_LINUX_LAUNCHER")
exec "$LIGHTNING_LINUX_ROOT/python/bin/python3" -I "$LIGHTNING_LINUX_ROOT/app/lightning-linux.pyz" "$@"
