#!/usr/bin/env python3
"""Fetch full transactions by signature from the public Solana RPC (jsonParsed), resumable. Sends signatures only.
Args: signatures.txt out.jsonl. One line per signature: {"sig","tx"} with tx null if the node does not have it."""
import json, os, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
U = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"); L = threading.Lock(); out = sys.argv[2]
S = list(dict.fromkeys(open(sys.argv[1]).read().split())); done = {json.loads(l)["sig"] for l in open(out)} if os.path.exists(out) else set(); F = open(out, "a")
def one(s):
    q = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getTransaction", "params": [s, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]}).encode()
    for k in range(8):
        try:
            x = json.loads(urllib.request.urlopen(urllib.request.Request(U, q, {"Content-Type": "application/json", "User-Agent": "research"}), timeout=40).read())
            if "error" not in x:
                with L: F.write(json.dumps({"sig": s, "tx": x["result"]}) + "\n"); F.flush()
                time.sleep(.5); return 1
        except Exception: pass
        time.sleep(2 * (k + 1))
    return 0
with ThreadPoolExecutor(2) as ex: r = list(ex.map(one, [s for s in S if s not in done]))
print("wanted", len(S), "already", len(done), "new", sum(r), "failed", len(r) - sum(r))
