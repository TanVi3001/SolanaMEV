#!/usr/bin/env python3
"""Verify the registry program accounts against Solana mainnet-beta RPC."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
REGISTRY_PATH = Path(__file__).with_name("registry.json")


def rpc_call(url: str, method: str, params: list[object]) -> dict[str, object]:
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    ).encode("utf-8")
    request = Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    last_error: Exception | None = None
    for attempt in range(4):
        try:
            with urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode("utf-8"))
            if "error" in result:
                raise RuntimeError(f"RPC error: {result['error']}")
            return result
        except HTTPError as error:
            last_error = error
            if error.code != 429 or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
            delay = float(retry_after) if retry_after else 0.75 * (2**attempt)
            time.sleep(delay)
        except (URLError, TimeoutError, json.JSONDecodeError, RuntimeError) as error:
            last_error = error
            if isinstance(error, RuntimeError) or attempt == 3:
                raise
            time.sleep(0.75 * (2**attempt))
    raise RuntimeError("RPC request failed") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rpc-url",
        default=os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL),
        help="Mainnet-beta JSON-RPC URL (or set SOLANA_RPC_URL).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the verification snapshot to this path instead of stdout.",
    )
    args = parser.parse_args()

    registry_bytes = REGISTRY_PATH.read_bytes()
    registry = json.loads(registry_bytes)
    program_rows = registry["programs"]
    program_ids = list(dict.fromkeys(row["program_id"] for row in program_rows))
    response = rpc_call(
        args.rpc_url,
        "getMultipleAccounts",
        [program_ids, {"commitment": "finalized", "encoding": "base64"}],
    )

    result = response.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("RPC response did not contain result.context and result.value")
    accounts = result.get("value")
    if not isinstance(accounts, list) or len(accounts) != len(program_ids):
        raise RuntimeError("RPC response account count does not match the registry")

    programs = []
    for program_id, account in zip(program_ids, accounts, strict=True):
        if account is None:
            programs.append(
                {"program_id": program_id, "exists": False, "executable": False}
            )
            continue
        encoded_data = account.get("data", ["", "base64"])[0]
        byte_length = len(base64.b64decode(encoded_data)) if encoded_data else 0
        programs.append(
            {
                "program_id": program_id,
                "exists": True,
                "executable": bool(account.get("executable")),
                "owner": account.get("owner"),
                "lamports": account.get("lamports"),
                "program_account_data_bytes": byte_length,
            }
        )

    parsed = urlparse(args.rpc_url)
    endpoint_host = parsed.hostname or "unknown"
    snapshot = {
        "cluster": "mainnet-beta",
        "commitment": "finalized",
        "rpc_endpoint_host": endpoint_host,
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "context_slot": result["context"]["slot"],
        "registry_sha256": hashlib.sha256(registry_bytes).hexdigest(),
        "program_count": len(programs),
        "all_present_and_executable": all(
            row.get("exists") and row.get("executable") for row in programs
        ),
        "programs": programs,
    }

    output = json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(output, end="")

    if not snapshot["all_present_and_executable"]:
        print("At least one registry address is missing or not executable.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
