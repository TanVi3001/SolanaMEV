"""Convert m5_graph_bundle.json.gz into compact arrays (no model code)."""
import gzip, json, sys, numpy as np
b = json.loads(gzip.open(sys.argv[1], 'rb').read())
W = b["node_to_idx"]["wallet"]; n = len(W)
names = [""] * n
for w, i in W.items(): names[i] = w
y = np.array([int(b["wallet_labels"][w]) for w in names], np.int8)
mn = np.array([int(b["wallet_min_slot"][w]) for w in names], np.int64)
mx = np.array([int(b["wallet_max_slot"][w]) for w in names], np.int64)
ne = np.array([len(b["wallet_epochs"][w]) for w in names], np.int16)
seq = b["wallet_sequences"]; ptr = np.zeros(n + 1, np.int64); rows = []
for i in range(n):
    r = seq.get(str(i), []); rows.extend(r); ptr[i + 1] = ptr[i] + len(r)
rows = np.array(rows, np.float64)
E = np.array([e[:3] for e in b["edges"]["wallet__swap__pool"]], np.int64)
pools = b["node_to_idx"]["pool"]; pnames = [""] * len(pools)
for p, i in pools.items(): pnames[i] = p
np.savez_compressed(sys.argv[2], y=y, min_slot=mn, max_slot=mx, n_epochs=ne, seq_ptr=ptr, seq_rows=rows,
                    pool_edges=E, wallet=np.array(names), pool=np.array(pnames),
                    program=np.array(list(b["node_to_idx"]["program"])))
print(n, y.sum(), rows.shape, E.shape)
