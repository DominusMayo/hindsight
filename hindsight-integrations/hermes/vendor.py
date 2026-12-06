"""Put the Hindsight client into ``_vendor/`` so the plugin installs with no network.

Hermes installs a plugin that declares Python dependencies by rebuilding its whole environment
(core included) and downloading every package again — impossible on a host with no internet, and
about 800 MB per Hermes home. With the client vendored the plugin declares no dependencies:
Hermes copies the directory and is done. Everything the client itself needs except
``aiohttp-retry`` already ships with Hermes core, so that is vendored too.

The local embedded daemon (``hindsight-embed``) is not vendored: a host without internet cannot
fetch the daemon either, so this build supports the cloud and local external modes only.

Run from this directory: ``python vendor.py``. It replaces ``_vendor/`` with the pinned wheels.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

#: Pinned to the Hindsight release the client must talk to; bump together with the server.
PACKAGES = ("hindsight-client==1.3.1", "aiohttp-retry==2.9.1")

#: Top-level import names taken from the wheels; metadata directories are left out.
MODULES = ("hindsight_client", "hindsight_client_api", "aiohttp_retry")

HERE = Path(__file__).resolve().parent
TARGET = HERE / "_vendor"


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        wheels = Path(tmp)
        subprocess.run(
            [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:", "-d", str(wheels), *PACKAGES],
            check=True,
        )
        shutil.rmtree(TARGET, ignore_errors=True)
        TARGET.mkdir()
        for wheel in sorted(wheels.glob("*.whl")):
            with zipfile.ZipFile(wheel) as archive:
                for name in archive.namelist():
                    if name.split("/", 1)[0] in MODULES:
                        archive.extract(name, TARGET)
    missing = [module for module in MODULES if not (TARGET / module).is_dir()]
    if missing:
        raise SystemExit(f"not found in the wheels: {', '.join(missing)}")
    (TARGET / "VERSIONS.txt").write_text("\n".join(PACKAGES) + "\n", encoding="utf-8")
    print(f"vendored {', '.join(PACKAGES)} into {TARGET}")


if __name__ == "__main__":
    main()
