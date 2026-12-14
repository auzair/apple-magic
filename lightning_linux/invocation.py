"""Shell-quoted follow-up commands for the current installation."""

import shlex
import sys
from pathlib import Path


def sudo_command(*args):
    # Keep follow-up commands usable from a checkout, a zipapp or an extracted bundle.
    program = Path(sys.argv[0])
    if program.name in ("apple-magic.pyz", "lightning-linux.pyz") and program.parent.name == "app":
        program = program.parent.parent / program.stem
    if program.suffix == ".pyz":
        command = ["python3", str(program)]
    elif program.name in ("apple-magic", "lightning-linux") and program.absolute().parent == Path.cwd():
        command = ["./" + program.name]
    elif program.name in ("apple-magic", "lightning-linux") and program.parent != Path("/usr/local/bin"):
        command = [str(program)]
    else:
        command = [program.name if program.name == "apple-magic" else "lightning-linux"]
    return shlex.join(["sudo", *command, *args])


def connect_command(item):
    return sudo_command("connect", item["kind"], "--serial", item["serial"])
