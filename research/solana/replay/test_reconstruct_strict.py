import json, unittest
from m6_reconstruct_strict import out, rebuild

def make(bad=None, gap=False):
    r = {"S": 10**12, "T": 5 * 10**13}; evs = []; txs = {}
    for i, (a, b, d, t) in enumerate([("S", "T", 10**10, "atk"), ("S", "T", 2 * 10**10, "v"), ("T", "S", 4 * 10**11, "atk"), ("T", "S", 10**11, "w")]):
        o = int(out(r[a], r[b], d, .9975)); o = int(o * 1.01) if bad == i else o; p = dict(r); r[a] += d; r[b] -= o
        f = lambda q: json.dumps([{"accountIndex": j, "mint": m, "owner": "P", "uiTokenAmount": {"amount": str(q[m])}} for j, m in enumerate("ST")])
        evs.append(dict(signature=str(i), token_in=a, token_out=b, amount_in=d, amount_out=o, trader=t, fee_payer=t)); txs[str(i)] = {"pre_token_balances_json": f(p), "post_token_balances_json": f(r)}
        if gap: r["S"] += 7
    return evs, txs

class T(unittest.TestCase):
    def test_recovers_pool(self):
        s, r = rebuild(*make()); self.assertEqual(s, "ok"); self.assertLess(r["max_error"], 1e-6); self.assertEqual(len(r["heldout_errors"]), 2)
    def test_wrong_output_is_seen(self): self.assertGreater(rebuild(*make(bad=1))[1]["max_error"], .005)
    def test_missing_trade_is_seen(self): self.assertEqual(rebuild(*make(gap=True))[0], "balances_do_not_chain")

if __name__ == "__main__": unittest.main()
