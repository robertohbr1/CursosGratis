"""Convenience root entrypoint to run the multi-platform free-course finder CLI without installation."""

from pathlib import Path
import sys

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from udemy_finder.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
