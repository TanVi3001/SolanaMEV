"""Copy the Tier A J1 outputs from the private Kaggle worker notebooks (standard library only).

The token file is passed by path and never printed. Files are written to <name>.part, checked
against the announced length, then renamed; finished files are skipped, so a rerun resumes.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

API = "https://www.kaggle.com/api/v1/kernels/output"


def listing(user: str, auth: str, slug: str) -> dict[str, str]:
    files, token = {}, ""
    while True:
        q = {"userName": user, "kernelSlug": slug, "pageSize": 200}
        if token:
            q["pageToken"] = token
        req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(q)}", headers={"Authorization": f"Basic {auth}"})
        for k in range(8):  # connections from the cluster sometimes hang
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.load(r)
                break
            except OSError as e:
                if k == 7 or getattr(e, "code", 0) in (401, 403, 404):
                    raise
                time.sleep(3 * (k + 1))
        for f in d.get("files") or []:
            files[f.get("fileName") or f.get("fileNameNullable")] = f["url"]
        token = d.get("nextPageToken") or d.get("nextPageTokenNullable") or ""
        if not token:
            return files


def safe_target(root: Path, name: str) -> Path:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"unsafe path {name!r}")
    return root.joinpath(*p.parts)


def get(user: str, auth: str, slug: str, name: str, url: str, dst: Path) -> dict:
    """Presigned urls expire, so a failed attempt asks for a fresh one."""
    ok = dst.with_name(dst.name + ".ok.json")
    if dst.is_file() and ok.is_file():
        rec = json.loads(ok.read_text())
        if dst.stat().st_size == rec["bytes"]:
            return rec
    dst.parent.mkdir(parents=True, exist_ok=True)
    part, err = dst.with_name(dst.name + ".part"), None
    for k in range(15):
        try:
            h, n = hashlib.sha256(), 0
            with urllib.request.urlopen(url, timeout=25) as r, part.open("wb") as f:
                want = r.headers.get("Content-Length")
                while b := r.read(1 << 20):
                    f.write(b); h.update(b); n += len(b)
            if want is not None and int(want) != n:
                raise OSError(f"short read {n}/{want}")
            part.replace(dst)
            rec = {"worker": slug, "file": name, "bytes": n, "length_checked": want is not None, "sha256": h.hexdigest()}
            ok.write_text(json.dumps(rec))
            print(f"{time.strftime('%H:%M:%S')} {slug[-3:]} {n:>12} {name[-70:]}", flush=True)
            return rec
        except Exception as e:  # network errors are retried; the last one is raised without the url
            err = type(e).__name__ + (f" {e.code}" if hasattr(e, "code") else "")
            time.sleep(2 * (k + 1))
            try:
                url = listing(user, auth, slug)[name]
            except Exception:
                pass
    raise RuntimeError(f"{slug}/{name}: {err}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--token-file", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", default="1-10")
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--list-only", action="store_true")
    a = ap.parse_args()
    t = json.loads(a.token_file.read_text())
    user, auth = t["username"], base64.b64encode(f"{t['username']}:{t['key']}".encode()).decode()
    lo, hi = map(int, a.workers.split("-"))
    todo = []
    for i in range(lo, hi + 1):
        slug = f"solanamev-j1-cpu-w{i}"
        fs = listing(user, auth, slug)
        print(slug, len(fs), "files,", sum(f.endswith(".parquet") for f in fs), "parquet", flush=True)
        if a.list_only and i == lo:
            print("\n".join(sorted(fs)[:40]))
        todo += [(user, auth, slug, n, u, safe_target(a.out / f"w{i}", n)) for n, u in fs.items()]
    if a.list_only:
        return 0
    recs, bad = [], []
    with ThreadPoolExecutor(a.threads) as ex:
        for f in [ex.submit(get, *x) for x in todo]:
            try:
                recs.append(f.result())
            except RuntimeError as e:
                bad.append(str(e)); print("FAILED", e, flush=True)
    (a.out / "download_manifest.json").write_text(json.dumps({"files": recs, "failed": bad}, indent=1))
    pq = [r for r in recs if r["file"].endswith(".parquet")]
    print(f"DONE files={len(recs)} parquet={len(pq)} parquet_bytes={sum(r['bytes'] for r in pq)} failed={len(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
