#!/usr/bin/env python3
"""M5 v2.1: wallet-window dataset over several event sets, labels only from epoch bands where the strict rule beats
its chance controls (validation/M5_LABEL_BANDS.md), one worker per cluster.

Same unit, labels, features and matched sets as m5v2_build_windows.py (v1 is unchanged; its feature code is
imported). Differences:
  * several sources (--source TAG=EVENTS_DIR, --cases TAG=FILE ...); range ids become "TAG/range" so sources
    cannot collide; wid = sha1("TAG/range|wallet")[:16];
  * clusters whose epoch band did not pass are skipped entirely; the pass list is per source
    (--bands TAG=bands.json from strict_controls_by_epoch.py; --allow-bands BAND ... overrides for all sources);
  * matched negatives use a per-cluster generator seeded by (seed, cluster), so the result does not depend on
    worker order (v1 used one generator across clusters, so the 546-cluster sets differ from v1);
  * clusters are processed in parallel (subprocess per cluster, jobs/proc_map.py); each writes part files that are
    concatenated at the end into windows.parquet, sequences.parquet and matched.parquet (same columns as v1 plus
    "source" and "epoch_band").
Outputs feed m5v2_seq_extract.py / m5v2_eval_baselines.py / m5v2_dual_train.py / m5v2_t2_botneg.py unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fingerprint"))
sys.path.insert(0, str(ROOT / "validation"))
sys.path.insert(0, str(ROOT / "jobs"))

VERSION = "m5v2-windows-2.1.0"


def _wid(rid: str, w: str) -> str:
    return hashlib.sha1(f"{rid}|{w}".encode()).hexdigest()[:16]


def one_cluster(job) -> dict:
    """Worker: build windows, sequences and matched sets of one cluster; write part files; return a summary."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    import m5v2_build_windows as v1
    tag, fpath, rname, split, band, cases, main_attackers, k, seed, parts = job
    main_attackers = set(main_attackers)
    rid = f"{tag}/{rname}"
    t = pq.read_table(fpath)
    md = {kk.decode(): vv.decode() for kk, vv in (t.schema.metadata or {}).items()}
    epoch = int(md["epoch"])
    ev = t.to_pylist()
    ev.sort(key=lambda e: (e["slot"], e["tx_index"]))
    pool_busy: dict[str, int] = defaultdict(int)
    for e in ev:
        pool_busy[e["pool"]] += 1
    neighbours: dict[str, tuple[str, str]] = {}
    last: dict[tuple[int, str], dict] = {}
    for e in ev:
        kk = (e["slot"], e["pool"])
        pv = last.get(kk)
        neighbours[e["signature"]] = (pv["trader"] if pv else "", "")
        if pv:
            neighbours[pv["signature"]] = (neighbours[pv["signature"]][0], e["trader"])
        last[kk] = e
    by_w: dict[str, list[dict]] = defaultdict(list)
    for e in ev:
        by_w[e["trader"]].append(e)
    by_att: dict[str, list[dict]] = defaultdict(list)
    for c in cases:
        by_att[c["attacker"]].append(c)
    win_rows, seq_by, pos_ids, neg_pool = [], defaultdict(list), [], defaultdict(list)
    for w, rows in by_w.items():
        cs = by_att.get(w, [])
        tiers = {c["tier"] for c in cs}
        label = "pos" if v1.MAIN in tiers else ("amb" if (cs or w in main_attackers) else "neg")
        legs = {s for c in cs for s in c["entry_sigs"] + c["exit_sigs"]}
        masked = [x for x in rows if x["signature"] not in legs]
        wid = _wid(rid, w)
        ff = v1.feats(rows, pool_busy, neighbours)
        fm = v1.feats(masked, pool_busy, neighbours)
        row = {"wid": wid, "range": rid, "source": tag, "split": split, "epoch": epoch, "epoch_band": band,
               "wallet": w, "label": label, "n_main_cases": sum(c["tier"] == v1.MAIN for c in cs),
               "n_other_cases": sum(c["tier"] != v1.MAIN for c in cs), "n_masked_legs": len(rows) - len(masked),
               "act_bin": v1.act_bin(len(masked))}
        row.update({"f_" + kk: float(ff.get(kk, math.nan)) for kk in v1.FEAT_KEYS})
        row.update({"m_" + kk: float(fm.get(kk, math.nan)) for kk in v1.FEAT_KEYS})
        win_rows.append(row)
        for x in rows:
            seq_by[wid].append({"wid": wid, "slot": x["slot"], "tx_index": x["tx_index"], "pool": x["pool"],
                                "product": x["product"], "buy": x["token_in"] == v1.SOL,
                                "sol_amt": int(x["amount_in"]) if x["token_in"] == v1.SOL else
                                (int(x["amount_out"]) if x["token_out"] == v1.SOL else 0),
                                "fee": x["fee_lamports"], "n_legs": x["n_legs"], "is_leg": x["signature"] in legs})
        if label == "pos":
            pos_ids.append((wid, row["act_bin"]))
        elif label == "neg":
            neg_pool[row["act_bin"]].append(wid)
    rng = np.random.default_rng([seed, int(hashlib.sha1(rid.encode()).hexdigest()[:12], 16)])
    matched, seq_rows = [], []
    for wid, b in pos_ids:
        cand = neg_pool.get(b, [])
        pick = list(rng.choice(cand, size=min(k, len(cand)), replace=False)) if cand else []
        matched.append({"set": wid, "wid": wid, "label": 1, "range": rid, "split": split, "n_neg_available": len(cand)})
        matched += [{"set": wid, "wid": str(p), "label": 0, "range": rid, "split": split,
                     "n_neg_available": len(cand)} for p in pick]
        seq_rows += [x for kk in [wid] + pick for x in seq_by[kk]]
    stem = hashlib.sha1(rid.encode()).hexdigest()[:16]
    parts = Path(parts)
    if win_rows:
        pq.write_table(pa.Table.from_pylist(win_rows), parts / f"w_{stem}.parquet")
    if seq_rows:
        pq.write_table(pa.Table.from_pylist(seq_rows), parts / f"s_{stem}.parquet")
    if matched:
        pq.write_table(pa.Table.from_pylist(matched), parts / f"m_{stem}.parquet")
    lab = Counter(f"{split}/{r['label']}" for r in win_rows)
    pos = [r for r in win_rows if r["label"] == "pos"]
    return {"range": rid, "band": band, "windows": len(win_rows), "labels": dict(lab),
            "pos": [{"wallet": r["wallet"], "empty": r["m_n_swaps"] == 0} for r in pos],
            "sets_short": sum(1 for m in matched if m["label"] == 1 and m["n_neg_available"] < k)}


