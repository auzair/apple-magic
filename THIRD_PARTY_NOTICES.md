# Bundled runtime notices

The Linux portable download includes CPython from
[Astral's python-build-standalone](https://github.com/astral-sh/python-build-standalone),
release **20261124**, Python **3.13.18**, baseline **x86_64-unknown-linux-gnu**.
The exact archive URL and SHA-256 digest are pinned in
[packaging/runtime-lock.json](packaging/runtime-lock.json).

The runtime archive is repackaged without removing its files or embedded
license notices. CPython's license is also present at
`python/lib/python3.13/LICENSE.txt` inside the portable bundle.

The upstream distribution's root `LICENSE` and `LICENSE.*.txt` files are
preserved in [packaging/runtime-licenses](packaging/runtime-licenses) in the
repository, and `licenses/python-build-standalone/` in the bundle. This is
the upstream license collection, including components used by other runtime
variants; inclusion does not mean every listed component is linked into this
specific runtime. See each file for its applicable terms and notices.

The small `.pyz` download contains only the apple-magic program. It uses the
Python installation already present on the destination host and includes no
third-party Python modules.
