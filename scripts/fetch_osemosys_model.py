"""Put the stock OSeMOSYS model file in the cache that the solve gate reads.

The gate hands a written model to otoole and to `glpsol`, and `glpsol` reads it together with
the model file of the OSeMOSYS project. This project commits no copy of that file, because it
is the work of another project under its own terms. So this script downloads one into a cache
directory that git ignores. It verifies the SHA-256 that the harness pins, and it does nothing
where the cache already holds the file.

    uv run python scripts/fetch_osemosys_model.py
"""

from __future__ import annotations

from pathlib import Path

from interop_testing.osemosys_model_file import write_osemosys_model_file

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Print the path alone, so a caller can name the cached file in a variable."""
    print(write_osemosys_model_file(REPO_ROOT))


if __name__ == "__main__":
    main()
