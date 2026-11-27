"""M3-03: Gerzon et al. (ACM IMC 2025) Jito baseline reconciliation tool.

Compares observed SolanaMEV pipeline runs against the published IMC 2025
reference benchmark (DOI 10.1145/3730567.3764493):
- Measurement window: 2025-02-09 to 2025-06-09 (120 days)
- Published sandwich count: 521,903 instances (0.038% of measured Jito bundles)
- Published victim loss: > $7.7M USD (at 2025-09-12 SOL/USD conversion rate)
- Original source: Jito Explorer API (off-ledger bundleIds; length-3 bundles)

Never tunes thresholds manually to match 521,903 and never reports paper
figures as our own observed results. Explicitly decomposes discrepancies into
data-source availability, window coverage, and heuristic scope.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

TOOL_VERSION = "m3-03-imc2025-reconcile-v1.0.0"

IMC2025_BENCHMARK = {
    "citation": "Gerzon et al., ACM IMC 2025",
    "doi": "10.1145/3730567.3764493",
    "window_start_utc": "2025-02-09",
    "window_end_utc": "2025-06-09",
    "window_days": 120,
    "approx_window_slots_at_400ms": 120 * 86_400 * 1000 // 400,  # 25,920,000
    "published_sandwich_cases": 521_903,
    "published_victim_loss_usd_lower_bound": 7_700_000.0,
    "published_fx_date": "2025-09-12",
    "published_bundle_share_pct": 0.038,
    "source_channel": "Jito Explorer API off-ledger bundleIds (length-3 bundles)",
}


@dataclass(frozen=True)
class ObservedWindowRun:
    run_label: str
    slots_observed: int
    epochs_covered: list[int]
    has_jito_bundle_api_metadata: bool
    m3_01_in_bundle_candidates: int
    m3_01_ledger_proxy_ambiguous: int
    m3_02_w4_candidates: int
    observed_victim_loss_sol: float | None = None
    sol_usd_rate_used: float | None = None


def reconcile_against_imc2025(obs: ObservedWindowRun) -> dict[str, Any]:
    """Produce a transparent discrepancy report comparing `obs` with IMC 2025."""
    ref_slots = IMC2025_BENCHMARK["approx_window_slots_at_400ms"]
    ref_cases = IMC2025_BENCHMARK["published_sandwich_cases"]
    coverage_fraction = obs.slots_observed / ref_slots if ref_slots > 0 else 0.0

    # Paper average rate per 1,000 slots over the 120-day window
    ref_cases_per_1k_slots = (ref_cases / ref_slots) * 1000.0
    obs_m301_per_1k = (obs.m3_01_in_bundle_candidates / obs.slots_observed * 1000.0) if obs.slots_observed > 0 else 0.0
    obs_m302_per_1k = (obs.m3_02_w4_candidates / obs.slots_observed * 1000.0) if obs.slots_observed > 0 else 0.0

    discrepancy_causes: list[str] = []
    if not obs.has_jito_bundle_api_metadata:
        discrepancy_causes.append(
            "MISSING_HISTORICAL_JITO_BUNDLE_API: Jito bundleIds are off-ledger and not stored in Old Faithful CARs; ledger-only M3-01 cannot reconstruct historical Jito length-3 bundle membership."
        )
    if coverage_fraction < 0.95:
        discrepancy_causes.append(
            f"PARTIAL_WINDOW_COVERAGE: Observed {obs.slots_observed:,} slots ({coverage_fraction * 100:.4f}% of ~{ref_slots:,} slots in the 120-day IMC 2025 window)."
        )
    if obs.observed_victim_loss_sol is None:
        discrepancy_causes.append(
            "VICTIM_LOSS_USD_NOT_COMPUTED: Requires full pool-state price-impact replay (M6) or decoded USD valuation across all DEXs."
        )

    reproducibility_status = (
        "FULL_WINDOW_COMPARABLE"
        if obs.has_jito_bundle_api_metadata and coverage_fraction >= 0.95
        else "PARTIAL_OR_SOURCE_LIMITED_NOT_FULL_REPLICATION"
    )

    obs_loss_usd = (
        round(obs.observed_victim_loss_sol * obs.sol_usd_rate_used, 2)
        if (obs.observed_victim_loss_sol is not None and obs.sol_usd_rate_used is not None)
        else None
    )

    return {
        "schema_version": "solanamev.m3_03.imc2025_reconciliation.v1",
        "tool_version": TOOL_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "reproducibility_status": reproducibility_status,
        "published_benchmark": IMC2025_BENCHMARK,
        "observed_run": asdict(obs),
        "normalized_comparison": {
            "window_slot_coverage_fraction": round(coverage_fraction, 8),
            "published_cases_per_1k_slots": round(ref_cases_per_1k_slots, 4),
            "observed_m301_in_bundle_per_1k_slots": round(obs_m301_per_1k, 4),
            "observed_m302_w4_ledger_per_1k_slots": round(obs_m302_per_1k, 4),
            "observed_victim_loss_usd": obs_loss_usd,
        },
        "discrepancy_causes": discrepancy_causes,
        "integrity_rule": "Published IMC 2025 numbers (521,903 cases; >$7.7M) are reference benchmarks only and are never reported as SolanaMEV observed results.",
    }


def write_reconciliation_report(report: dict[str, Any], path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{sha}  {path.name}\n", encoding="utf-8")
    return sha
