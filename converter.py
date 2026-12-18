import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from content_to_qa.converter import *  # noqa: F401,F403
from content_to_qa.converter import main

if __name__ == "__main__":
    main()