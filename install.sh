#!/bin/sh
# The entire installer runs only after the shell has read the complete function.
install_redtack() {
    set -eu
    umask 077
    export PATH=/usr/bin:/bin
    for py in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
        if [ -x "$py" ] && "$py" -I -c 'import sqlite3,sys;sys.exit(sys.version_info < (3,9))' 2>/dev/null; then
            exec "$py" -I - "$@" <<'PY'
import argparse
import fcntl
import hashlib
import io
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile

TAG = "v0.5.0"
BASE = "https://github.com/Dev-Kalavadia/redtack/releases/download/" + TAG
MACHINES = {("Darwin", "arm64"): "macos-arm64",
            ("Linux", "x86_64"): "linux-x86_64",
            ("Linux", "aarch64"): "linux-arm64"}
MAX_BYTES = 8 * 1024 * 1024


def fetch(directory, file, limit):
    if directory:
        with (directory / file).open("rb") as stream:
            data = stream.read(limit + 1)
    else:
        data = subprocess.check_output([
            "/usr/bin/curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
            "--max-time", "120", "--retry", "2", "--max-filesize", str(limit),
            f"{BASE}/{file}",
        ])
    if len(data) > limit:
        sys.exit("Release file too large")
    return data


def unpack(data, stage):
    # Never use extractall: no links, paths outside the runtime or metadata from an archive.
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        size = 0
        for count, entry in enumerate(tar, start=1):
            name = entry.name
            size += entry.size
            if (not entry.isreg() or entry.size < 0 or size > MAX_BYTES or count > 64
                    or not re.fullmatch(
                        r"memory/extract\.swift|redtack|review|demo\.sh|LICENSE|SECURITY\.md|memory/[a-z_]+\.py|"
                        r"examples/import/[a-z]+\.jsonl?", name)):
                sys.exit("Invalid archive entry")
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(tar.extractfile(entry).read())
            if name in ("review","redtack","demo.sh"):
                target.chmod(0o700)
    # Use the verified interpreter even if a GUI client has a different PATH.
    launcher = stage / "redtack"
    body = launcher.read_text().split("\n",1)
    if len(body) != 2 or body[0] != "#!/usr/bin/env python3":
        sys.exit("Unexpected CLI launcher")
    launcher.write_text(f"#!{sys.executable} -IB\n"
        "import os, sys\nsys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))\n" + body[1])
    if subprocess.check_output([launcher, "--version"],text=True).strip() != TAG[1:]:
        sys.exit("CLI and release versions differ")
    if subprocess.check_output([stage / "review","--project"],
                               input=b"confirm\tr1\ttest\tkey\tvalue\n") != b"r1\n":
        sys.exit("Native engine self-check failed")


def main():
    parser = argparse.ArgumentParser(prog="install.sh", description="Install RedTack " + TAG)
    parser.add_argument("--prefix", type=Path, default=Path.home()/".local")
    parser.add_argument("--from-dir", type=Path, help="read a release archive and checksum offline")
    args = parser.parse_args()
    machine = MACHINES.get((platform.system(), platform.machine()))
    if not machine:
        sys.exit("Supported systems: Apple Silicon macOS or x86_64 / arm64 Linux")
    file = f"redtack-{TAG}-{machine}.tar.gz"
    checksum = fetch(args.from_dir,file+".sha256",512).decode("ascii").strip().split()
    data = fetch(args.from_dir,file,MAX_BYTES)
    if checksum != [hashlib.sha256(data).hexdigest(),file]:
        sys.exit("Release checksum mismatch. Installation stopped.")
    prefix = args.prefix.expanduser().absolute()
    releases = prefix / "share" / "redtack" / "releases"
    link = prefix / "bin" / "redtack"
    target = releases / TAG
    link.parent.mkdir(parents=True, exist_ok=True)
    releases.mkdir(parents=True, exist_ok=True)
    with (releases / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if link.is_symlink():
            prior = Path(os.readlink(link))
            if prior.parent.parent != releases or prior.name != "redtack":
                sys.exit(f"Refusing to replace an unrelated symlink at {link}")
        elif link.exists():
            sys.exit(f"Refusing to replace an existing file at {link}")
        with tempfile.TemporaryDirectory(dir=releases) as temp:
            stage = Path(temp) / "runtime"
            stage.mkdir()
            unpack(data,stage)
            if target.is_symlink():
                sys.exit("Unexpected symlink in release directory")
            if target.exists():
                for path in stage.rglob("*"):
                    dest = target / path.relative_to(stage)
                    if dest.is_symlink() or (path.is_file() and path.read_bytes() != dest.read_bytes()):
                        sys.exit("Installed release differs. Move its directory aside and retry.")
            else:
                stage.rename(target)
        with tempfile.TemporaryDirectory(dir=link.parent) as temp:
            new = Path(temp) / "new"
            new.symlink_to(target / "redtack")
            new.replace(link)
    print(f"Installed RedTack {TAG} at {link}")
    print("Enable in a project:",shlex.quote(str(link)),"init")
    print("For shorter commands: export PATH="+shlex.quote(str(link.parent))+':"$PATH"')


try:
    main()
except (OSError, subprocess.CalledProcessError, UnicodeError, tarfile.TarError) as error:
    sys.exit(f"Install failed: {error}")
PY
        fi
    done
    echo "RedTack requires Python 3.9+ with SQLite in /usr/bin, /usr/local/bin or /opt/homebrew/bin." >&2
    exit 1
}
install_redtack "$@"
