"""Score swap extractors v1 and v2 against raw-block ground truth on retained local ranges."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "detection"), str(ROOT / "validation")]
from raw_swap_truth import LAYOUTS, PUMP_CURVE, load_truth  # noqa: E402
import swap_extractor as v1  # noqa: E402
import swap_extractor_v2 as v2  # noqa: E402

DEV_EPOCHS = {835, 1020}  # every design choice was made on these; the rest is held out
# v2.0.1 fixed slot ordering after the hold-out exposed it, so it is also scored on slots never
# used before: the first 300 slots of the 2,000-slot epoch-1064 pilot.
FRESH = ("data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z", 459648000, 459648300)


def ranges() -> list[tuple[int, Path, Path]]:
    d = ROOT / "data/derived"
    found = [p for p in d.glob("j1_ranges/plan=*/**/range=*/") if ".staging" not in str(p)]
    found += [d / "epoch=1020/slot_range=440640000-440640127/run=m2-01-boundary-r2-resume4-20261114",
              d / "epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114"]
    import pyarrow.parquet as pq
    out = []
    for p in sorted(found):
        raw = pq.read_table(p / "swaps.parquet", columns=["raw_block_path"])["raw_block_path"][0].as_py()
        out.append((int(re.search(r"epoch=(\d+)", str(p))[1]), p, ROOT / Path(raw).parent))
    return out


def fresh_subset(tmp: Path) -> tuple[Path, Path]:
    """Write the slots of FRESH to a scratch range, keeping the original row order."""
    import shutil

    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    src, lo, hi = ROOT / FRESH[0], FRESH[1], FRESH[2]
    out, raw = tmp / "range", tmp / "blocks"
    out.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)
    for n in ("transactions", "swaps"):
        pf, w = pq.ParquetFile(src / f"{n}.parquet"), None
        drop = {"log_messages_json", "pre_balances_lamports_json", "post_balances_lamports_json"}
        cols = [x for x in pf.schema_arrow.names if x not in drop]
        for b in pf.iter_batches(batch_size=10_000, columns=cols):
            m = pc.and_(pc.greater_equal(b["slot"], lo), pc.less(b["slot"], hi))
            b = b.filter(m)
            w = w or pq.ParquetWriter(out / f"{n}.parquet", b.schema)
            if b.num_rows:
                w.write_batch(b)
        w.close()
    blocks = ROOT / "data/raw/epoch=1064/slot_range=459648000-459649999/blocks"
    for f in blocks.glob("*.json.gz"):
        if lo <= int(re.search(r"(\d+)\.json", f.name)[1]) < hi:
            shutil.copy2(f, raw / f.name)
    return out, raw


def score(rd: Path, raw: Path) -> Counter:
    truth = load_truth(raw)
    legs, st = v2.extract_legs_from_range_dir(rd)
    old, _ = v1.extract_swaps_from_range_dir(rd)
    c: Counter = Counter()
    c["truth_tx"] = sum(bool(t["pools"]) for t in truth.values())
    c["truth_curve_trades"] = sum(t["curve"] for t in truth.values())
    c["truth_unresolved_tx"] = sum(t["unresolved"] > 0 for t in truth.values())
    got = defaultdict(list)
    for e, i in legs:
        got[e.signature].append((e, i))
    used, cid, rid = set(), defaultdict(Counter), defaultdict(Counter)
    for sig, t in truth.items():
        for pool, r in t["pools"].items():
            ven = r["venue"]
            c["truth_legs"] += 1
            c["truth_legs:" + ven] += 1
            if r["d_a"] * r["d_b"] >= 0:
                c["truth_not_observable_net"] += 1
                continue
            up, dn = ("a", "b") if r["d_a"] > 0 else ("b", "a")
            want = (r["mint_" + up], abs(r["d_" + up]), r["mint_" + dn], abs(r["d_" + dn]))
            for j, (e, i) in enumerate(got.get(sig, ())):
                if (sig, j) in used or i.vault_owner != r["owner_a"]:
                    continue
                if (e.token_in, e.token_out) != (want[0], want[2]):
                    continue
                used.add((sig, j))
                c["recovered"] += 1
                c["recovered:" + ven] += 1
                c["amount_exact"] += int((e.amount_in, e.amount_out) == (want[1], want[3]))
                c["amount_matches_transfers"] += int((e.amount_in, e.amount_out) == (abs(r["t_" + up]), abs(r["t_" + dn])))
                c["pool_address_exact"] += int(e.pool == pool)
                c["trader_is_signer"] += int(e.trader in t["signers"])
                if e.pool.startswith("auth:"):
                    c["shared_tracked"] += 1
                elif e.pool != pool:
                    c["pool_address_wrong"] += 1
                if i.vault_owner in v2.SHARED_AUTHORITIES:
                    cid[e.pool][pool] += 1
                    rid[pool][e.pool] += 1
                break
    for x in cid.values():
        c["shared_legs"] += sum(x.values())
        c["shared_id_mixes_pools_legs"] += sum(x.values()) - max(x.values())
    c["shared_true_pools"], c["shared_ids"] = len(rid), len(cid)
    c["shared_legs_outside_main_id"] = sum(sum(x.values()) - max(x.values()) for x in rid.values())
    known = {r["owner_a"] for t in truth.values() for r in t["pools"].values()}
    for sig, ev in got.items():
        for j, (e, i) in enumerate(ev):
            c["v2_legs"] += 1
            if (sig, j) in used:
                continue
            t = truth.get(sig)
            if i.vault_owner in known:
                c["extra_at_known_venue_unresolved_tx" if t and t["unresolved"] else "extra_at_known_venue"] += 1
            else:
                # moved only by listed AMM programs, yet never a vault there: a trader account
                by = (t or {}).get("callers", {}).get(i.vault_owner, set())
                c["extra_false_trader_account" if by and by <= set(LAYOUTS) | {PUMP_CURVE, "direct"} else "extra_unlisted_program"] += 1
    sig_truth = {s for s, t in truth.items() if t["pools"]}
    c["v2_truth_tx_hit"] = len(sig_truth & set(got))
    c["v1_events"] = len(old)
    c["v1_truth_tx_hit"] = len(sig_truth & {e.signature for e in old})
    c["v1_pool_filled"] = sum(bool(e.pool) for e in old)
    c["v1_pool_correct"] = sum(bool(e.pool) and e.pool in truth.get(e.signature, {"pools": {}})["pools"] for e in old)
    for k in ("curve_only_native_sol", "dex_tx_without_leg", "shared_authority_unmatched",
              "opposite_delta_wallet_skipped", "out_of_order_rows", "legs_multi_hop", "trading_account_legs_dropped", "dex_transactions"):
        c["st_" + k] = st.get(k, 0)
    return c


def rates(c: Counter) -> dict[str, float]:
    f = lambda a, b: round(100 * a / b, 2) if b else None  # noqa: E731
    obs = c["truth_legs"] - c["truth_not_observable_net"]
    return {
        "leg_recall_pct": f(c["recovered"], c["truth_legs"]),
        "leg_recall_observable_pct": f(c["recovered"], obs),
        "amount_exact_pct": f(c["amount_exact"], c["recovered"]),
        "amount_matches_transfer_instructions_pct": f(c["amount_matches_transfers"], c["recovered"]),
        "precision_at_known_venues_pct": f(c["recovered"], c["recovered"] + c["extra_at_known_venue"] + c["extra_at_known_venue_unresolved_tx"]),
        "precision_lower_if_all_unlisted_wrong_pct": f(c["recovered"], c["v2_legs"]),
        "precision_excluding_unlisted_programs_pct": f(c["recovered"], c["v2_legs"] - c["extra_unlisted_program"]),
        "pool_address_exact_pct": f(c["pool_address_exact"], c["recovered"]),
        "shared_pool_id_purity_pct": f(c["shared_legs"] - c["shared_id_mixes_pools_legs"], c["shared_legs"]),
        "shared_pool_main_id_share_pct": f(c["shared_legs"] - c["shared_legs_outside_main_id"], c["shared_legs"]),
        "trader_is_signer_pct": f(c["trader_is_signer"], c["recovered"]),
        "tx_recall_v1_pct": f(c["v1_truth_tx_hit"], c["truth_tx"]),
        "tx_recall_v2_pct": f(c["v2_truth_tx_hit"], c["truth_tx"]),
        "recall_by_venue_pct": {k[11:]: f(c["recovered:" + k[11:]], c[k]) for k in sorted(c) if k.startswith("truth_legs:")},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("dev", "holdout", "fresh", "all"), default="dev")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--tmp", type=Path, help="Scratch folder for the fresh subset")
    a = ap.parse_args()
    tot: dict[str, Counter] = {"dev": Counter(), "holdout": Counter(), "fresh": Counter()}
    per = []
    todo = ranges() if a.set != "fresh" else []
    if a.set == "fresh":
        rd, raw = fresh_subset(a.tmp)
        c = score(rd, raw)
        tot["fresh"] += c
        per.append({"epoch": 1064, "set": "fresh", "range": FRESH, "counts": dict(c), "rates": rates(c)})
    for ep, rd, raw in todo:
        s = "dev" if ep in DEV_EPOCHS else "holdout"
        if a.set not in ("all", s):
            continue
        with ProcessPoolExecutor(1) as ex:  # one process per range returns its memory to the system
            c = ex.submit(score, rd, raw).result()
        tot[s] += c
        per.append({"epoch": ep, "set": s, "range": rd.relative_to(ROOT).as_posix(), "counts": dict(c), "rates": rates(c)})
        print(ep, s, rates(c), flush=True)
    res = {"extractor_version": v2.EXTRACTOR_VERSION, "scope": "Local pilot ranges with retained raw blocks; not the Tier-A/B population.",
           "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
                      ("detection/swap_extractor_v2.py", "validation/raw_swap_truth.py", "validation/validate_swap_extractor_v2.py")},
           "pooled": {k: {"counts": dict(v), "rates": rates(v)} for k, v in tot.items() if v}, "ranges": per}
    print(json.dumps(res["pooled"], indent=1))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
