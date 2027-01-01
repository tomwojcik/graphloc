"""Starts graphloc without installing anything: python run.py check"""

import sys

sys.dont_write_bytecode = True      # this folder is part of somebody's game, so nothing is left behind in it

from graphloc.cli import main  # noqa: E402

sys.exit(main())
