#!/usr/bin/env python3
"""Summarize Step 2 (M3) evidence without converting partial proxies to paper claims.

Reads existing Tier-A/Tier-B summaries, leader heatmaps, the Step-1 IMC result,
and M3-04/05 validation JSON. No RPC, CAR, HPC, or source-data writes occur.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

COUNT_FIELDS = (
    "total",
    "H1_same_wallet",
    "H2_split_leg",
    "H3_evasive_multi_wallet",
    "cross_slot_only",
    "candidate",
    "ambiguous",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def repo_relative_paths(value: Any, repo_root: Path) -> Any:
    """Make paths inside the repository portable in archived evidence JSON."""
    root = repo_root.resolve()
    if isinstance(value, dict):
        return {key: repo_relative_paths(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [repo_relative_paths(item, root) for item in value]
    if isinstance(value, str):
        candidate = Path(value)
        if candidate.is_absolute():
            try:
                return candidate.resolve().relative_to(root).as_posix()
            except ValueError:
                return value
    return value


def write_json_with_sha(path: Path, report: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def summarize_window(summary_path: Path, window: str) -> dict[str, Any]:
    summary = load_json(summary_path)
    totals = {field: 0 for field in COUNT_FIELDS}
    range_count = 0
    for range_row in summary.get("per_range") or []:
        windows = (range_row.get("m3_02") or {})
        counts = windows.get(window)
        if counts is None:
            continue
        range_count += 1
        for field in COUNT_FIELDS:
            totals[field] += int(counts.get(field) or 0)

    if not range_count:
        raise ValueError(f"No {window} rows found in {summary_path}")
    if totals["H1_same_wallet"] + totals["H2_split_leg"] + totals["H3_evasive_multi_wallet"] != totals["total"]:
        raise ValueError(f"Pattern counts do not partition total for {summary_path} {window}")
    if totals["candidate"] + totals["ambiguous"] != totals["total"]:
        raise ValueError(f"Candidate/ambiguous counts do not partition total for {summary_path} {window}")

    denominator = totals["total"]
    return {
        "source_summary": summary_path.as_posix(),
        "source_sha256": sha256_file(summary_path),
        "window": window,
        "ranges_with_window": range_count,
        "counts": totals,
        "shares_pct": {
            "same_wallet_or_split_leg": 100 * (totals["H1_same_wallet"] + totals["H2_split_leg"]) / denominator if denominator else None,
            "cross_slot_only": 100 * totals["cross_slot_only"] / denominator if denominator else None,
            "evasive_multi_wallet": 100 * totals["H3_evasive_multi_wallet"] / denominator if denominator else None,
            "strict_candidate": 100 * totals["candidate"] / denominator if denominator else None,
            "ambiguous": 100 * totals["ambiguous"] / denominator if denominator else None,
        },
        "denominator": "all M3-02 records reported at this W, not adjudicated sandwich labels",
        "scope_note": "These are partial sampled-range descriptive detector outputs. H1/H2/H3 pattern shares and cross_slot_only overlap by construction; they are not mutually exclusive partitions and must not be summed.",
    }


def summarize_concentration(summary_path: Path) -> dict[str, Any]:
    summary = load_json(summary_path)
    block = summary.get("m3_06_concentration") or {}
    result: dict[str, Any] = {
        "source_summary": summary_path.as_posix(),
        "source_sha256": sha256_file(summary_path),
        "total_records": block.get("total_records"),
        "bundle_membership_breakdown": block.get("bundle_membership_breakdown"),
        "entity_caveat": block.get("entity_caveat"),
        "levels": {},
    }
    for level in ("concentration_linked_entity", "concentration_wallet_level"):
        values = block.get(level) or {}
        top = values.get("top_entities_anonymized") or []
        top5_sum = sum(float(row["share_pct"]) for row in top[:5] if row.get("share_pct") is not None)
        result["levels"][level] = {
            "total_cases": values.get("total_cases"),
            "unique_entities": values.get("unique_entities"),
            "hhi_unit_0_to_1": values.get("hhi_unit"),
            "hhi_0_to_10000": values.get("hhi_10000"),
            "top5_case_share_pct": round(top5_sum, 2),
            "top10_case_share_pct": values.get("top_10_pct"),
            "top_entities_anonymized": top[:5],
        }
    result["interpretation_limit"] = (
        "Concentration is over heuristic candidate records and linked/on-chain entity clusters. "
        "It is not verified operator concentration and is not weighted by victim loss."
    )
    return result


def summarize_leader_heat(path: Path, tier: str) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    required = {"period", "leader", "rate", "bam"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError(f"Unexpected leader heat schema in {path}")
    pairs = [(r["period"], r["leader"]) for r in rows]
    if len(pairs) != len(set(pairs)):
        raise ValueError(f"Duplicate period/leader row in {path}")
    rates = [float(r["rate"]) for r in rows]
    bam_values = sorted({r["bam"] for r in rows})
    return {
        "tier": tier,
        "source": path.as_posix(),
        "sha256": sha256_file(path),
        "row_count": len(rows),
        "period_count": len({r["period"] for r in rows}),
        "leader_alias_count": len({r["leader"] for r in rows}),
        "bam_values": bam_values,
        "bam_observed": not all(value in ("-1", "", "None", "null") for value in bam_values),
        "rate_min": min(rates),
        "rate_max": max(rates),
        "rate_mean": sum(rates) / len(rates),
        "rate_semantics": "mean MEV rate per 10,000 all swaps by anonymized leader-period cell; not a share of all sandwich events",
        "e1_leader_top_eligible": False,
        "limitation": "A 12-leader anonymized panel with missing BAM labels cannot estimate the share of all network sandwiches hosted by the top 1% of leaders.",
    }


def build_report(
    tier_a_summary: Path,
    tier_b_summary: Path,
    tier_a_leader_csv: Path,
    tier_b_leader_csv: Path,
    imc_json: Path,
    validation_json: Path,
    detector_files: list[Path],
) -> dict[str, Any]:
    tier_a_windows = {w: summarize_window(tier_a_summary, w) for w in ("W=1", "W=2", "W=4")}
    tier_b_windows = {w: summarize_window(tier_b_summary, w) for w in ("W=1", "W=2", "W=4", "W=8")}
    tier_a_conc = summarize_concentration(tier_a_summary)
    tier_b_conc = summarize_concentration(tier_b_summary)
    tier_a_leader = summarize_leader_heat(tier_a_leader_csv, "Tier-A")
    tier_b_leader = summarize_leader_heat(tier_b_leader_csv, "Tier-B")
    imc = load_json(imc_json)
    imc_metrics = imc.get("imc2025_reproduction_metrics") or {}
    m3_validation = load_json(validation_json)
    p_metrics = m3_validation["m3_05_ht_weighted_pass1_metrics"]
    weighted = p_metrics["metrics"]

    code_sources = [
        {"path": path.as_posix(), "sha256": sha256_file(path)}
        for path in detector_files
    ]
    if not all(row["sha256"] for row in code_sources):
        raise ValueError("Unable to hash one or more detector source files")

    keys: dict[str, dict[str, Any]] = {
        "e1_ours_n": {"value": None, "unit": "detected cases", "status": "UNMEASURED", "reason": "Final W=8+graph detector run and deduplicated output case count are not available; W=4 candidate-pool counts are not a substitute."},
        "e1_ours_p": {"value": round(float(weighted["precision_pct"]), 2), "unit": "%", "status": "MEASURED_PROVISIONAL", "scope": "Horvitz-Thompson weighted Pass-1 single-rater labels; 1,000 stratified rows; definitive pos/neg subset; 95% stratified percentile bootstrap in m3_04_05_validation_report.json.", "paper_mapping_eligible": False, "reason": "Single-rater labels are not independent/adjudicated ground truth."},
        "e1_ours_r": {"value": round(float(weighted["recall_pct"]), 2), "unit": "%", "status": "MEASURED_PROVISIONAL", "scope": "Same single-rater weighted Pass-1 frame; zero observed sampled false negatives; this does not establish population recall of 100%.", "paper_mapping_eligible": False, "reason": "Single-rater labels are not independent/adjudicated ground truth; recall CI degenerates because the observed sample has zero FN."},
        "e1_heim_n": {"value": None, "unit": "detected cases", "status": "UNMEASURED", "reason": "No separately implemented and deduplicated Heimbach baseline output is present; H3/cross-slot heuristic counts are not equivalent to its benchmark count."},
        "e1_share_same": {"value": None, "unit": "%", "status": "UNMEASURED_OVERALL", "observed_by_tier_and_W": {"tier_a": tier_a_windows["W=4"]["shares_pct"], "tier_b_w4": tier_b_windows["W=4"]["shares_pct"], "tier_b_w8": tier_b_windows["W=8"]["shares_pct"]}, "reason": "Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates."},
        "e1_share_cross": {"value": None, "unit": "%", "status": "UNMEASURED_OVERALL", "observed_by_tier_and_W": {"tier_a": tier_a_windows["W=4"]["shares_pct"], "tier_b_w4": tier_b_windows["W=4"]["shares_pct"], "tier_b_w8": tier_b_windows["W=8"]["shares_pct"]}, "reason": "Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates."},
        "e1_share_evasive": {"value": None, "unit": "%", "status": "UNMEASURED_OVERALL", "observed_by_tier_and_W": {"tier_a": tier_a_windows["W=4"]["shares_pct"], "tier_b_w4": tier_b_windows["W=4"]["shares_pct"], "tier_b_w8": tier_b_windows["W=8"]["shares_pct"]}, "reason": "Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates."},
        "e1_hhi_op": {"value": None, "unit": "HHI (0..1 in paper key)" , "status": "UNMEASURED_AS_OPERATOR_HHI", "observed_tier_a": {k: tier_a_conc["levels"][k] for k in tier_a_conc["levels"]}, "observed_tier_b": {k: tier_b_conc["levels"][k] for k in tier_b_conc["levels"]}, "reason": "The available linked-entity clusters are heuristic and do not establish real operator identity; the paper claim is operator concentration."},
        "e1_top5_op": {"value": None, "unit": "% of victim losses", "status": "UNMEASURED", "observed_tier_a_case_share": tier_a_conc["levels"]["concentration_linked_entity"]["top5_case_share_pct"], "observed_tier_b_case_share": tier_b_conc["levels"]["concentration_linked_entity"]["top5_case_share_pct"], "reason": "Current Top-5 shares are candidate-case shares, not shares of victim losses; operator linkage and loss valuation are unverified."},
        "e1_leader_top": {"value": None, "unit": "% of sandwiches", "status": "UNMEASURED", "observed_tier_a_rate_max": tier_a_leader["rate_max"], "observed_tier_b_rate_max": tier_b_leader["rate_max"], "reason": "Leader heat rates are per-10k-swap outcomes for a 12-leader panel, not a network-wide sandwich share; BAM values are unknown (-1)."},
        "e1_outside_bundle": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "All M3-06 bundle membership rows are unknown in both current summary scopes; there is no valid known-membership denominator."},
        "e1_imc_n": {"value": None, "unit": "cases", "status": "UNMEASURED_FOR_TABLE3", "observed_bounded_reference_bundles": int(imc_metrics.get("confirmed_jito_len3_avb_bundles") or 0), "reason": "The bounded 4-bundle reconciliation is not the full benchmark sample/Table 3 population."},
        "e1_imc_p": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "No labeled negative/positive denominator supports benchmark precision."},
        "e1_imc_r": {"value": None, "unit": "%", "status": "UNMEASURED_FOR_POPULATION", "observed_conditional_recovery_pct": imc_metrics.get("e0_imc_repro_m301_pct"), "observed_recovered_n": int(imc_metrics.get("m301_strict_confirmed_bundles") or 0), "observed_reference_n": int(imc_metrics.get("confirmed_jito_len3_avb_bundles") or 0), "reason": "100% is conditional recovery of 4 confirmed len-3 reference bundles in a narrow Tier-B 2025 query scope; it is not population recall."},
        "e1_imc_loss": {"value": None, "unit": "USD M", "status": "UNMEASURED", "reason": "No independently validated victim-loss prices/amounts for the benchmark comparison."},
        "e1_union_n": {"value": None, "unit": "cases", "status": "UNMEASURED", "reason": "No aligned, deduplicated final union casebook or full-scope output."},
        "e1_union_p": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "No independent/adjudicated validation frame for the final detector union."},
        "e1_union_r": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "No full-scope negative sampling with independent/adjudicated labels for the final detector union."},
        "e1_union_loss": {"value": None, "unit": "USD M", "status": "UNMEASURED", "reason": "No validated USD loss estimates for a final union output."},
        "e1_ours_loss": {"value": None, "unit": "USD M", "status": "UNMEASURED", "reason": "No complete token-denominated victim loss joined to a sourced USD price feed."},
        "e1_heim_p": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "Separate Heimbach baseline precision is not available."},
        "e1_heim_r": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "Separate Heimbach baseline recall is not available."},
        "e1_heim_loss": {"value": None, "unit": "USD M", "status": "UNMEASURED", "reason": "No comparable baseline loss estimate."},
        "e1_snipe_first": {"value": None, "unit": "%", "status": "UNMEASURED", "reason": "No launchpad first-slot sniper detector output; zeroes in M4 dose CSV are not an observed launchpad study."},
    }

    return {
        "schema_version": "solanamev.step2_e1_breakdown.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "inputs_read_only": True,
        "inputs": {
            "tier_a_summary": {"path": tier_a_summary.as_posix(), "sha256": sha256_file(tier_a_summary)},
            "tier_b_summary": {"path": tier_b_summary.as_posix(), "sha256": sha256_file(tier_b_summary)},
            "tier_a_leader_csv": {"path": tier_a_leader_csv.as_posix(), "sha256": sha256_file(tier_a_leader_csv)},
            "tier_b_leader_csv": {"path": tier_b_leader_csv.as_posix(), "sha256": sha256_file(tier_b_leader_csv)},
            "imc_reference": {"path": imc_json.as_posix(), "sha256": sha256_file(imc_json)},
            "m3_04_05_validation": {"path": validation_json.as_posix(), "sha256": sha256_file(validation_json)},
            "detector_code": code_sources,
        },
        "tier_a_detector_patterns": tier_a_windows,
        "tier_b_detector_patterns": tier_b_windows,
        "tier_a_concentration": tier_a_conc,
        "tier_b_concentration": tier_b_conc,
        "leader_heat": {"tier_a": tier_a_leader, "tier_b": tier_b_leader},
        "imc2025_bounded_reconciliation": {
            "reference_citation": ((imc.get("reconcile_against_imc2025") or {}).get("published_benchmark") or {}).get("citation"),
            "status": ((imc.get("reconcile_against_imc2025") or {}).get("reproducibility_status")),
            "scope": imc.get("tierb_2025_scope"),
            "api_coverage": imc.get("jito_explorer_api_coverage"),
            "metrics": imc_metrics,
            "interpretation": "Bounded conditional reconciliation only; the union value can exceed the 4-bundle reference count and is not treated as precision or recall.",
        },
        "annotation_validation": {
            "source_report": validation_json.as_posix(),
            "sha256": sha256_file(validation_json),
            "pass1_vs_pass2": m3_validation["pass1_vs_blind_pass2"],
            "weighted_pass1_metrics": p_metrics,
            "paper_key_e0_kappa_status": "INTRA_RATER_ONLY_NOT_INDEPENDENT_REVIEWER_AGREEMENT",
        },
        "paper_keys": keys,
        "overall_status": "PARTIAL_MEASUREMENTS_WITH_UNMEASURED_FINAL_PAPER_ESTIMANDS",
        "notes": [
            "M3-02 per-range W pattern shares are computed on sampled detector records, not the annotated population of true sandwiches.",
            "Tier-A summary contains W=1/2/4; it does not contain W=8. Tier-B includes W=1/2/4/8.",
            "H1/H2/H3 counts partition the detector records; cross_slot_only overlaps these pattern counts.",
            "No paper .tex or values.tex files are read or modified by this builder.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--tier-a-summary", type=Path, default=None)
    parser.add_argument("--tier-b-summary", type=Path, default=None)
    parser.add_argument("--tier-a-leader-csv", type=Path, default=None)
    parser.add_argument("--tier-b-leader-csv", type=Path, default=None)
    parser.add_argument("--imc-json", type=Path, default=None)
    parser.add_argument("--validation-json", type=Path, default=None)
    args = parser.parse_args()
    root = args.repo_root.resolve()
    data = root / "research/solana/data"
    validation = root / "research/solana/detection"
    tier_a_summary = args.tier_a_summary or data / "real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json"
    tier_b_summary = args.tier_b_summary or data / "real_hpc_tierb_bam/m3-batch-summary.json"
    tier_a_leader = args.tier_a_leader_csv or data / "real_kaggle_nb2_v6/m3_m6_out/paper_csv/leader_heat.csv"
    tier_b_leader = args.tier_b_leader_csv or data / "real_hpc_tierb_bam/paper_csv/leader_heat.csv"
    imc = args.imc_json or data / "step1_validation_out/imc2025_tierb_jito_reconciliation.json"
    m3_validation = args.validation_json or data / "real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json"
    output = args.output or data / "real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json"
    detector_files = [
        validation / "m3_01_in_bundle.py",
        validation / "m3_02_cross_slot.py",
        validation / "m3_06_concentration.py",
    ]
    report = build_report(tier_a_summary, tier_b_summary, tier_a_leader, tier_b_leader, imc, m3_validation, detector_files)
    report = repo_relative_paths(report, root)
    digest = write_json_with_sha(output, report)
    print(json.dumps({
        "status": report["overall_status"],
        "tier_a_w4_total": report["tier_a_detector_patterns"]["W=4"]["counts"]["total"],
        "tier_b_w4_total": report["tier_b_detector_patterns"]["W=4"]["counts"]["total"],
        "tier_b_w8_total": report["tier_b_detector_patterns"]["W=8"]["counts"]["total"],
        "e1_ours_p_provisional_pct": report["paper_keys"]["e1_ours_p"]["value"],
        "e1_ours_r_provisional_pct": report["paper_keys"]["e1_ours_r"]["value"],
        "paper_keys_eligible": sum(bool(v.get("paper_mapping_eligible")) for v in report["paper_keys"].values()),
        "output": output.as_posix(),
        "sha256": digest,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
