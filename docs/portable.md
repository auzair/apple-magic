# Downloads and installation

Get [Lightning for Linux v0.4.0](https://github.com/auzair/lightning-for-linux/releases/tag/v0.4.0). Download `SHA256SUMS` and the file for your system into a new directory. Verify the checksum before running the tool.

## Python 3.9 or newer

The single-file download uses the standard library. No pip installation is needed.

```sh
grep '  lightning-linux-0.4.0.pyz$' SHA256SUMS | sha256sum --check - &&
  install -m 755 lightning-linux-0.4.0.pyz ./lightning-linux
./lightning-linux models
```

## Linux x86_64 bundle

This bundle includes Python 3.13.18 for glibc-based Linux x86_64 systems. Keep the whole extracted folder together. You can move it or use a symlink to its launcher.

```sh
grep '  lightning-linux-0.4.0-linux-x86_64.tar.gz$' SHA256SUMS | sha256sum --check - &&
  tar -xzf lightning-linux-0.4.0-linux-x86_64.tar.gz
cd lightning-linux-0.4.0-linux-x86_64
./lightning-linux list
```

Use `./lightning-linux doctor` to check Magic pairing prerequisites. See [commands](commands.md), [supported models](verification.md) and [AirPods](airpods.md) for the individual requirements.

## Optional persistent installation

Install the standalone Python download with `sudo install -Dm 0755 lightning-linux-0.4.0.pyz /usr/local/bin/lightning-linux`. Check for an existing installation first.

For the bundle, run the following from the parent of the extracted directory. Use a clean destination. The link command will stop if the command already exists.

```sh
folder=lightning-linux-0.4.0-linux-x86_64
sudo mkdir -p /opt/lightning-linux /usr/local/bin
sudo cp -R "$folder" /opt/lightning-linux/
sudo chown -R root:root "/opt/lightning-linux/$folder"
sudo ln -s "/opt/lightning-linux/$folder/lightning-linux" /usr/local/bin/lightning-linux
```

The bundle includes an `apple-magic` launcher for existing scripts. The existing `/var/lib/apple-magic` storage path is unchanged. Removing an executable or moving a folder does not transfer or remove bonds, settings or backup files.

## Build from source

Run `./lightning-linux` or `python3 -m lightning_linux` in a checkout. Both run the editable modules. The root `apple-magic` file is the generated standalone download for legacy URLs. After editing source, regenerate it before building.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build-release.py --update-cli
python3 scripts/build-release.py --check
python3 scripts/build-release.py
(cd dist && sha256sum --check SHA256SUMS)
```

The first three commands work offline. The full build uses a [pinned Python archive](../packaging/runtime-lock.json) and verifies its SHA-256 before bundling. Only explicitly listed code, documentation and runtime files are included. See [runtime notices](../THIRD_PARTY_NOTICES.md).
