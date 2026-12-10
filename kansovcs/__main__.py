# kansovcs/__main__.py
# Allows: python -m kansovcs <command>
from __future__ import annotations

from .cli import main
import sys
sys.exit(main() or 0)
