"""Allow running Scent with python3 -m scent."""

import sys

from scent.app import main

if __name__ == "__main__":
    sys.exit(main())
