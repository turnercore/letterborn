"""Python loads this first when a test puts this folder on PYTHONPATH."""

import conftest
from penpal import hand, world

hand.draw_lines, world._get = conftest.scribble, conftest.get
