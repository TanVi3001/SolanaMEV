#!/usr/bin/env python3
"""Backward-compatible launcher for the tracked M2-01 evidence analyzer."""
from pathlib import Path
import runpy

implementation = Path(__file__).resolve().parent / "evidence/m2-01/alpenglow-vote-decomposition/alpenglow_vote_decomposition.py"
runpy.run_path(str(implementation), run_name="__main__")
