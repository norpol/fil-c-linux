"""Make a private Debian trixie tool directory without installing system packages."""

import concurrent.futures
import hashlib
import lzma
import os
import re
import subprocess as sp
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1] / ".work")


def get(url, path):
    if not Path(path).exists():
        sp.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                "--max-time",
                "240",
                "https://deb.debian.org/debian/" + url,
                "-o",
                path + ".part",
            ],
            check=True,
        )
        os.replace(path + ".part", path)


def verify(path, h):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != h:
        raise ValueError(f"bad checksum {path}")


get("dists/trixie/InRelease", "InRelease")
Path("Verified").unlink(missing_ok=True)
sp.run(
    [
        "sqv",
        "--keyring",
        "/usr/share/keyrings/debian-archive-keyring.gpg",
        "--cleartext",
        "--output",
        "Verified",
        "InRelease",
    ],
    check=True,
)
digest = re.search(
    r"([a-f0-9]{64})\s+\d+ main/binary-amd64/Packages.xz", Path("Verified").read_text()
)[1]
get("dists/trixie/main/binary-amd64/Packages.xz", "Packages.xz")
verify("Packages.xz", digest)
idx = {}
for para in lzma.open("Packages.xz", "rt").read().split("\n\n"):
    if not para:
        continue
    rec = dict(
        line.split(": ", 1)
        for line in para.splitlines()
        if line.startswith(("Package: ", "Filename: ", "SHA256: ", "Depends: "))
    )
    idx[rec["Package"]] = rec
have = set(sp.check_output(["dpkg-query", "-W", "-f=${Package}\\n"], text=True).split())
needed = []


def add(name):
    if name in have or name in needed or name not in idx:
        return
    needed.append(name)
    for dep in idx[name].get("Depends", "").split(","):
        if dep.strip():
            add(dep.strip().split()[0].split(":")[0])


packages = "bc bison flex m4 libelf-dev qemu-system-x86 seabios".split()
if "--drivers" in sys.argv:
    packages += "e2fsprogs libext2fs2t64 libss2".split()
if "--nix-cli" in sys.argv:
    # Private CLI only. No daemon startup or machine-wide Nix configuration.
    packages += (
        "libboost-context1.83.0 libcpuid17 libgc1 libgit2-1.9 liblowdown2 libsodium23".split()
    )
    if "nix-bin" not in have:
        needed.append("nix-bin")
for n in packages:
    add(n)


def fetch(name):
    path = idx[name]["Filename"]
    to = "debs/" + path.split("/")[-1]
    get(path, to)
    verify(to, idx[name]["SHA256"])
    return to


Path("debs").mkdir(exist_ok=True)
print(needed, flush=True)
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    for pkg in pool.map(fetch, needed):
        sp.run(["dpkg-deb", "-x", pkg, "local"], check=True)
Path("debs.lock").write_text(
    "".join(idx[n]["SHA256"] + "  " + idx[n]["Filename"] + "\n" for n in needed)
)
