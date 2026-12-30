"""M4-01: Leader x Epoch panel builder for SolanaMEV causal analysis (RQ2).

Constructs the canonical leader x epoch panel with:
- Primary outcome Y = sandwich_count / (eligible_swaps / 10_000)
- Separate `all` and `retail` outcomes (retail = non-bot wallets from M5)
- Verified SIMD-0525 slot-time regime (400, 350, 300, 250, 200 ms)
- Explicit Alpenglow mixed-epoch flag for e1064 (5,000 pre-handoff slots)
- Explicit BAM status handling: unknown BAM status is kept None/unknown,
  never coerced to 0 (control).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

PANEL_VERSION = "m4-01-panel-v1.0.0"

# Verified SIMD-0525 effect epochs from protocol-timeline-20261113.json
def slot_time_ms_for_epoch(epoch: int) -> int:
    if epoch < 1020:
        return 400
    if epoch < 1024:
        return 350
    if epoch < 1037:
        return 300
    if epoch < 1053:
        return 250
    return 200


def period_label_for_epoch(epoch: int) -> str:
    """Map epoch to the 6 protocol periods P1..P6."""
    if epoch < 1020:
        return "P1"  # 400 ms baseline / pre-SIMD-0525
    if epoch < 1024:
        return "P2"  # 350 ms
    if epoch < 1037:
        return "P3"  # 300 ms
    if epoch < 1053:
        return "P4"  # 250 ms
    if epoch < 1064:
        return "P5"  # 200 ms pre-Alpenglow
    return "P6"      # 200 ms Alpenglow (e1064+)


@dataclass(frozen=True)
class LeaderEpochRow:
    leader_id: str
    epoch: int
    period: str
    slot_time_ms: int
    is_alpenglow_mixed_epoch: bool
    stake_lamports: int
    bam_connected: bool | None        # None = unknown (never coerce to False)
    first_bam_epoch: int | None       # Verified first-treated epoch, or None
    eligible_swaps_all: int
    eligible_swaps_retail: int
    sandwiches_same_slot: int
    sandwiches_cross_slot: int
    sandwiches_evasive: int
    sandwiches_retail_total: int
    snipe_first_slot_pct: float | None
    log_volume: float
    sol_volatility: float
    new_launchpad_tokens: int

    @property
    def sandwiches_total(self) -> int:
        return self.sandwiches_same_slot + self.sandwiches_cross_slot + self.sandwiches_evasive

    @property
    def y_all_per_10k(self) -> float | None:
        if self.eligible_swaps_all <= 0:
            return None
        return (self.sandwiches_total / self.eligible_swaps_all) * 10_000.0

    @property
    def y_retail_per_10k(self) -> float | None:
        if self.eligible_swaps_retail <= 0:
            return None
        return (self.sandwiches_retail_total / self.eligible_swaps_retail) * 10_000.0

    @property
    def y_same_per_10k(self) -> float | None:
        if self.eligible_swaps_all <= 0:
            return None
        return (self.sandwiches_same_slot / self.eligible_swaps_all) * 10_000.0

    @property
    def y_cross_per_10k(self) -> float | None:
        if self.eligible_swaps_all <= 0:
            return None
        return (self.sandwiches_cross_slot / self.eligible_swaps_all) * 10_000.0

    @property
    def y_evasive_per_10k(self) -> float | None:
        if self.eligible_swaps_all <= 0:
            return None
        return (self.sandwiches_evasive / self.eligible_swaps_all) * 10_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "y_all_per_10k": self.y_all_per_10k,
            "y_retail_per_10k": self.y_retail_per_10k,
        }


def build_leader_epoch_panel(raw_rows: list[dict[str, Any]]) -> list[LeaderEpochRow]:
    """Validate and construct canonical LeaderEpochRow records."""
    panel: list[LeaderEpochRow] = []
    seen: set[tuple[str, int]] = set()
    for r in raw_rows:
        leader_id = str(r["leader_id"])
        epoch = int(r["epoch"])
        if (leader_id, epoch) in seen:
            raise ValueError(f"duplicate (leader_id, epoch) key: {(leader_id, epoch)}")
        seen.add((leader_id, epoch))
        panel.append(
            LeaderEpochRow(
                leader_id=leader_id,
                epoch=epoch,
                period=period_label_for_epoch(epoch),
                slot_time_ms=slot_time_ms_for_epoch(epoch),
                is_alpenglow_mixed_epoch=(epoch == 1064),
                stake_lamports=int(r.get("stake_lamports", 0)),
                bam_connected=r.get("bam_connected"),
                first_bam_epoch=int(r["first_bam_epoch"]) if r.get("first_bam_epoch") is not None else None,
                eligible_swaps_all=int(r.get("eligible_swaps_all", 0)),
                eligible_swaps_retail=int(r.get("eligible_swaps_retail", 0)),
                sandwiches_same_slot=int(r.get("sandwiches_same_slot", 0)),
                sandwiches_cross_slot=int(r.get("sandwiches_cross_slot", 0)),
                sandwiches_evasive=int(r.get("sandwiches_evasive", 0)),
                sandwiches_retail_total=int(r.get("sandwiches_retail_total", 0)),
                snipe_first_slot_pct=float(r["snipe_first_slot_pct"]) if r.get("snipe_first_slot_pct") is not None else None,
                log_volume=float(r.get("log_volume", 0.0)),
                sol_volatility=float(r.get("sol_volatility", 0.0)),
                new_launchpad_tokens=int(r.get("new_launchpad_tokens", 0)),
            )
        )
    panel.sort(key=lambda x: (x.epoch, x.leader_id))
    return panel