def concat(parts: Path, prefix: str, out: Path) -> int:
    import pyarrow as pa
    import pyarrow.parquet as pq
    fs = sorted(parts.glob(f"{prefix}_*.parquet"))
    if not fs:
        return 0
    schema = pa.unify_schemas([pq.read_schema(f) for f in fs])
    n = 0
    with pq.ParquetWriter(out, schema) as wr:
        for f in fs:
            t = pq.read_table(f)
            t = t.cast(schema) if t.schema != schema else t
            wr.write_table(t)
            n += t.num_rows
    return n


def kv(items: list[str]) -> list[tuple[str, str]]:
    out = []
    for s in items:
        if "=" not in s:
            raise SystemExit(f"expected TAG=PATH, got {s}")
        a, b = s.split("=", 1)
        out.append((a, b))
    return out


def main() -> int:
    from proc_map import proc_map
    from strict_controls_by_epoch import band_of
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", nargs="+", required=True, help="TAG=EVENTS_DIR (dir with manifest.json, dev/, holdout/)")
    ap.add_argument("--cases", nargs="+", required=True, help="TAG=cases.jsonl (repeat per file)")
    ap.add_argument("--bands", nargs="*", default=[], help="TAG=bands.json from strict_controls_by_epoch.py")
    ap.add_argument("--allow-bands", nargs="*", default=None, help="explicit list, overrides --bands")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--k", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261214)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="first N clusters per source (testing only)")
    a = ap.parse_args()
    t0 = time.time()
    sources = dict(kv(a.source))
    bands_files = dict(kv(a.bands))
    if a.allow_bands is not None:
        allowed_by = {t: set(a.allow_bands) for t in sources}
    else:
        missing = set(sources) - set(bands_files)
        if missing:
            raise SystemExit(f"no --bands for sources {sorted(missing)} (or give --allow-bands)")
        allowed_by = {t: set(json.loads(Path(bands_files[t]).read_text())["pass_bands"]) for t in sources}
    cases_by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    cases_files = defaultdict(list)
    for tag, p in kv(a.cases):
        if tag not in sources:
            raise SystemExit(f"cases for unknown source {tag}")
        cases_files[tag].append(p)
        with open(p, encoding="utf-8") as fh:
            for l in fh:
                if l.strip():
                    c = json.loads(l)
                    cases_by[(tag, c["range"])].append(c)
    jobs, skipped = [], Counter()
    for tag, d in sources.items():
        man = json.loads((Path(d) / "manifest.json").read_text())
        rs = man["ranges"][: a.limit] if a.limit else man["ranges"]
        for r in rs:
            f = Path(d) / r["file"]
            import pyarrow.parquet as pq
            epoch = int(pq.read_schema(f).metadata[b"epoch"].decode())
            band = band_of(epoch)
            if band not in allowed_by[tag]:
                skipped[f"{tag}:{band}"] += 1
                continue
            jobs.append([tag, str(f), r["range"], r["split"], band])
    kept = {(j[0], j[2]) for j in jobs}
    main_attackers = sorted({c["attacker"] for key, cs in cases_by.items() if key in kept
                             for c in cs if c["tier"] == "same_slot_adjacent"})
    a.out.mkdir(parents=True, exist_ok=True)
    parts = a.out / "_parts"
    if parts.exists():
        raise SystemExit(f"{parts} exists from an earlier run; remove it first")
    parts.mkdir()
    full = [j + [cases_by.get((j[0], j[2]), []), main_attackers, a.k, a.seed, str(parts)] for j in jobs]
    summ, done = [], 0
    for _, r in proc_map(__file__, "one_cluster", full, a.workers):
        summ.append(r)
        done += 1
        if done % 200 == 0:
            print(f"{done}/{len(full)} clusters, {time.time() - t0:.0f}s", flush=True)
    # combined manifest so m5v2_seq_extract.py --events <out>/events_index finds every cluster by its new range id
    (a.out / "events_index").mkdir(exist_ok=True)
    (a.out / "events_index" / "manifest.json").write_text(json.dumps(
        {"version": VERSION, "ranges": [{"range": f"{j[0]}/{j[2]}", "file": str(Path(j[1]).resolve()), "split": j[3]}
                                        for j in jobs]}, indent=0))
    n_w = concat(parts, "w", a.out / "windows.parquet")
    n_s = concat(parts, "s", a.out / "sequences.parquet")
    n_m = concat(parts, "m", a.out / "matched.parquet")
    shutil.rmtree(parts)
    lab = Counter()
    for r in summ:
        lab.update(r["labels"])
    pos = [p for r in summ for p in r["pos"]]
    meta = {"version": VERSION, "seed": a.seed, "k": a.k, "allowed_bands": {t: sorted(v) for t, v in allowed_by.items()},
            "clusters_used": len(jobs), "clusters_skipped_by_band": dict(skipped),
            "clusters_by_band": dict(Counter(r["range"].split("/")[0] + ":" + r["band"] for r in summ)),
            "sources": {t: {"events": d, "manifest_sha256": hashlib.sha256((Path(d) / "manifest.json").read_bytes()).hexdigest(),
                            "cases_sha256": {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in cases_files[t]}}
                        for t, d in sources.items()},
            "bands_files": {t: {"path": b, "sha256": hashlib.sha256(Path(b).read_bytes()).hexdigest()}
                            for t, b in bands_files.items()},
            "windows": n_w, "sequence_rows": n_s, "matched_rows": n_m,
            "labels": dict(sorted(lab.items())), "pos_windows": len(pos),
            "pos_windows_empty_after_mask": sum(p["empty"] for p in pos), "pos_wallets": len({p["wallet"] for p in pos}),
            "matched_sets_with_fewer_than_k": sum(r["sets_short"] for r in summ), "seconds": round(time.time() - t0)}
    (a.out / "build_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
