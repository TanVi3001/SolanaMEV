#!/usr/bin/env python3
"""Bounded, unauthenticated probe for Pipe's documented historical perf APIs."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


BASE_URL = "http://186.233.184.235:8080"
DEFAULT_EPOCHS = (1020, 1024)
DEFAULT_SLOT_RANGE = (440_640_000, 440_640_010)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def json_shape(body: bytes, *, truncated: bool) -> dict[str, Any]:
    if truncated:
        return {"parsed": False, "reason": "body_prefix_truncated"}
    try:
        value = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return {"parsed": False, "reason": type(exc).__name__}
    shape: dict[str, Any] = {"parsed": True, "top_level_type": type(value).__name__}
    if isinstance(value, dict):
        shape["top_level_keys"] = sorted(str(key) for key in value)
        for key, item in value.items():
            if isinstance(item, list):
                shape["first_list_key"] = str(key)
                shape["first_list_length"] = len(item)
                shape["first_item_keys"] = sorted(str(k) for k in item[0]) if item and isinstance(item[0], dict) else None
                break
    elif isinstance(value, list):
        shape["list_length"] = len(value)
        shape["first_item_keys"] = sorted(str(k) for k in value[0]) if value and isinstance(value[0], dict) else None
    return shape


def probe(url: str, *, timeout: float, max_body_bytes: int) -> dict[str, Any]:
    item: dict[str, Any] = {"url": url, "started_at_utc": utc_now()}
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "SolanaMEV-research-source-probe/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            prefix = response.read(max_body_bytes + 1)
            truncated = len(prefix) > max_body_bytes
            prefix = prefix[:max_body_bytes]
            item.update({
                "http_status": response.status,
                "content_type": response.headers.get("Content-Type"),
                "content_length_header": response.headers.get("Content-Length"),
                "body_prefix_bytes": len(prefix),
                "body_truncated": truncated,
                "body_prefix_sha256": hashlib.sha256(prefix).hexdigest(),
                "json_shape": json_shape(prefix, truncated=truncated),
                "body_prefix_utf8": prefix.decode("utf-8", errors="replace")[:1200],
            })
    except urllib.error.HTTPError as exc:
        item.update({"http_status": exc.code, "error": str(exc.reason)})
    except (TimeoutError, socket.timeout) as exc:
        item.update({"error_type": "timeout", "error": str(exc)})
    except urllib.error.URLError as exc:
        reason = exc.reason
        item.update({
            "error_type": "url_error",
            "error": f"{type(reason).__name__}: {reason}",
        })
    except OSError as exc:
        item.update({"error_type": type(exc).__name__, "error": str(exc)})
    item["finished_at_utc"] = utc_now()
    return item


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", nargs="+", type=int, default=list(DEFAULT_EPOCHS))
    parser.add_argument("--slot-start", type=int, default=DEFAULT_SLOT_RANGE[0])
    parser.add_argument("--slot-end", type=int, default=DEFAULT_SLOT_RANGE[1])
    parser.add_argument("--timeout-seconds", type=float, default=6.0)
    parser.add_argument("--max-body-bytes", type=int, default=16_384)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.slot_end < args.slot_start or args.timeout_seconds <= 0 or args.max_body_bytes < 1:
        parser.error("slot range, timeout, or body cap is invalid")

    urls = [f"{BASE_URL}/status.json"]
    urls.extend(f"{BASE_URL}/perf/leaders.json?epoch={epoch}" for epoch in args.epochs)
    urls.append(f"{BASE_URL}/perf/slots.json?from={args.slot_start}&to={args.slot_end}")
    started = utc_now()
    probes = [probe(url, timeout=args.timeout_seconds, max_body_bytes=args.max_body_bytes) for url in urls]
    report = {
        "schema_version": "m2-03.pipe-leader-endpoint-probe.v1",
        "started_at_utc": started,
        "finished_at_utc": utc_now(),
        "provider": "Pipe Network Solana mainnet",
        "authentication": "none; no API key or authorization header sent",
        "request_bounds": {
            "request_count": len(urls),
            "timeout_seconds_per_request": args.timeout_seconds,
            "max_body_bytes_per_response": args.max_body_bytes,
            "epoch_queries": args.epochs,
            "slot_range_query": [args.slot_start, args.slot_end],
        },
        "probes": probes,
        "interpretation": (
            "Endpoint connectivity and response schema only. A response is not treated as a complete, "
            "independently validated schedule unless all assigned slots, including slots without blocks, "
            "are documented and verified."
        ),
    }
    target = args.report.expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(target), "probe_count": len(probes), "errors": sum("error" in p for p in probes)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
