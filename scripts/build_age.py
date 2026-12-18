"""Rebuild the reviewed age CLI with the pinned patched compiler on Linux amd64."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen


def digest(f):
    with f.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build():
    pins = json.loads(Path("runtime.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root/"go.tar.gz"
        with urlopen(pins["go"]["url"], timeout=120) as response:
            archive.write_bytes(response.read(pins["go"]["size"]+1))
        if digest(archive) != pins["go"]["sha256"]:
            sys.exit("Unrecognised compiler archive")
        with tarfile.open(archive) as stream:
            stream.extractall(root, filter="data")
        env = dict(os.environ, GOMAXPROCS="2", GOTOOLCHAIN="local", CGO_ENABLED="0",
                   GOENV="off", GOARCH="amd64", GOOS="linux", GOPATH=str(root/"modules"),
                   GOCACHE=str(root/"cache"), GOPROXY="https://proxy.golang.org")
        go = str(root/"go/bin/go")
        deps = Path("go.sum").read_bytes()
        dest = Path(sys.argv[1]).absolute()
        subprocess.run([go, "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                        "-ldflags=-s -w -buildid=", "-o", str(dest)+"/",
                        "filippo.io/age/cmd/age", "filippo.io/age/cmd/age-keygen"], env=env, check=True)
        subprocess.run([go, "mod", "verify"], env=env, check=True)
        if deps != Path("go.sum").read_bytes():
            sys.exit("Unreviewed Go module")
        for name, expected in pins["binaries"].items():
            if digest(dest/name) != expected:
                sys.exit("Unexpected executable digest for "+name)
        subprocess.run([str(dest/"age"), "--version"], check=True)


if __name__ == "__main__":
    build()
