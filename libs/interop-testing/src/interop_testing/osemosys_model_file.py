"""The stock OSeMOSYS model file that the solve gate reads the written model with.

This project commits no copy of the file, because it is the work of another project under
its own terms. `scripts/fetch_osemosys_model.py` puts one in a cache directory that git
ignores, and the gate leaves its scenarios out where that file is absent.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.request import urlopen

# The release of the GNU MathProg model file that the written model must load under.
OSEMOSYS_TAG = "v1.0.1"
OSEMOSYS_URL = (
    "https://raw.githubusercontent.com/OSeMOSYS/OSeMOSYS_GNU_MathProg/"
    f"{OSEMOSYS_TAG}/src/osemosys.txt"
)
# The SHA-256 of that release. A download of any other bytes stops the fetch. A file already
# in the cache, and a file that `INTEROP_OSEMOSYS_MODEL_FILE` names, reach no such check.
OSEMOSYS_DIGEST = "addb7b7e1dc9aebaf0c26f4a649bfecad699bad5d21b4276d309aeaa5cfd7404"
# Under the root of the project. `.gitignore` already holds `.cache`.
CACHE_DIRECTORY = Path(".cache") / "osemosys"
MODEL_FILENAME = f"osemosys-{OSEMOSYS_TAG}.txt"

_DOWNLOAD_TIMEOUT_SECONDS = 60
_WRONG_DIGEST_MESSAGE = (
    "the file at {url} carries the SHA-256 {found}, and this harness states {expected}"
)


def build_osemosys_model_path(root: Path) -> Path:
    """Where the cached stock model file sits under one project root."""
    return root / CACHE_DIRECTORY / MODEL_FILENAME


def find_osemosys_model_file(root: Path) -> Path | None:
    """The cached stock model file of this project root, or `None` where none is cached."""
    cached = build_osemosys_model_path(root)
    return cached if cached.is_file() else None


def write_osemosys_model_file(root: Path) -> Path:
    """Put the stock model file in the cache of this project root, and give back its path."""
    cached = build_osemosys_model_path(root)
    if cached.is_file():
        return cached
    content = read_osemosys_model_bytes()
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(content)
    return cached


def read_osemosys_model_bytes() -> bytes:
    """The bytes of the stock model file, which must carry the digest that this module states."""
    with urlopen(OSEMOSYS_URL, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response:
        content: bytes = response.read()
    reject_wrong_digest(content)
    return content


def reject_wrong_digest(content: bytes) -> None:
    """Stop where a download holds bytes other than the release that this harness pins."""
    found = hashlib.sha256(content).hexdigest()
    if found == OSEMOSYS_DIGEST:
        return
    raise ValueError(
        _WRONG_DIGEST_MESSAGE.format(url=OSEMOSYS_URL, found=found, expected=OSEMOSYS_DIGEST)
    )
