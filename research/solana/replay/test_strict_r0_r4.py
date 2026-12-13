import sys, random
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.argv = sys.argv[:1]
from m6_strict_r0_r4 import batch, swap
A, B = "A", "B"; kp = {A: 0.997, B: 0.997}
def test_one_direction_is_one_swap():
    r = {A: 1e6, B: 2e6}; q = dict(r); y = batch(r, kp, [({"in": A, "out": B}, 1000), ({"in": A, "out": B}, 3000)])
    o = swap(q, kp, {"in": A, "out": B}, 4000)
    assert abs(sum(y) - o) / o < 1e-9 and abs(y[0] / 1000 - y[1] / 3000) < 1e-12 and abs(r[A] - q[A]) < 1e-3 and abs(r[B] - q[B]) < 1e-3
def test_conservation_and_uniform_price():
    rng = random.Random(1)
    for _ in range(200):
        r = {A: rng.uniform(1e5, 1e7), B: rng.uniform(1e5, 1e7)}; r0 = dict(r)
        o = [({"in": rng.choice([A, B]), "out": None}, rng.uniform(1, 5e4)) for _ in range(rng.randint(2, 6))]
        for x, _ in o: x["out"] = B if x["in"] == A else A
        y = batch(r, kp, o)
        inA = sum(d for x, d in o if x["in"] == A); outA = sum(v for (x, d), v in zip(o, y) if x["in"] == B)
        inB = sum(d for x, d in o if x["in"] == B); outB = sum(v for (x, d), v in zip(o, y) if x["in"] == A)
        assert abs((r[A] - r0[A]) - (inA - outA)) < 1e-6 * max(1, inA) and abs((r[B] - r0[B]) - (inB - outB)) < 1e-6 * max(1, inB)
        p = [d / v if x["in"] == A else v / d for (x, d), v in zip(o, y)]
        assert max(p) / min(p) - 1 < 1e-9
        assert r[A] * r[B] >= r0[A] * r0[B] * (1 - 1e-9)
if __name__ == "__main__":
    test_one_direction_is_one_swap(); test_conservation_and_uniform_price(); print("ok")
