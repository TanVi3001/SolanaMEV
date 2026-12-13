#!/usr/bin/env python3
"""BAM status for every sampled leader that can be matched to a vote account.

validator_epoch_bam.csv.gz covers only vote accounts that were active at its snapshot, so leaders that later stopped or
changed identity were reported as unknown. This script starts from all ValidatorHistory accounts, reads the node identity
stored in each vote account, and keeps those whose identity appears in the leader map.
Limit: the identity is the one stored now. A validator that changed identity after our sample is still missed, and the
match assumes that a matched identity belonged to the same vote account at the sampled epoch.
"""
import argparse, base64, csv, gzip, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bam_history as b
ap = argparse.ArgumentParser(); ap.add_argument("--leader-map", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True); ap.add_argument("--rpc", default=b.DEFAULT_RPC_URL); a = ap.parse_args()
leaders = set(json.loads(a.leader_map.read_text()).values())
info = b.rpc_call(a.rpc, "getEpochInfo", []); panel, _ = b.build_program_account_panel(a.rpc, info)
pda = {p["vote_account"]: p["validator_history_pda"] for p in panel}; votes = list(pda); ident = {}
for i in range(0, len(votes), 100):
    r = b.rpc_call(a.rpc, "getMultipleAccounts", [votes[i:i+100], {"encoding": "base64", "dataSlice": {"offset": 0, "length": 36}}])
    for v, x in zip(votes[i:i+100], r["value"]):
        if x and x["owner"].startswith("Vote111"): ident[v] = b.b58encode(base64.b64decode(x["data"][0])[4:36])
    time.sleep(.3)
use = [v for v in votes if ident.get(v) in leaders]; rows = []
for i in range(0, len(use), 20):
    r = b.rpc_call(a.rpc, "getMultipleAccounts", [[pda[v] for v in use[i:i+20]], {"encoding": "base64", "commitment": "finalized"}])
    for v, x in zip(use[i:i+20], r["value"]):
        if not x: continue
        for ep, (bam, client, ver) in sorted(b.parse_account(v, pda[v], x, r["context"]["slot"], 736, 1085)["rows"].items()):
            rows.append({"identity_account_at_snapshot": ident[v], "vote_account": v, "epoch": ep,
                         "bam_status": {1: "connected", 0: "not_connected"}.get(bam, "unknown"), "bam_raw": bam,
                         "client_family": b.CLIENT_FAMILY_BY_ID.get(client, "" if client == 255 else f"id{client}"), "client_version": ver or ""})
    time.sleep(.3)
with gzip.open(a.out, "wt", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
n = {}
for v in use: n.setdefault(ident[v], []).append(v)
print(json.dumps({"captured_at_utc": b.utc_now(), "leaders": len(leaders), "matched": len(n), "identities_with_several_vote_accounts": sum(len(x) > 1 for x in n.values()), "rows": len(rows)}))
