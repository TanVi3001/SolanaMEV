"""Remote Old Faithful CAR access, integrity checks, checkpoints, and RPC."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "NCKH-BlockChain-SolanaMEV/0.1"
MAX_SOURCE_INDEX_BYTES = 32 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


HTTP_RETRY_STATUS = {429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
HTTP_MAX_ATTEMPTS = int(os.environ.get("SOLMEV_HTTP_ATTEMPTS", "6"))


def http_bytes(
    url: str, *, method: str = "GET", headers: dict[str, str] | None = None,
    timeout: int = 90, max_bytes: int | None = None,
):
    """GET/HEAD with retries for rate limiting (429), transient 5xx and network errors.

    The bytes returned are those of the first successful response; retries do not change what is read.
    Back-off honours Retry-After when given, else 15 s doubling (cap 300 s), with +/-30% jitter.
    """
    for attempt in range(1, HTTP_MAX_ATTEMPTS + 1):
        try:
            return _http_bytes_once(url, method=method, headers=headers, timeout=timeout, max_bytes=max_bytes)
        except urllib.error.HTTPError as exc:
            if exc.code not in HTTP_RETRY_STATUS or attempt == HTTP_MAX_ATTEMPTS:
                raise
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            delay = float(retry_after) if retry_after and retry_after.isdigit() else min(300.0, 15.0 * 2 ** (attempt - 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == HTTP_MAX_ATTEMPTS:
                raise
            delay = min(300.0, 15.0 * 2 ** (attempt - 1))
        time.sleep(min(600.0, delay) * random.uniform(0.7, 1.3))
    raise RuntimeError("unreachable")


def _http_bytes_once(
    url: str, *, method: str = "GET", headers: dict[str, str] | None = None,
    timeout: int = 90, max_bytes: int | None = None,
):
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if max_bytes is None:
            data = response.read()
        else:
            chunks = []
            total = 0
            while True:
                chunk = response.read(min(1 << 20, max_bytes - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"response exceeded the {max_bytes}-byte safety limit: {url}")
                chunks.append(chunk)
            data = b"".join(chunks)
        return data, response.status, dict(response.headers.items())


def _cbor_uint(data: bytes, pos: int, additional: int) -> tuple[int, int]:
    if additional < 24:
        return additional, pos
    sizes = {24: 1, 25: 2, 26: 4, 27: 8}
    size = sizes.get(additional)
    if size is None or pos + size > len(data):
        raise ValueError("invalid or truncated CBOR integer")
    return int.from_bytes(data[pos : pos + size], "big"), pos + size


def _read_cbor(data: bytes, pos: int = 0) -> tuple[Any, int]:
    if pos >= len(data):
        raise ValueError("truncated CBOR value")
    first = data[pos]
    pos += 1
    major, additional = first >> 5, first & 31
    if major in (0, 1):
        value, pos = _cbor_uint(data, pos, additional)
        return (value if major == 0 else -1 - value), pos
    if major in (2, 3):
        length, pos = _cbor_uint(data, pos, additional)
        end = pos + length
        if end > len(data):
            raise ValueError("truncated CBOR bytes/text")
        value = data[pos:end]
        return (value if major == 2 else value.decode("utf-8")), end
    if major == 4:
        length, pos = _cbor_uint(data, pos, additional)
        values = []
        for _ in range(length):
            value, pos = _read_cbor(data, pos)
            values.append(value)
        return values, pos
    if major == 5:
        length, pos = _cbor_uint(data, pos, additional)
        values = {}
        for _ in range(length):
            key, pos = _read_cbor(data, pos)
            value, pos = _read_cbor(data, pos)
            values[key] = value
        return values, pos
    if major == 6:
        tag, pos = _cbor_uint(data, pos, additional)
        value, pos = _read_cbor(data, pos)
        return (tag, value), pos
    if major == 7:
        if additional == 20:
            return False, pos
        if additional == 21:
            return True, pos
        if additional == 22:
            return None, pos
        raise ValueError(f"unsupported CBOR simple/float value {additional}")
    raise ValueError(f"unsupported CBOR major type {major}")


def _read_varint(data: bytes) -> tuple[int, int]:
    value = shift = 0
    for index, byte in enumerate(data[:10]):
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, index + 1
        shift += 7
    raise ValueError("invalid CAR header length varint")


def _cid_text(raw: bytes) -> str:
    return "b" + base64.b32encode(raw).decode("ascii").lower().rstrip("=")


def verify_remote_car(config: dict[str, Any]) -> dict[str, Any]:
    base = config["source_base_url"].rstrip("/")
    cid_data, _, _ = http_bytes(f"{base}/epoch-{config['epoch']}.cid")
    remote_cid = cid_data.decode("ascii").strip()
    if remote_cid != config["car_cid"]:
        raise ValueError(f"remote CAR CID changed: {remote_cid}")

    checksum_data, _, _ = http_bytes(f"{base}/epoch-{config['epoch']}.sha256")
    checksum_line = checksum_data.decode("ascii").strip()
    remote_sha = checksum_line.split()[0].lower()
    if remote_sha != config["car_sha256"].lower():
        raise ValueError(f"remote CAR checksum record changed: {remote_sha}")

    _, status, headers = http_bytes(f"{base}/epoch-{config['epoch']}.car", method="HEAD")
    if status != 200:
        raise ValueError(f"CAR HEAD request returned HTTP {status}")
    size = int(headers.get("Content-Length", "0"))
    if size != int(config["car_size_bytes"]):
        raise ValueError(f"CAR length mismatch: expected {config['car_size_bytes']}, got {size}")
    if "bytes" not in headers.get("Accept-Ranges", "").lower():
        raise ValueError("Old Faithful CAR endpoint does not advertise HTTP range support")

    prefix, range_status, range_headers = http_bytes(
        f"{base}/epoch-{config['epoch']}.car",
        headers={"Range": "bytes=0-4095"},
    )
    if range_status != 206 or not range_headers.get("Content-Range", "").startswith("bytes 0-"):
        raise ValueError("CAR endpoint did not return the requested byte range")
    header_length, prefix_length = _read_varint(prefix)
    header_end = prefix_length + header_length
    car_header, consumed = _read_cbor(prefix[prefix_length:header_end])
    if consumed != header_length or not isinstance(car_header, dict) or car_header.get("version") != 1:
        raise ValueError("CAR header is not a valid CARv1 header")
    roots = car_header.get("roots")
    if not isinstance(roots, list) or len(roots) != 1:
        raise ValueError("Old Faithful CAR must have exactly one root CID")
    root = roots[0]
    if not (isinstance(root, tuple) and len(root) == 2 and root[0] == 42 and isinstance(root[1], bytes)):
        raise ValueError("CAR root is not a DAG-CBOR CID link")
    cid_link = root[1]
    if not cid_link or cid_link[0] != 0:
        raise ValueError("CAR DAG-CBOR CID link is missing the 0x00 prefix")
    car_root_cid = _cid_text(cid_link[1:])
    if car_root_cid != remote_cid:
        raise ValueError(f"CAR root CID mismatch: expected {remote_cid}, got {car_root_cid}")

    return {
        "car_url": f"{base}/epoch-{config['epoch']}.car",
        "car_cid": remote_cid,
        "source_published_sha256": remote_sha,
        "source_sha256_recomputed": False,
        "car_size_bytes": size,
        "car_header_version": car_header["version"],
        "car_root_cid_matches": True,
        "http_range_supported": True,
        "source_etag": headers.get("ETag"),
        "source_last_modified": headers.get("Last-Modified"),
        "range_probe_content_range": range_headers.get("Content-Range"),
        "range_probe_bytes": len(prefix),
    }


def load_source_slots(config: dict[str, Any], raw_dir: Path) -> tuple[list[int], str, Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    configured_path = config.get("source_slots_index_path")
    path = Path(configured_path).expanduser().resolve() if configured_path else raw_dir / f"epoch-{config['epoch']}.slots.txt"
    url = f"{config['source_base_url'].rstrip('/')}/{config['epoch']}.slots.txt"
    if path.is_file():
        if path.stat().st_size > MAX_SOURCE_INDEX_BYTES:
            raise ValueError(f"cached source slot index exceeded the {MAX_SOURCE_INDEX_BYTES}-byte safety limit")
        data = path.read_bytes()
    else:
        data, status, _ = http_bytes(url, timeout=180, max_bytes=MAX_SOURCE_INDEX_BYTES)
        if status != 200:
            raise ValueError(f"slots index returned HTTP {status}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + f".{os.getpid()}.part")
        temp.write_bytes(data)
        os.replace(temp, path)
    digest = sha256_bytes(data)
    slots = []
    for line_no, line in enumerate(data.decode("ascii").splitlines(), 1):
        if not line.strip():
            continue
        if not re.fullmatch(r"[0-9]+", line.strip()):
            raise ValueError(f"invalid slot value on source slots index line {line_no}")
        slots.append(int(line.strip()))
    if slots != sorted(set(slots)):
        raise ValueError("source slots index must be sorted and unique")
    start, end = int(config["start_slot"]), int(config["end_slot_exclusive"])
    index_start = int(config.get("source_index_start_slot", start))
    index_end = int(config.get("source_index_end_slot_exclusive", end))
    if index_end <= index_start or start < index_start or end > index_end:
        raise ValueError("pilot range lies outside the configured source-index epoch range")
    if not slots or not any(index_start <= slot < index_end for slot in slots):
        raise ValueError("source slot index contains no block slots in the configured epoch range")
    if slots[0] < index_start - 1 or slots[-1] > index_end:
        raise ValueError("source slot index extends beyond the configured epoch boundary allowance")
    return slots, digest, path


def epoch_rpc_config(config: dict[str, Any], target: Path) -> Path:
    epoch = int(config["epoch"])
    cid = config["car_cid"]
    base = config["source_base_url"].rstrip("/")
    index_root = f"{base}/epoch-{epoch}-{cid}-mainnet-"
    blocktime_index_uri = index_root + "slot-to-blocktime.index"
    cached_blocktime_index = config.get("slot_to_blocktime_index_path")
    if cached_blocktime_index:
        cached_path = Path(cached_blocktime_index).expanduser().resolve()
        if not cached_path.is_file():
            raise FileNotFoundError(f"cached slot-to-blocktime index does not exist: {cached_path}")
        blocktime_index_uri = cached_path.as_posix()
    entries = {
        "cid_to_offset_and_size": index_root + "cid-to-offset-and-size.index",
        "slot_to_cid": index_root + "slot-to-cid.index",
        "sig_to_cid": index_root + "sig-to-cid.index",
        "sig_exists": index_root + "sig-exists.index",
        "slot_to_blocktime": blocktime_index_uri,
        "blocks": f"{base}/{epoch}.slots.txt",
    }
    lines = [
        f"epoch: {epoch}",
        "version: 1",
        "data:",
        "  car:",
        f"    uri: {json.dumps(f'{base}/epoch-{epoch}.car')}",
        "  filecoin:",
        "    enable: false",
        "indexes:",
    ]
    for name, uri in entries.items():
        lines.extend([f"  {name}:", f"    uri: {json.dumps(uri)}"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def rpc_request(url: str, method: str, params: list[Any], timeout: int = 120) -> tuple[dict[str, Any], bytes]:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    payload = json.loads(raw.decode("utf-8"))
    if "error" in payload:
        raise RuntimeError(f"{method} RPC error: {payload['error']}")
    return payload, raw


def download_faithful_cli(config: dict[str, Any], target: Path) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    expected = config["faithful_cli"]["sha256"].lower()
    if target.is_file() and sha256_file(target) == expected:
        return sha256_file(target)
    part = target.with_name(target.name + ".part")
    if part.exists():
        part.unlink()
    request = urllib.request.Request(
        config["faithful_cli"]["url"],
        headers={"User-Agent": USER_AGENT},
    )
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(request, timeout=180) as response, part.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
    except Exception:
        if part.exists():
            part.unlink()
        raise
    actual = digest.hexdigest()
    if actual != expected:
        part.unlink()
        raise ValueError(f"faithful-cli v{config['faithful_cli']['version']} checksum mismatch: {actual}")
    os.replace(part, target)
    target.chmod(target.stat().st_mode | 0o111)
    return actual


def append_checkpoint(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write((json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def load_checkpoint(path: Path, slots_sha256: str) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    if not path.is_file():
        return result
    with path.open("rb") as stream:
        for line in stream:
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if record.get("source_slots_sha256") == slots_sha256 and isinstance(record.get("slot"), int):
                result[record["slot"]] = record
    return result


def save_raw_response(raw_dir: Path, slot: int, raw: bytes) -> tuple[Path, str, str]:
    blocks_dir = raw_dir / "blocks"
    blocks_dir.mkdir(parents=True, exist_ok=True)
    path = blocks_dir / f"slot-{slot:012d}.json.gz"
    temp = path.with_name(path.name + ".part")
    with temp.open("wb") as binary:
        with gzip.GzipFile(fileobj=binary, mode="wb", compresslevel=6, mtime=0) as compressed:
            compressed.write(raw)
        binary.flush()
        os.fsync(binary.fileno())
    os.replace(temp, path)
    return path, sha256_bytes(raw), sha256_file(path)


def load_raw_response(path: Path, raw_sha256: str, gzip_sha256: str) -> bytes | None:
    if not path.is_file() or sha256_file(path) != gzip_sha256:
        return None
    try:
        with gzip.open(path, "rb") as stream:
            raw = stream.read()
    except OSError:
        return None
    if sha256_bytes(raw) != raw_sha256:
        return None
    return raw


def choose_port(host: str) -> int:
    import socket

    with socket.socket() as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


FAITHFUL_RESTARTS = int(os.environ.get("SOLMEV_FAITHFUL_RESTARTS", "4"))
FAITHFUL_READY_GRACE_S = 120
EPOCH_FAIL_MARKERS = ("failed to create epoch", "still unavailable after initial reconciliation")
EPOCH_OK_RE = re.compile(r"Loaded \d+ blocks from blocks index for epoch")


def _read_from(path: Path, offset: int) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(offset)
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _wait_faithful_ready(process, url: str, log_path: Path, offset: int, startup_timeout: int, request_timeout: int):
    """("ok", getVersion result) once the RPC answers and the epoch index is loaded; ("retry", reason) when the
    epoch failed to load (e.g. HTTP 429 while opening a remote index), the process died, or the start timed out.
    If the RPC answers but no load marker appears within FAITHFUL_READY_GRACE_S, proceed as before."""
    deadline = time.monotonic() + startup_timeout
    version, grace_end = None, None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return "retry", f"faithful-cli exited with {process.returncode}"
        text = _read_from(log_path, offset)
        for line in text.splitlines():
            if any(m in line for m in EPOCH_FAIL_MARKERS):
                return "retry", "epoch did not load: " + line.strip()[-300:]
        if version is None:
            try:
                payload, _ = rpc_request(url, "getVersion", [], timeout=min(10, request_timeout))
                version, grace_end = payload.get("result"), time.monotonic() + FAITHFUL_READY_GRACE_S
            except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError):
                pass
        if version is not None and (EPOCH_OK_RE.search(text) or time.monotonic() >= grace_end):
            return "ok", version
        time.sleep(2)
    return "retry", f"faithful-cli did not become ready within {startup_timeout}s"


def start_faithful_rpc(binary: Path, config_path: Path, host: str, port: int, log_path: Path,
                       startup_timeout: int, request_timeout: int, max_cache_mb: int):
    """Context manager wrapper is defined lazily to avoid importing contextlib globally."""
    from contextlib import contextmanager

    @contextmanager
    def running():
        log_path.parent.mkdir(parents=True, exist_ok=True)
        command = [
            str(binary), "rpc", "--network", "mainnet", "--listen", f"{host}:{port}",
            "--max-cache", str(max_cache_mb), str(config_path),
        ]
        url = f"http://{host}:{port}/"
        reason = ""
        for attempt in range(FAITHFUL_RESTARTS + 1):
            offset = log_path.stat().st_size if log_path.exists() else 0
            log_handle = log_path.open("ab")
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT)
            try:
                status, value = _wait_faithful_ready(process, url, log_path, offset, startup_timeout, request_timeout)
                if status == "ok":
                    yield {"url": url, "process": process, "version_response": value}
                    return
                reason = value
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
                log_handle.close()
            if attempt == FAITHFUL_RESTARTS:
                break
            delay = min(600.0, 45.0 * 2 ** attempt) * random.uniform(0.7, 1.3)
            with log_path.open("ab") as fh:
                fh.write(f"\n[car_reader] restart {attempt + 1}/{FAITHFUL_RESTARTS} after {delay:.0f}s: {reason}\n".encode())
            time.sleep(delay)
        raise TimeoutError(f"faithful-cli not usable after {FAITHFUL_RESTARTS + 1} starts: {reason}; log: {log_path}")

    return running()
