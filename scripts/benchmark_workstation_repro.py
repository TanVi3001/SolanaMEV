#!/usr/bin/env python3
"""End-to-end local CPU workstation reproduction benchmark for SolMEV.

Measures real host CPU/RAM specifications, wall-clock seconds, and exact per-stage
subprocess peak RSS (MiB) across a single sequential end-to-end local reproduction pass:
  1. Full artifact SHA-256 integrity audit (scripts/verify_artifact.py)
  2. 10,000-cluster confirmatory sampling-frame reconstruction (jobs/build_rq2_confirm_plan.py)
  3. 2,000-cluster early sampling-frame reconstruction (jobs/build_early_plan.py)
  4. De-identified RQ1-RQ4 mini-fixture verification (scripts/reproduce_fixture.py)
  5. Table VI-XI & v5/v6 summary regeneration (scripts/reproduce_tables.py)
  6. Publication vector PDF figure rendering, Figs. 3-6 (scripts/plot_paper_figures.py)
  7. Full 1,265-case RQ3 out-of-sample counterfactual replay on real SOL vault snapshots
     (replay/m6_replay_v6_outofsample_policy.py)

Usage:
    python3 scripts/benchmark_workstation_repro.py [--out path/to/workstation_repro_bench_v6.json]
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO / "research" / "solana" / "validation" / "evidence" / "v6-20270101" / "workstation_repro_bench_v6.json"

EXPECTED_PLAN_SHA256 = {
    "confirm_10k": "8777c1700df85f7eb9be7a1b31f6fbc82105e149d8d1336875116cf211dd02ce",
    "early_2k": "6196fecdf403940c014dacc2fce64478c4dd1f886f7f73bb2db8f9d10b29a7da",
}


def sha256_lf(path: Path) -> str:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def get_host_specs() -> dict:
    specs: dict = {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_logical": os.cpu_count(),
        "cpu_physical": None,
        "cpu_model": platform.processor() or None,
        "total_ram_gib": None,
    }
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        ms = MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(ms)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            specs["total_ram_gib"] = round(ms.ullTotalPhys / (1024 ** 3), 2)
        try:
            ps_out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command",
                 "$c=Get-CimInstance Win32_Processor | Select-Object -First 1; "
                 "Write-Output ($c.Name + '|' + $c.NumberOfCores)"],
                text=True, timeout=10,
            ).strip()
            if "|" in ps_out:
                name, cores = ps_out.rsplit("|", 1)
                specs["cpu_model"] = name.strip()
                specs["cpu_physical"] = int(cores.strip())
        except Exception:
            pass
    else:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        specs["total_ram_gib"] = round(kb / (1024 ** 2), 2)
                        break
        except Exception:
            pass
    return specs


def get_win_peak_rss_mib(handle: int) -> float | None:
    if os.name != "nt":
        return None
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(pmc)
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(handle), ctypes.byref(pmc), pmc.cb
    )
    if ok:
        return round(pmc.PeakWorkingSetSize / (1024 ** 2), 2)
    return None


def run_step(name: str, cmd: list[str], env: dict[str, str]) -> dict:
    t0 = time.perf_counter()
    if os.name != "nt":
        import resource
        r0 = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    proc = subprocess.Popen(
        cmd, cwd=str(REPO), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    stdout, stderr = proc.communicate()
    wall_s = round(time.perf_counter() - t0, 3)
    if os.name == "nt":
        peak_mib = get_win_peak_rss_mib(int(proc._handle))
    else:
        import resource
        r1 = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        peak_mib = round(r1 / 1024.0, 2) if r1 > r0 else round(r1 / 1024.0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"Stage {name} failed (rc={proc.returncode}):\nSTDOUT:\n{stdout[-800:]}\nSTDERR:\n{stderr[-800:]}")
    return {
        "stage": name,
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "wall_s": wall_s,
        "peak_rss_mib": peak_mib,
        "stdout_tail": stdout.strip().splitlines()[-1] if stdout.strip() else "",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run end-to-end local CPU workstation reproduction benchmark.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    env = dict(os.environ)
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    py = sys.executable

    host = get_host_specs()
    stages: list[dict] = []
    t_total0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="solmev_bench_") as tmp_s:
        tmp = Path(tmp_s)

        # 1. Integrity audit
        stages.append(run_step("1_verify_artifact", [py, "scripts/verify_artifact.py"], env))

        # 2. 10k confirmatory sampling plan (restore LF on Windows after frozen script runs)
        st2 = run_step("2_build_10k_confirm_plan", [py, "research/solana/jobs/build_rq2_confirm_plan.py"], env)
        confirm_plan = REPO / "research/solana/pipeline/configs/rq2-20261213/rq2-confirm-source-windows.json"
        if os.name == "nt":
            confirm_plan.write_bytes(confirm_plan.read_bytes().replace(b"\r\n", b"\n"))
        got_c = sha256_lf(confirm_plan)
        assert got_c == EXPECTED_PLAN_SHA256["confirm_10k"], f"10k plan SHA mismatch: {got_c}"
        st2["sha256_verified"] = got_c
        stages.append(st2)

        # 3. 2k early sampling plan
        st3 = run_step("3_build_2k_early_plan", [py, "research/solana/jobs/build_early_plan.py"], env)
        early_plan = REPO / "research/solana/pipeline/configs/early-20261215/early-source-windows.json"
        got_e = sha256_lf(early_plan)
        assert got_e == EXPECTED_PLAN_SHA256["early_2k"], f"2k plan SHA mismatch: {got_e}"
        st3["sha256_verified"] = got_e
        stages.append(st3)

        # 4. End-to-end RQ1-RQ4 de-identified mini-fixture
        stages.append(run_step("4_reproduce_fixture_rq1_to_rq4", [py, "scripts/reproduce_fixture.py"], env))

        # 5. Table VI-XI + v5/v6 summary regeneration
        md_tmp = tmp / "reproduced_tables.md"
        st5 = run_step("5_reproduce_tables", [py, "scripts/reproduce_tables.py", "--out-md", str(md_tmp)], env)
        assert md_tmp.exists() and md_tmp.stat().st_size > 4000
        stages.append(st5)

        # 6. Vector PDF figure generation (Figs. 3-6)
        fig_tmp = tmp / "figures"
        st6 = run_step("6_plot_paper_figures_3_to_6", [py, "scripts/plot_paper_figures.py", "--out-dir", str(fig_tmp)], env)
        pdfs = sorted(p.name for p in fig_tmp.glob("*.pdf"))
        assert len(pdfs) == 4, f"Expected 4 PDFs, got {pdfs}"
        st6["pdfs_generated"] = pdfs
        stages.append(st6)

        # 7. Real 1,265-case RQ3 out-of-sample counterfactual replay on SOL vault snapshots
        oos_tmp = tmp / "rq3_oos_bench.json"
        st7 = run_step(
            "7_rq3_full_1265_oos_replay",
            [py, "research/solana/replay/m6_replay_v6_outofsample_policy.py", "--out", str(oos_tmp)],
            env,
        )
        oos_obj = json.loads(oos_tmp.read_text(encoding="utf-8"))
        assert oos_obj["train_n"] == 632 and oos_obj["test_n"] == 633
        st7["r1_past_global_red_pct"] = oos_obj["rules"]["R1"]["regimes_on_633_test"]["I_past_global"]["victim_red_pct"]
        stages.append(st7)

    total_wall_s = round(time.perf_counter() - t_total0, 3)
    max_peak_rss_mib = max((s["peak_rss_mib"] or 0.0) for s in stages)

    payload = {
        "version": "workstation-repro-bench-v6-20270101",
        "host": host,
        "scope_note": (
            "Measured end-to-end single-pass CPU reproduction on a local workstation "
            "(verification, bit-exact 10k+2k sampling plan rebuild, RQ1-RQ4 fixture check, "
            "Tables VI-XI regeneration, Figs. 3-6 vector rendering, and full 1,265-case RQ3 "
            "counterfactual policy replay). Full 10k-cluster confirmatory post-processing from "
            "raw Old Faithful CAR archives was separately measured on a 16-CPU, 64-GB Slurm "
            "allocation (Table V: 1.72 h, 27.5 CPU-h)."
        ),
        "total_wall_s": total_wall_s,
        "max_stage_peak_rss_mib": round(max_peak_rss_mib, 2),
        "max_stage_peak_rss_gib": round(max_peak_rss_mib / 1024.0, 3),
        "stages": stages,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print("=== SolMEV Local Workstation End-to-End Reproduction Benchmark ===")
    print(f"Host: {host['cpu_model']} | {host['cpu_physical']} physical cores ({host['cpu_logical']} logical) | {host['total_ram_gib']} GiB RAM")
    for s in stages:
        print(f"  {s['stage']:34s} | {s['wall_s']:7.3f} s | peak RSS: {s['peak_rss_mib']} MiB")
    print(f"TOTAL wall-clock: {total_wall_s:.3f} s | Max stage peak RSS: {max_peak_rss_mib:.2f} MiB ({payload['max_stage_peak_rss_gib']:.3f} GiB)")
    print(f"Saved -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
