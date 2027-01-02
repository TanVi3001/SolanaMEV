#!/usr/bin/env python3
"""Verify integrity of the SolMEV IEEE TDSC artifact repository.

Checks:
1. Frozen RQ2 and supplementary code hashes (CODE.sha256).
2. Presence of all 80 pipeline, audit, fixture, benchmark, and sampling-frame artifacts referenced in Supplemental Section S.2.
3. Manuscript file integrity against paper/SHA256SUMS.txt.
4. Locked evidence SHA256SUMS across all 11 evidence directories.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SOLANA_DIR = REPO_ROOT / "research" / "solana"
EVIDENCE_DIR = SOLANA_DIR / "validation" / "evidence"
PAPER_DIR = REPO_ROOT / "paper"

APPENDIX_B_SCRIPTS = [
    "pipeline/run_pilot.py",
    "pipeline/car_reader.py",
    "pipeline/bam_status_for_leaders.py",
    "detection/swap_extractor_v2.py",
    "detection/m3_09_strict_round_trip.py",
    "validation/evaluate_strict_rule.py",
    "causal/build_strict_turn_panel.py",
    "causal/rq2_confirm_analysis.py",
    "replay/m6_reconstruct_strict.py",
    "replay/m6_strict_r0_r4.py",
    "fingerprint/m5v2_build_windows.py",
    "fingerprint/m5v2_seq_extract.py",
    "fingerprint/m5v2_static_f.py",
    "fingerprint/m5v2_dual_train.py",
    "validation/rq1_controls_v2.py",
    "validation/hpc_1_rq1_controls_full.py",
    "validation/hpc_5_nonwsol_fee_audit.py",
    "validation/rq1_tier_a_p09_p10_audit.py",
    "validation/rq1_jito_txspan_audit_v5.py",
    "validation/rq1_v6_jito_and_boundary_ci.py",
    "validation/rq1_v6_build_samepool_blind80.py",
    "validation/rq1_v6_export_samepool_excel.py",
    "validation/rq1_v6_score_samepool_blind80.py",
    "validation/rq1_v6_compare_liu_heimbach_946_990.py",
    "validation/rq1_v6_export_disagree_excel.py",
    "validation/rq1_v6_score_disagree30.py",
    "validation/rq2_confirmatory_slippage_v5.py",
    "validation/rq2_v6_slippage_coverage_and_controls.py",
    "validation/v53_closure_microaudits.py",
    "causal/rq2_confirm_v2_audit.py",
    "causal/rq2_local_sa_fig3_v2.py",
    "causal/rq2_rr_full_horizon_v3.py",
    "causal/rq2_sun_abraham_reg_v3.py",
    "causal/rq2_simd_v2_audit.py",
    "causal/rq2_simd_multisig_4steps_v3.py",
    "causal/rq2_historical_bam_audit.py",
    "causal/hpc_3_simd_8k_steps.py",
    "causal/hpc_4_assump1_migration.py",
    "causal/rq2_bam_migration_tradesize_v4.py",
    "causal/rq2_simd_market_controls_v4.py",
    "causal/rq2_bam_v5_nonabsorbing_attenuation.py",
    "causal/rq2_simd_exogenous_v5.py",
    "causal/rq2_confirmatory_tp_profile_v5.py",
    "causal/rq2_v6_bam_audit.py",
    "causal/rq2_v6_bam_stratified_b0_b1.py",
    "causal/rq2_v6_simd_sensitivity.py",
    "causal/export_simd_epoch_series.py",
    "replay/m6_replay_v2.py",
    "replay/m6_replay_v2_sensitivity.py",
    "replay/m6_replay_v3.py",
    "replay/m6_replay_v3_joint_audit.py",
    "replay/m6_replay_v3_grid_cu_audit.py",
    "replay/m6_replay_v4_fmamm_200ms.py",
    "replay/m6_replay_v5_welfare_jitter_fees.py",
    "replay/m6_replay_v6_unified_welfare.py",
    "replay/m6_replay_v6_stress_common_baseline.py",
    "replay/m6_replay_v6_outofsample_policy.py",
    "fingerprint/m5v2_wave3_audit.py",
    "fingerprint/hpc_2_fast_split.py",
    "fingerprint/hpc2_ext_oof_export.py",
    "fingerprint/rq4_samescale_wallet_ci_audit.py",
    "fingerprint/rq4_otherbot_leakfree_v3.py",
    "fingerprint/rq4_part3_gnn_ranker_v4.py",
    "fingerprint/rq4_part3_temporal_baserate_v4.py",
    "fingerprint/rq4_v5_pu_hardplus_ctx_screen.py",
    "fingerprint/rq4_post940_transfer_v5.py",
    "fingerprint/rq4_v6_hardplus_pu_rolling_audit.py",
    "plot_all_final_charts_20261219.py",
]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(
    manifest_path: pathlib.Path,
    base_dir: pathlib.Path,
    *,
    skip_missing_prefixes: tuple[str, ...] = (),
) -> tuple[int, int]:
    ok = 0
    fail = 0
    if not manifest_path.exists():
        print(f"  [FAIL] Missing manifest: {manifest_path.relative_to(REPO_ROOT)}")
        return 0, 1
    for raw in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        expected, rel = line.split(None, 1)
        rel = rel.lstrip("*")
        if skip_missing_prefixes and rel.startswith(skip_missing_prefixes):
            continue
        target = base_dir / rel
        if not target.exists():
            print(f"  [MISSING] {rel}")
            fail += 1
            continue
        actual = sha256_file(target)
        if actual != expected:
            print(f"  [MISMATCH] {rel}: expected {expected[:12]}, got {actual[:12]}")
            fail += 1
        else:
            ok += 1
    return ok, fail


def main() -> int:
    total_fail = 0
    print("=== SolMEV Artifact Integrity Verification ===\n")

    # 1. Frozen CODE.sha256 manifests
    print("[1/4] Frozen code digests (CODE.sha256)")
    for rel_manifest in [
        "rq2-prereg-20261213/CODE.sha256",
        "rq-supplement-20261215/CODE.sha256",
    ]:
        mpath = EVIDENCE_DIR / rel_manifest
        ok, fail = verify_manifest(mpath, SOLANA_DIR)
        status = "PASS" if fail == 0 else "FAIL"
        print(f"  [{status}] {rel_manifest}: {ok} OK, {fail} FAIL")
        total_fail += fail

    # 2. Supplemental Section S.2 reproduction, fixture & figure scripts
    print("\n[2/4] Reproduction, fixture & figure scripts")
    missing_scripts = [s for s in APPENDIX_B_SCRIPTS if not (SOLANA_DIR / s).exists()]
    for top_s in (
        "scripts/reproduce_tables.py",
        "scripts/reproduce_fixture.py",
        "scripts/plot_paper_figures.py",
        "scripts/benchmark_workstation_repro.py",
        "fixtures/v6_mini_fixture/rq2_mini_panel_deid.csv",
        "fixtures/v6_mini_fixture/rq3_mini_rebuilt_deid.jsonl",
        "fixtures/v6_mini_fixture/rq4_mini_sets_deid.json",
        "research/solana/pipeline/configs/rq2-20261213/rq2_confirm_realized_windows_10k.csv.gz",
        "research/solana/pipeline/configs/m2-02/tier-b-bam-122026-source-windows.json",
        "research/solana/pipeline/configs/m2-02/tier-b-ext-20261213-source-windows.json",
        "research/solana/pipeline/configs/rq2-20261213/rq2-confirm-source-windows.json",
        "research/solana/pipeline/configs/early-20261215/early-source-windows.json",
    ):
        if not (REPO_ROOT / top_s).exists():
            missing_scripts.append(top_s)
    if missing_scripts:
        for s in missing_scripts:
            print(f"  [MISSING] {s}")
        total_fail += len(missing_scripts)
    else:
        print(f"  [PASS] {len(APPENDIX_B_SCRIPTS) + 12}/{len(APPENDIX_B_SCRIPTS) + 12} scripts, fixtures & sampling frame present")

    # 3. Manuscript files in paper/
    print("\n[3/4] Manuscript SHA-256 manifest (paper/SHA256SUMS.txt)")
    ok, fail = verify_manifest(
        PAPER_DIR / "SHA256SUMS.txt",
        PAPER_DIR,
        skip_missing_prefixes=("scripts/", "LOCKED_RESULTS_ALL_RQS_20261219.md"),
    )
    status = "PASS" if fail == 0 else "FAIL"
    print(f"  [{status}] paper/SHA256SUMS.txt: {ok} OK, {fail} FAIL")
    total_fail += fail

    # 4. Locked evidence manifests & key JSONs
    print("\n[4/4] Locked evidence manifests (early-sample-20261215 & v2 audits)")
    for sub in ["analysis_469857", "m5_new_469188", "m5_pooled_469189"]:
        subdir = EVIDENCE_DIR / "early-sample-20261215" / sub
        ok, fail = verify_manifest(subdir / "SHA256SUMS", subdir)
        status = "PASS" if fail == 0 else "FAIL"
        print(f"  [{status}] {sub}/SHA256SUMS: {ok} OK, {fail} FAIL")
        total_fail += fail
    for sub in ["rq3-v2-20261227", "wave2-v2-20261227", "wave3-v2-20261227", "hpc-v2.1-20261227", "v3-20261228", "v4-20261229", "v5-20261231", "v6-20270101"]:
        subdir = EVIDENCE_DIR / sub
        ok, fail = verify_manifest(subdir / "SHA256SUMS", subdir)
        status = "PASS" if fail == 0 else "FAIL"
        print(f"  [{status}] {sub}/SHA256SUMS: {ok} OK, {fail} FAIL")
        total_fail += fail

    # Spot-check key locked JSON files parse cleanly
    key_jsons = [
        EVIDENCE_DIR / "early-sample-20261215" / "analysis_469857" / "summary.json",
        EVIDENCE_DIR / "early-sample-20261215" / "analysis_469857" / "replay_r0_r4.json",
        EVIDENCE_DIR / "early-sample-20261215" / "m5_pooled_469189" / "out" / "dualB_std.json",
        EVIDENCE_DIR / "early-sample-20261215" / "m5_pooled_469189" / "out" / "dualB_hard.json",
    ]
    for jp in key_jsons:
        try:
            json.loads(jp.read_text(encoding="utf-8"))
        except Exception as exc:  # pragma: no cover
            print(f"  [FAIL] Cannot parse {jp.relative_to(REPO_ROOT)}: {exc}")
            total_fail += 1

    print("\n==============================================")
    if total_fail == 0:
        print("OVERALL: ALL CHECKS PASSED (0 failures)")
        return 0
    print(f"OVERALL: FAILED ({total_fail} issue(s) found)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
