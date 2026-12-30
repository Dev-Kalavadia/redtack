#!/bin/sh
# Package only the runtime from a clean, tested, native build.
set -eu
cd "$(dirname "$0")/.."
exec python3 -I - "$@" <<'PY'
import gzip
import hashlib
import io
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

version = "v0.5.0"
machines = {("Darwin","arm64"): "macos-arm64",
            ("Linux","x86_64"): "linux-x86_64",
            ("Linux","aarch64"): "linux-arm64"}
machine = machines.get((platform.system(),platform.machine()))
if not machine:
    sys.exit("Unsupported platform")
if len(sys.argv) > 1:
    sys.exit("Usage: sh scripts/package.sh")
files = ["memory/extract.swift","redtack","review","LICENSE","SECURITY.md","demo.sh",
         "examples/import/chatgpt.json","examples/import/claude.json",
         "examples/import/messages.jsonl"]
files += [f"memory/{mod}.py" for mod in (
    "__init__", "cli", "consolidate", "ingest", "mcp", "onboarding",
    "schedule", "store", "wiki", "automatic", "autopin", "conversation", "registration", "service")]
for name in files:
    if not Path(name).is_file() or Path(name).is_symlink():
        sys.exit(f"Missing or unsafe file {name}. Build the native binary with make first.")
if subprocess.check_output(["./redtack","--version"],text=True).strip() != version[1:]:
    sys.exit("CLI version does not match the release")
if subprocess.check_output(["./review","--project"],
                           input=b"confirm\tr1\ttest\tkey\tvalue\n") != b"r1\n":
    sys.exit("Blood engine self-check failed")
out = Path("dist")
out.mkdir(exist_ok=True)
archive = out / f"redtack-{version}-{machine}.tar.gz"
# Fixed metadata keeps identical runtime files reproducible across packagers.
with archive.open("wb") as raw, gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as gz:
    with tarfile.open(fileobj=gz,mode="w") as tar:
        for name in sorted(files):
            data = Path(name).read_bytes()
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o755 if name in ("redtack","review","demo.sh") else 0o644
            tar.addfile(member, io.BytesIO(data))
checksum = Path(str(archive)+".sha256")
checksum.write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
print(archive, checksum, sep="\n")
PY
