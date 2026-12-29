"""Lets the tests here and in fault/ import private_fixtures.py and printed_answers.py."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
