#!/usr/bin/env python3
"""Collect a redacted, read-only storage and scheduler snapshot on UIT HPC."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def run_command(command: list[str], *, timeout: int = 15) -> dict[str, object]:
    if not shutil.which(command[0]):
        return {"status": "unavailable", "command": command[0]}
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "command": command[0]}

    output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    for name in (os.environ.get("USER"), os.environ.get("LOGNAME")):
        if name:
            output = re.sub(re.escape(name), "<redacted-user>", output)
    return {
        "status": "ok" if result.returncode == 0 else "nonzero_exit",
        "returncode": result.returncode,
        "output": output,
    }


def filesystem_usage(label: str, path: str) -> dict[str, object]:
    if not Path(path).exists():
        return {"status": "path_not_found"}
    result = run_command(["df", "-B1", "-P", "-T", "--", path])
    output = str(result.get("output", ""))
    lines = output.splitlines()
    if result.get("status") != "ok" or len(lines) < 2:
        return result
    fields = lines[-1].split(maxsplit=6)
    if len(fields) < 6:
        return {"status": "parse_failed", "command_status": result.get("status")}
    return {
        "status": "ok",
        "label": label,
        "filesystem_type": fields[1],
        "size_bytes": int(fields[2]),
        "used_bytes": int(fields[3]),
        "available_bytes": int(fields[4]),
        "used_percent": fields[5],
    }


def parse_filesystem_arg(value: str) -> tuple[str, str]:
    label, separator, path = value.partition("=")
    if not separator or not label or not path:
        raise argparse.ArgumentTypeError("Use LABEL=/absolute/path.")
    return label, path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Output JSON path; defaults to a timestamped file here.")
    parser.add_argument(
        "--filesystem",
        action="append",
        type=parse_filesystem_arg,
        default=[],
        metavar="LABEL=PATH",
        help="Also collect usage for an approved project or scratch path.",
    )
    args = parser.parse_args()

    paths: list[tuple[str, str]] = []
    for label, variable in (("home", "HOME"), ("scratch", "SCRATCH"), ("job_tmp", "SLURM_TMPDIR")):
        value = os.environ.get(variable)
        if value:
            paths.append((label, value))
    paths.extend(args.filesystem)

    filesystems: dict[str, dict[str, object]] = {}
    for label, path in paths:
        filesystems[label] = filesystem_usage(label, path)

    user_name = os.environ.get("USER") or os.environ.get("LOGNAME")
    account_limits: dict[str, object]
    if user_name and shutil.which("sacctmgr"):
        account_limits = run_command(
            [
                "sacctmgr",
                "show",
                "assoc",
                "where",
                f"user={user_name}",
                "format=Account,Partition,QOS,GrpTRES,GrpTRESMins,MaxTRES,MaxTRESMins,MaxWall,MaxJobs,MaxSubmitJobs",
            ]
        )
    else:
        account_limits = {"status": "unavailable", "command": "sacctmgr"}

    snapshot = {
        "schema_version": "1.0.0",
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "identity_and_paths_redacted": True,
        "filesystem_usage": filesystems,
        "user_quota": run_command(["quota", "-s"]),
        "slurm_version": run_command(["sbatch", "--version"]),
        "apptainer_version": run_command(["apptainer", "--version"]),
        "user_slurm_account_limits": account_limits,
        "available_partitions": run_command(["sinfo", "-h", "-o", "%P|%a|%l|%D|%C|%G"]),
        "visible_gpu_summary": run_command(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader",
            ]
        ),
        "notes": [
            "Read-only commands only; the collector does not submit jobs or request a GPU allocation.",
            "Run once on a login node for quota and scheduler visibility; GPU visibility may require a separately approved allocation.",
            "Output omits host names and filesystem paths. Review quota command output before sharing it outside the project.",
        ],
    }

    output_path = args.output or Path(__file__).with_name(
        f"hpc-capacity-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "collected_at_utc": snapshot["collected_at_utc"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
