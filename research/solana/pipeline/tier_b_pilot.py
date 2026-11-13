#!/usr/bin/env python3
"""Build a small, deterministic Tier-B pilot from the frozen M2-02 sample."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
METADATA_SCHEMA_VERSION = "m2-02.tier-b-row-metadata.v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cluster_windows(source_windows: list[dict[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    indexed: dict[tuple[int, str], dict[str, Any]] = {}
    for row in source_windows:
        key = (int(row["epoch"]), str(row["sampling_cluster_id"]))
        if key in indexed:
            raise ValueError(f"duplicate source window for epoch/cluster {key}")
        indexed[key] = row
    return indexed


def build_pilot_source_plan(
    manifest: dict[str, Any], source_plan: dict[str, Any], *,
    manifest_sha256: str, source_plan_sha256: str,
) -> dict[str, Any]:
    """Choose one sample cluster per time stratum plus its manifest buffers.

    This is a deterministic pipeline-validation pilot, not a new statistical
    sample. It does not change the frozen seed, epoch sample, or sample rate.
    """
    if manifest.get("schema_version") != "m2-02.tier-b-sampling.v1":
        raise ValueError("unsupported M2-02 sampling manifest")
    if source_plan.get("schema_version") != "j1.source-windows.v1":
        raise ValueError("unsupported J1 source-window plan")
    design = manifest.get("sampling_design") or {}
    size = int(design.get("cluster_size_slots", 0))
    if size != 64 or int(design.get("seed", -1)) != 20261113:
        raise ValueError("pilot expects the frozen 64-slot, seed-20261113 M2-02 design")

    by_cluster = _cluster_windows(source_plan.get("windows") or [])
    epochs_by_stratum: dict[str, list[dict[str, Any]]] = {}
    for epoch_row in manifest.get("selected_epochs") or []:
        epochs_by_stratum.setdefault(str(epoch_row["stratum_id"]), []).append(epoch_row)

    selected: list[dict[str, Any]] = []
    strata = design.get("strata") or []
    if len(strata) != 4:
        raise ValueError("frozen M2-02 design must contain four time strata")
    for stratum in strata:
        stratum_id = str(stratum["stratum_id"])
        epoch_rows = sorted(epochs_by_stratum.get(stratum_id, []), key=lambda row: int(row["epoch"]))
        if not epoch_rows:
            raise ValueError(f"manifest has no selected epochs for {stratum_id}")
        epoch_row = epoch_rows[0]
        epoch = int(epoch_row["epoch"])
        p_epoch = float(epoch_row["epoch_inclusion_probability"])
        p_cluster = float(epoch_row["cluster_inclusion_probability_given_epoch"])
        run_rows = epoch_row.get("sampled_cluster_runs") or []
        buffer_runs = epoch_row.get("buffer_cluster_runs") or []
        if not run_rows:
            raise ValueError(f"selected epoch {epoch} has no sampled cluster run")
        sampled_ids = [
            cluster
            for run in run_rows
            for cluster in range(int(run["cluster_start_inclusive"]), int(run["cluster_end_exclusive"]))
        ]
        buffer_ids = {
            cluster
            for run in buffer_runs
            for cluster in range(int(run["cluster_start_inclusive"]), int(run["cluster_end_exclusive"]))
        }
        candidates = [cluster for cluster in sorted(sampled_ids) if cluster - 1 in buffer_ids and cluster + 1 in buffer_ids]
        if not candidates:
            raise ValueError(f"no sampled cluster with both manifest buffers in {stratum_id}")
        cluster_number = candidates[0]
        sample_key = (epoch, f"tier-b:e{epoch}:c{cluster_number}")
        sample = by_cluster.get(sample_key)
        if sample is None:
            raise ValueError(f"selected sample window is missing from source plan: {sample_key}")
        start = int(sample["start_slot"])
        end = int(sample["end_slot_exclusive"])
        if end - start != size or sample.get("cohort_id") != "tier-b-sampled":
            raise ValueError(f"invalid selected sample window for {sample_key}")
        expected_probability = p_epoch * p_cluster
        if abs(float(sample.get("sampling_probability")) - expected_probability) > 1e-12:
            raise ValueError(f"overall inclusion probability mismatch for {sample_key}")

        cluster_id = f"e{epoch}:c{cluster_number}"
        selected.append({
            **sample,
            "cluster_id": cluster_id,
            "epoch_inclusion_probability": p_epoch,
            "cluster_inclusion_probability": p_cluster,
            "is_buffer": False,
        })
        for buffer_number, buffer_start in ((cluster_number - 1, start - size), (cluster_number + 1, end)):
            buffer_key = (epoch, f"tier-b-buffer:e{epoch}:c{buffer_number}")
            buffer = by_cluster.get(buffer_key)
            if buffer is None:
                raise ValueError(f"required adjacent buffer is missing from source plan: {buffer_key}")
            if (int(buffer["start_slot"]) != buffer_start
                    or int(buffer["end_slot_exclusive"]) != buffer_start + size
                    or buffer.get("cohort_id") != "tier-b-boundary-buffer"
                    or buffer.get("sampling_probability") is not None):
                raise ValueError(f"invalid adjacent buffer window for {buffer_key}")
            selected.append({
                **buffer,
                "cluster_id": f"e{epoch}:c{buffer_number}",
                "epoch_inclusion_probability": None,
                "cluster_inclusion_probability": None,
                "is_buffer": True,
            })

    selected.sort(key=lambda row: (int(row["epoch"]), int(row["start_slot"])))
    windows_payload = {
        "schema_version": "j1.source-windows.v1",
        "plan_id": "m2-02-tier-b-local-pilot-seed-20261113-v1",
        "sampling": {
            **(source_plan.get("sampling") or {}),
            "tier_b_metadata_schema_version": METADATA_SCHEMA_VERSION,
            "pilot_selection_rule": "first manifest-sampled epoch per chronological stratum; first sampled cluster with both adjacent manifest buffers",
            "upstream_manifest_sha256": manifest_sha256,
            "upstream_source_windows_sha256": source_plan_sha256,
        },
        "windows": selected,
    }
    windows_payload["pilot_selection"] = {
        "kind": "pipeline_validation_only_not_an_independent_statistical_sample",
        "strata_count": len(strata),
        "sample_cluster_count": len(strata),
        "buffer_cluster_count": 2 * len(strata),
        "sample_slots": len(strata) * size,
        "buffer_slots": 2 * len(strata) * size,
        "total_requested_slots": 3 * len(strata) * size,
        "selection": [
            {
                "epoch": int(row["epoch"]),
                "stratum": row["stratum"],
                "cluster_id": row["cluster_id"],
                "cohort_id": row["cohort_id"],
                "is_buffer": row["is_buffer"],
                "start_slot": int(row["start_slot"]),
                "end_slot_exclusive": int(row["end_slot_exclusive"]),
            }
            for row in selected
        ],
    }
    return windows_payload


def write_pilot_source_plan(manifest_path: Path, source_plan_path: Path, output_path: Path) -> dict[str, Any]:
    manifest_sha = sha256_file(manifest_path)
    source_sha = sha256_file(source_plan_path)
    payload = build_pilot_source_plan(
        json.loads(manifest_path.read_text(encoding="utf-8")),
        json.loads(source_plan_path.read_text(encoding="utf-8")),
        manifest_sha256=manifest_sha,
        source_plan_sha256=source_sha,
    )
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        if output_path.read_text(encoding="utf-8") != encoded:
            raise FileExistsError(f"refusing to overwrite a different pilot plan: {output_path}")
        status = "already_exists"
    else:
        temporary_path = output_path.with_name(output_path.name + f".{os.getpid()}.tmp")
        with temporary_path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, output_path)
        status = "created"
    return {
        "status": status,
        "output": str(output_path),
        "sha256": sha256_file(output_path),
        "window_count": len(payload["windows"]),
        **payload["pilot_selection"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json")
    parser.add_argument("--source-windows", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-source-windows.json")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-pilot-source-windows-20261114.json")
    args = parser.parse_args()
    try:
        result = write_pilot_source_plan(args.manifest.resolve(), args.source_windows.resolve(), args.output.resolve())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
