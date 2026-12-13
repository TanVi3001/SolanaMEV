"""Parallel map with one plain subprocess per item.

multiprocessing pools need named semaphores in /dev/shm. On the HPC node these vanished while jobs were
running (378334 stalled, 379393 broke its pool), so workers here share nothing: JSON in, JSON file out.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _call(script: str, func: str, job) -> dict:
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "r.json"
        p = subprocess.run([sys.executable, __file__, script, func, str(out)], input=json.dumps(job), text=True,
                           encoding="utf-8", stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if p.returncode or not out.is_file():
            raise RuntimeError(f"worker exit {p.returncode}: {(p.stderr or '')[-1500:]}")
        return json.loads(out.read_text(encoding="utf-8"))


def proc_map(script: str, func: str, jobs: list, workers: int, keep_errors: bool = False):
    """Yield (job, result) in input order; with keep_errors an exception object replaces the result."""
    def safe(j):
        try:
            return _call(script, func, j)
        except Exception as e:  # noqa: BLE001
            if not keep_errors:
                raise
            return e
    ex = ThreadPoolExecutor(workers)
    try:
        yield from zip(jobs, ex.map(safe, jobs))
    finally:
        ex.shutdown(wait=True, cancel_futures=True)


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("worker_module", sys.argv[1])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["worker_module"] = mod
    spec.loader.exec_module(mod)
    res = getattr(mod, sys.argv[2])(tuple(json.load(sys.stdin)))
    Path(sys.argv[3]).write_text(json.dumps(res), encoding="utf-8")
