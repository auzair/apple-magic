# Portable deployment

The [v0.2.0 downloads](https://github.com/auzair/apple-magic/releases/tag/v0.2.0)
use the manual commands shown below. For a build from this checkout, use the
version printed by the build script in filenames and paths. After extraction,
`sudo ./apple-magic setup` guides you through pairing and verification.

## Linux x86_64 bundle

`apple-magic-0.2.0-linux-x86_64.tar.gz` includes its own Python interpreter.
Copy it to a writable directory on the destination computer or a USB drive.
The filesystem must permit execution. No pip, build tools, or Python install
is needed on the destination.

Download the archive and `SHA256SUMS`, then run the following commands.

```sh
grep '  apple-magic-0[.]2[.]0-linux-x86_64[.]tar[.]gz$' SHA256SUMS | sha256sum --check -
tar -xzf apple-magic-0.2.0-linux-x86_64.tar.gz
cd apple-magic-0.2.0-linux-x86_64
./apple-magic doctor
```

Connect the powered keyboard and trackpad by Lightning USB.

```sh
sudo ./apple-magic pair all --check
sudo ./apple-magic pair all
```

Unplug the cables, leave the devices switched on, then run the following commands.

```sh
sudo ./apple-magic connect all
sudo ./apple-magic pair-status all
```

The folder can be renamed or moved. The launcher locates its runtime beside
itself. Its Python process ignores `PYTHONPATH` and user site packages.
Keep the whole folder together. Run the bundle from a location you trust
before invoking it with `sudo`.

The destination still needs Linux x86_64 with glibc, working Bluetooth
hardware, BlueZ with `Device1.Bonded` support and standard `/var/lib/bluetooth`
storage, and systemd's `busctl` with JSON support. New-bond imports require
`systemctl` and `bluetooth.service`. The bundle does not install or replace
those host components. `doctor` checks the active host and adapter. Only the
Lightning Magic Keyboard A1644 (`05ac:0267`) and Magic Trackpad 2
(`05ac:0265`) are supported.

Tested on Fedora 45 x86_64. Other Linux distributions are not yet
hardware-tested. This runtime bundle is not for ARM, musl/Alpine, Windows,
or macOS. No automatic USB plug-in service is included.

## Small Python download

`apple-magic-0.2.0.pyz` is a single-file version for Linux computers that
already have Python 3.9 or newer. It uses only the Python standard library.
The same BlueZ/systemd and hardware requirements apply.

```sh
python3 apple-magic-0.2.0.pyz doctor
sudo python3 apple-magic-0.2.0.pyz pair all --check
sudo python3 apple-magic-0.2.0.pyz pair all
# Unplug Lightning cables.
sudo python3 apple-magic-0.2.0.pyz connect all
```

This file contains no native code, but non-x86_64 hosts have not been tested.

## Optional persistent installation

Running from the extracted directory is sufficient. To keep a shared copy
under `/opt` and put the command on `PATH`, copy the complete extracted folder
there and link its launcher.

```sh
sudo mkdir -p /opt/apple-magic /usr/local/bin
sudo cp -a apple-magic-0.2.0-linux-x86_64 /opt/apple-magic/
sudo chown -R root:root /opt/apple-magic/apple-magic-0.2.0-linux-x86_64
# Back up an existing command before replacing it.
if test -e /usr/local/bin/apple-magic; then
    sudo cp -a /usr/local/bin/apple-magic /usr/local/bin/apple-magic.before-0.2.0
fi
sudo ln -sfn /opt/apple-magic/apple-magic-0.2.0-linux-x86_64/apple-magic /usr/local/bin/apple-magic
```

Run these installation commands from the parent of the extracted folder.
If your system keeps `/usr/local/bin` outside root's `PATH`, invoke the
absolute command path with `sudo`.

Pairing credentials and recovery files stay under `/var/lib` on the Linux
host. They are never written into the portable folder or included in portable
downloads. Copying the tool to another host does not copy its bonds. Pair
again using that host's own Bluetooth adapter. Removing the portable folder
does not remove the host's Bluetooth bonds or private recovery files.

## Rebuild

From a source checkout, using Python 3.9+ on Linux or macOS.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build-release.py
(cd dist && sha256sum --check SHA256SUMS)  # macOS: shasum -a 256 -c SHA256SUMS
```

The build downloads the pinned upstream runtime into `.build-cache/`, checks
its SHA-256 digest, and produces the two downloads plus `SHA256SUMS` in
`dist/`. It does not execute that interpreter on the build computer. The app
and documents are selected explicitly; host state and caches are excluded.
Archive timestamps, ownership, and zip metadata are fixed. Identical inputs
and compressor versions produce identical archives.

See [runtime notices](../THIRD_PARTY_NOTICES.md) for bundled license texts.
