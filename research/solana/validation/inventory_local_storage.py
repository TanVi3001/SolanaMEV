#!/usr/bin/env python3
"""Read-only inventory of SolanaMEV storage paths on Windows and WSL2."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SCRIPT_PATH = Path(__file__).resolve()
SOLANA_ROOT = SCRIPT_PATH.parents[1]
PROJECT_ROOT = SOLANA_ROOT.parents[1]
WSL_SOLANA_ROOT = PurePosixPath("/mnt/e/BlockChain/NCKH_BlockChain/research/solana")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def directory_size(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "bytes": 0, "file_count": 0}
    if path.is_file():
        return {"exists": True, "bytes": path.stat().st_size, "file_count": 1}

    total = file_count = 0
    errors = 0
    for current, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(current) / name).is_symlink()]
        for name in files:
            item = Path(current) / name
            try:
                if item.is_symlink():
                    continue
                total += item.stat().st_size
                file_count += 1
            except OSError:
                errors += 1
    return {"exists": True, "bytes": total, "file_count": file_count, "stat_errors": errors}


def path_volume(path: str | Path) -> str | None:
    value = str(path)
    if os.name == "nt":
        drive, _ = os.path.splitdrive(value)
        return drive.upper() if drive else None
    try:
        resolved = Path(value).resolve()
        best = ""
        best_mount = None
        for line in Path("/proc/mounts").read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if len(fields) < 3:
                continue
            mountpoint = fields[1].replace("\\040", " ")
            if str(resolved) == mountpoint or str(resolved).startswith(mountpoint.rstrip("/") + "/"):
                if len(mountpoint) > len(best):
                    best, best_mount = mountpoint, fields[2]
        return best_mount or "unknown"
    except OSError:
        return None


def file_suffix_summary(root: Path) -> dict[str, dict[str, int]]:
    suffixes = {".json.gz", ".parquet", ".log", ".pyc", ".tmp", ".partial", ".car", ".sif"}
    totals = {suffix: {"file_count": 0, "bytes": 0} for suffix in suffixes}
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name not in {".git", ".cache"} and not (Path(current) / name).is_symlink()]
        for name in files:
            for suffix in suffixes:
                if name.lower().endswith(suffix):
                    try:
                        size = (Path(current) / name).stat().st_size
                    except OSError:
                        break
                    totals[suffix]["file_count"] += 1
                    totals[suffix]["bytes"] += size
                    break
    return {key: val for key, val in totals.items() if val["file_count"]}


def cache_directory_inventory(root: Path) -> list[dict[str, Any]]:
    names = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache", "tmp", "temp"}
    found = []
    for current, dirs, _ in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name != ".git" and not (Path(current) / name).is_symlink()]
        for name in dirs:
            if name in names:
                path = Path(current) / name
                found.append({"path": str(path.relative_to(root)), **directory_size(path)})
    return sorted(found, key=lambda item: item["path"].lower())


def project_file_inventory(root: Path) -> dict[str, Any]:
    logs: list[dict[str, Any]] = []
    temporary: list[dict[str, Any]] = []
    docker_files: list[str] = []
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name != ".git" and not (Path(current) / name).is_symlink()]
        for name in files:
            path = Path(current) / name
            relative = str(path.relative_to(root))
            lowered = name.lower()
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if lowered.endswith((".log", ".out", ".err")):
                logs.append({"path": relative, "bytes": size})
            if lowered.endswith((".tmp", ".partial", ".swp", ".temp")) or lowered.startswith("~$"):
                temporary.append({"path": relative, "bytes": size})
            if lowered in {"dockerfile", "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"}:
                docker_files.append(relative)
    return {
        "log_files": sorted(logs, key=lambda item: item["path"]),
        "temporary_files": sorted(temporary, key=lambda item: item["path"]),
        "docker_configuration_files": sorted(docker_files),
        "docker_cli_available": shutil.which("docker") is not None,
        "docker_cache_inspected": False,
        "docker_cache_note": "The SolanaMEV runtime is built and run with Apptainer; no project Docker configuration was found, so global Docker storage was not inspected.",
    }


def run_text(
    command: list[str], timeout: int = 8, env: dict[str, str] | None = None
) -> dict[str, Any]:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False, env=env
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "unavailable", "detail": type(error).__name__}
    return {
        "status": "ok" if result.returncode == 0 else "nonzero_exit",
        "returncode": result.returncode,
        "output": (result.stdout or result.stderr).strip()[:2000],
    }


def windows_registry_wsl() -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "not_windows"}
    try:
        import winreg

        base = r"Software\Microsoft\Windows\CurrentVersion\Lxss"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                subkey_name = winreg.EnumKey(root, index)
                with winreg.OpenKey(root, subkey_name) as subkey:
                    try:
                        distro, _ = winreg.QueryValueEx(subkey, "DistributionName")
                    except OSError:
                        continue
                    if distro != "SolMEVBuilder":
                        continue
                    try:
                        base_path, _ = winreg.QueryValueEx(subkey, "BasePath")
                    except OSError:
                        base_path = None
                    version = winreg.QueryValueEx(subkey, "Version")[0] if _has_value(subkey, "Version") else None
                    root_path = Path(str(base_path).removeprefix("\\\\?\\")) if base_path else None
                    disks = []
                    if root_path and root_path.exists():
                        for disk in root_path.glob("*.vhdx"):
                            try:
                                disks.append({"path": str(disk), "bytes": disk.stat().st_size})
                            except OSError:
                                pass
                    return {
                        "status": "found",
                        "distribution": distro,
                        "wsl_version": version,
                        "base_path": str(root_path) if root_path else None,
                        "base_path_volume": path_volume(root_path) if root_path else None,
                        "vhdx_files": disks,
                    }
    except (ImportError, OSError) as error:
        return {"status": "unavailable", "detail": type(error).__name__}
    return {"status": "not_found"}


def _has_value(key: Any, name: str) -> bool:
    try:
        import winreg

        winreg.QueryValueEx(key, name)
        return True
    except OSError:
        return False


def wsl_linux_snapshot() -> dict[str, Any]:
    home = Path(os.environ.get("HOME", str(Path.home())))
    project = Path(str(WSL_SOLANA_ROOT))
    variable_names = [
        "HOME", "TMP", "TEMP", "TMPDIR", "UV_CACHE_DIR", "PIP_CACHE_DIR",
        "PYTHONPYCACHEPREFIX", "APPTAINER_CACHEDIR", "APPTAINER_TMPDIR",
    ]
    env = {name: os.environ.get(name) for name in variable_names}
    effective_cache = Path(os.environ.get("APPTAINER_CACHEDIR", home / ".apptainer" / "cache"))
    effective_tmp = Path(os.environ.get("APPTAINER_TMPDIR", os.environ.get("TMPDIR", "/tmp")))
    paths = {
        "home_apptainer_cache_default": home / ".apptainer" / "cache",
        "home_apptainer_cache_xdg": home / ".cache" / "apptainer",
        "home_uv_cache": home / ".cache" / "uv",
        "effective_apptainer_cache": effective_cache,
        "effective_apptainer_tmp": effective_tmp,
        "system_tmp": Path("/tmp"),
        "project_cache": project / ".cache",
    }
    path_data = {}
    for name, path in paths.items():
        try:
            usage = shutil.disk_usage(path if path.exists() else path.parent)
            path_data[name] = {
                "path": str(path),
                **directory_size(path),
                "filesystem": path_volume(path),
                "filesystem_free_bytes": usage.free,
                "filesystem_total_bytes": usage.total,
            }
        except OSError as error:
            path_data[name] = {"path": str(path), "status": type(error).__name__}
    version = run_text(["apptainer", "--version"])
    return {
        "collected_at_utc": utc_now(),
        "environment": env,
        "effective_apptainer_cache": str(effective_cache),
        "effective_apptainer_tmp": str(effective_tmp),
        "paths": path_data,
        "apptainer_version": version,
        "project_root": str(project),
    }


def collect_wsl_from_windows(phase: str) -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "not_windows"}
    if phase == "after":
        command = [
            "wsl.exe", "-d", "SolMEVBuilder", "-u", "root", "--exec", "/bin/bash",
            str(WSL_SOLANA_ROOT / "environment" / "inventory-wsl-after.sh"),
        ]
    else:
        script = Path(__file__).resolve()
        command = [
            "wsl.exe", "-d", "SolMEVBuilder", "-u", "root", "--exec",
            "/usr/bin/python3", str(WSL_SOLANA_ROOT / "validation" / script.name), "--wsl-mode",
        ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "unavailable", "detail": type(error).__name__}
    if result.returncode != 0:
        return {"status": "nonzero_exit", "returncode": result.returncode, "detail": (result.stderr or result.stdout).strip()[:1000]}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"status": "invalid_json", "detail": result.stdout[:1000]}
    return {"status": "ok", **data}


def windows_wsl_builder_state() -> dict[str, Any]:
    try:
        result = subprocess.run(
            ["wsl.exe", "--list", "--verbose"], capture_output=True, timeout=8, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "unavailable", "detail": type(error).__name__}
    raw = result.stdout or b""
    try:
        output = raw.decode("utf-16le") if b"\x00" in raw else raw.decode("utf-8", errors="replace")
    except UnicodeError:
        output = raw.decode("utf-8", errors="replace")
    builder_line = next((line.strip() for line in output.splitlines() if "SolMEVBuilder" in line), None)
    return {"status": "ok" if result.returncode == 0 else "nonzero_exit", "returncode": result.returncode, "solmevbuilder_line": builder_line}


def windows_snapshot(phase: str) -> dict[str, Any]:
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    default_env = os.environ.copy()
    default_env.pop("UV_CACHE_DIR", None)
    default_env.pop("PIP_CACHE_DIR", None)
    uv_default_command = run_text(["uv", "cache", "dir"], env=default_env)
    pip_default_command = run_text(
        [sys.executable, "-m", "pip", "cache", "dir"], env=default_env
    )
    uv_default = Path(
        uv_default_command["output"]
        if uv_default_command["status"] == "ok"
        else local_app_data / "uv" / "cache"
    )
    pip_default = Path(
        pip_default_command["output"]
        if pip_default_command["status"] == "ok"
        else local_app_data / "pip" / "Cache"
    )
    uv_effective = Path(os.environ.get("UV_CACHE_DIR", str(uv_default)))
    pip_effective = Path(os.environ.get("PIP_CACHE_DIR", str(pip_default)))
    system_temp = {
        name: os.environ.get(name)
        for name in ["TEMP", "TMP", "TMPDIR", "UV_CACHE_DIR", "PIP_CACHE_DIR", "PYTHONPYCACHEPREFIX"]
    }
    drives = {}
    for drive in ["C:\\", "D:\\", "E:\\"]:
        try:
            usage = shutil.disk_usage(drive)
            drives[drive[0]] = {"total_bytes": usage.total, "free_bytes": usage.free}
        except OSError as error:
            drives[drive[0]] = {"status": type(error).__name__}

    project_paths = {
        "raw_data": SOLANA_ROOT / "data" / "raw",
        "derived_data": SOLANA_ROOT / "data" / "derived",
        "environment_build": SOLANA_ROOT / "environment" / "build",
        "environment_uv_cache": SOLANA_ROOT / "environment" / "build" / "uv-cache",
        "validation": SOLANA_ROOT / "validation",
        "project_cache": SOLANA_ROOT / ".cache",
        "project_logs": SOLANA_ROOT / "logs",
        "project_artifacts": SOLANA_ROOT / "artifacts",
        "windows_temp_target": SOLANA_ROOT / ".cache" / "tmp" / "windows",
        "uv_cache_target": SOLANA_ROOT / ".cache" / "uv",
        "pip_cache_target": SOLANA_ROOT / ".cache" / "pip",
        "python_bytecode_target": SOLANA_ROOT / ".cache" / "pycache",
        "pytest_cache_target": SOLANA_ROOT / ".cache" / "pytest",
        "pytest_temp_target": SOLANA_ROOT / ".cache" / "pytest-tmp",
    }
    pycache_default = Path(os.environ.get("PYTHONPYCACHEPREFIX", str(SOLANA_ROOT / ".cache" / "pycache")))
    project_paths["global_default_uv_cache"] = uv_default
    project_paths["global_default_pip_cache"] = pip_default
    project_paths["effective_uv_cache"] = uv_effective
    project_paths["effective_pip_cache"] = pip_effective
    project_paths["existing_python_bytecode_cache"] = pycache_default
    project_dirs = {name: {"path": str(path), **directory_size(path)} for name, path in project_paths.items()}

    pip_cache_path = run_text([sys.executable, "-m", "pip", "cache", "dir"])
    uv_cache_path = run_text(["uv", "cache", "dir"])
    wsl_state = windows_wsl_builder_state()

    return {
        "schema_version": "1.0.0",
        "phase": phase,
        "collected_at_utc": utc_now(),
        "scope": "Only project SolanaMEV paths and the named SolMEVBuilder WSL distribution; no deletion or movement.",
        "project_root": str(PROJECT_ROOT),
        "solana_root": str(SOLANA_ROOT),
        "volumes": drives,
        "windows_environment_before_or_current": system_temp,
        "python": {"executable": sys.executable, "version": sys.version.split()[0]},
        "uv_executable": shutil.which("uv"),
        "uv_cache_dir_command": uv_cache_path,
        "pip_cache_dir_command": pip_cache_path,
        "uv_global_default_cache_dir_command": uv_default_command,
        "pip_global_default_cache_dir_command": pip_default_command,
        "project_paths": project_dirs,
        "project_cache_directories": cache_directory_inventory(SOLANA_ROOT),
        "project_file_summary": file_suffix_summary(SOLANA_ROOT),
        "project_logs_temp_and_docker": project_file_inventory(SOLANA_ROOT),
        "solmevbuilder_registry": windows_registry_wsl(),
        "solmevbuilder_runtime_state": wsl_state,
        "solmevbuilder_linux_storage": collect_wsl_from_windows(phase),
        "notes": [
            "The system TEMP/TMP paths are reported but not changed; project-scoped activation will override them only in the current process/session.",
            "Global uv and pip caches are measured read-only and will not be moved or deleted.",
            "Docker storage is not inspected because the project uses Apptainer and has no Docker configuration.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=["before", "after"], default="before")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--wsl-mode", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.wsl_mode:
        print(json.dumps(wsl_linux_snapshot(), ensure_ascii=False))
        return 0
    if os.name != "nt":
        parser.error("Run the inventory from Windows; WSL is queried separately by this script.")
    output = args.output or SOLANA_ROOT / "validation" / f"m1-05-local-storage-{args.phase}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = windows_snapshot(args.phase)
    output.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "collected_at_utc": snapshot["collected_at_utc"], "volumes": snapshot["volumes"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
