"""M5-01 (J3): Temporal Heterogeneous Graph builder for Solana bot fingerprinting.

Node types (5): wallet, program, pool, tip_account, funder
Directed temporal edge types (4):
  - (wallet, invoke, program)
  - (wallet, swap, pool)
  - (wallet, tip, tip_account)
  - (funder, fund, wallet)
Per-wallet sequential action features: [delta_slot, tx_index_norm, log_fee, is_failed].
Supports ablations by dropping `tip` or `fund` edge types cleanly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

GRAPH_VERSION = "m5-01-j3-hetero-graph-v1.0.0"

NODE_TYPES = ("wallet", "program", "pool", "tip_account", "funder")
EDGE_TYPES = (
    ("wallet", "invoke", "program"),
    ("wallet", "swap", "pool"),
    ("wallet", "tip", "tip_account"),
    ("funder", "fund", "wallet"),
)


@dataclass
class TemporalHeteroGraph:
    node_to_idx: dict[str, dict[str, int]] = field(
        default_factory=lambda: {nt: {} for nt in NODE_TYPES}
    )
    edges: dict[tuple[str, str, str], list[tuple[int, int, int, float]]] = field(
        default_factory=lambda: {et: [] for et in EDGE_TYPES}
    )  # (src_idx, dst_idx, slot, weight)
    wallet_sequences: dict[int, list[list[float]]] = field(default_factory=dict)

    def _get_or_add(self, ntype: str, raw_id: str) -> int:
        tbl = self.node_to_idx[ntype]
        if raw_id not in tbl:
            tbl[raw_id] = len(tbl)
        return tbl[raw_id]

    def add_interaction(
        self,
        *,
        wallet: str,
        slot: int,
        tx_index: int,
        fee_lamports: int,
        is_failed: bool,
        program_ids: list[str] | None = None,
        pool: str | None = None,
        tip_account: str | None = None,
        tip_lamports: int = 0,
        funder: str | None = None,
        fund_lamports: int = 0,
        drop_tip_edges: bool = False,
        drop_fund_edges: bool = False,
    ) -> None:
        w_idx = self._get_or_add("wallet", wallet)
        seq = self.wallet_sequences.setdefault(w_idx, [])
        prev_slot = int(seq[-1][4]) if seq else slot
        delta_slot = max(0, slot - prev_slot)
        seq.append([
            float(delta_slot),
            float(tx_index) / 2000.0,
            math.log1p(max(0, fee_lamports)),
            1.0 if is_failed else 0.0,
            float(slot),
        ])

        for pid in program_ids or []:
            p_idx = self._get_or_add("program", pid)
            self.edges[("wallet", "invoke", "program")].append((w_idx, p_idx, slot, 1.0))

        if pool:
            pl_idx = self._get_or_add("pool", pool)
            self.edges[("wallet", "swap", "pool")].append((w_idx, pl_idx, slot, 1.0))

        if tip_account and not drop_tip_edges:
            t_idx = self._get_or_add("tip_account", tip_account)
            self.edges[("wallet", "tip", "tip_account")].append(
                (w_idx, t_idx, slot, math.log1p(max(0, tip_lamports)))
            )

        if funder and not drop_fund_edges:
            f_idx = self._get_or_add("funder", funder)
            self.edges[("funder", "fund", "wallet")].append(
                (f_idx, w_idx, slot, math.log1p(max(0, fund_lamports)))
            )

    def summary(self) -> dict[str, Any]:
        return {
            "graph_version": GRAPH_VERSION,
            "node_counts": {nt: len(self.node_to_idx[nt]) for nt in NODE_TYPES},
            "edge_counts": {"__".join(et): len(self.edges[et]) for et in EDGE_TYPES},
            "wallets_with_sequences": len(self.wallet_sequences),
        }
