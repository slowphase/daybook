"""Install only hash-locked Debian updates inside the runtime image build."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen


def install():
    pins = json.loads(Path("runtime.json").read_bytes())["debian"]
    with tempfile.TemporaryDirectory() as temp:
        packages = []
        for name, package in pins.items():
            path = Path(temp)/(name+".deb")
            with urlopen(package["url"],timeout=90) as response:
                raw = response.read(package["size"]+1)
            if hashlib.sha256(raw).hexdigest() != package["sha256"]:
                raise ValueError("Package integrity failure for "+name)
            path.write_bytes(raw)
            packages.append(str(path))
        subprocess.run(["apt-get","-o","Dir::Etc::sourcelist=/dev/null","-o","Dir::Etc::sourceparts=-","--no-install-recommends","-y","install",*packages],
                       env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"),check=True)
        subprocess.run(["apt-get","check"],check=True)
        for name, package in pins.items():
            version = subprocess.check_output(["dpkg-query","-W","-f=${Version}",name],text=True)
            if version != package["version"]:
                raise ValueError("Unexpected version for "+name)


if __name__ == "__main__":
    install()
