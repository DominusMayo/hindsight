"""Make the vendored Hindsight client importable (see ``vendor.py``).

Imported first by the package: the client is imported lazily, but every import of it must find
the vendored copy, and the copy goes in front so a different client version installed in the
Hermes environment cannot mix with it."""

from __future__ import annotations

import sys
from pathlib import Path

VENDOR = str(Path(__file__).resolve().parent / "_vendor")

if Path(VENDOR).is_dir() and VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)
