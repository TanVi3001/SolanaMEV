"""Execute the saved M1-04 SQL through Dune's SQL API and archive its CSV result."""

from __future__ import annotations

import argparse
from getpass import getpass
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASE = "https://api.dune.com/api/v1"
TERMINAL_STATES = {"QUERY_STATE_COMPLETED", "QUERY_STATE_FAILED", "QUERY_STATE_CANCELLED"}


def request_json(url: str, api_key: str, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(
        url,
        data=data,
        method=method,
        headers={
            "X-Dune-Api-Key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        # Do not include request headers or credentials in the exception output.
        detail = error.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"Dune API returned HTTP {error.code}: {detail}") from None
    except URLError as error:
        raise RuntimeError(f"Could not reach Dune API: {error.reason}") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sql", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--performance", choices=("small", "medium", "large"), default="small")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    args = parser.parse_args()

    api_key = os.environ.get("DUNE_API_KEY", "").strip()
    if not api_key and sys.stdin.isatty():
        api_key = getpass("Dune API key (input hidden): ").strip()
    if not api_key:
        print("No Dune API key was available; no request was sent. Run interactively to enter it privately or set DUNE_API_KEY in the process environment.", file=sys.stderr)
        raise SystemExit(2)

    sql = args.sql.read_text(encoding="utf-8").strip()
    if "{{" in sql or "}}" in sql:
        raise SystemExit("SQL contains an unresolved template marker; refusing to execute.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc)
    sql_sha256 = hashlib.sha256(sql.encode("utf-8")).hexdigest()
    execution_id = None
    status_history = []
    status = {}
    try:
        accepted = request_json(
            f"{API_BASE}/sql/execute",
            api_key,
            method="POST",
            body={"sql": sql, "performance": args.performance},
        )
        execution_id = accepted.get("execution_id")
        if not execution_id:
            raise RuntimeError("Dune accepted no execution ID; response omitted execution_id.")

        deadline = time.monotonic() + args.timeout_seconds
        while time.monotonic() < deadline:
            status = request_json(f"{API_BASE}/execution/{execution_id}/status", api_key)
            status_history.append({"observed_at_utc": datetime.now(timezone.utc).isoformat(), **status})
            state = status.get("state")
            if state in TERMINAL_STATES:
                break
            time.sleep(args.poll_seconds)
        else:
            raise TimeoutError(f"Dune execution did not reach a terminal state within {args.timeout_seconds} seconds.")

        metadata = {
            "schema_version": "1.0.0",
            "query_id": accepted.get("query_id", 0),
            "execution_id": execution_id,
            "state": status.get("state"),
            "performance": args.performance,
            "submitted_at_utc": started_at.isoformat(),
            "completed_or_stopped_at_utc": datetime.now(timezone.utc).isoformat(),
            "sql_path": args.sql.name,
            "sql_sha256": sql_sha256,
            "status_history": status_history,
            "result_csv": None,
        }
        if status.get("state") == "QUERY_STATE_COMPLETED":
            result_request = Request(
                f"{API_BASE}/execution/{execution_id}/results/csv",
                headers={"X-Dune-Api-Key": api_key, "Accept": "text/csv"},
            )
            try:
                with urlopen(result_request, timeout=120) as response:
                    csv_bytes = response.read()
            except HTTPError as error:
                detail = error.read().decode("utf-8", errors="replace")[:1000]
                raise RuntimeError(f"Dune CSV endpoint returned HTTP {error.code}: {detail}") from None
            (args.output_dir / "dune_trades.csv").write_bytes(csv_bytes)
            metadata["result_csv"] = "dune_trades.csv"
            metadata["result_csv_sha256"] = hashlib.sha256(csv_bytes).hexdigest()

        (args.output_dir / "dune_execution.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(json.dumps({key: metadata[key] for key in ("execution_id", "state", "performance", "result_csv", "result_csv_sha256") if key in metadata}, indent=2))
        if status.get("state") != "QUERY_STATE_COMPLETED":
            raise SystemExit(1)
    except (RuntimeError, TimeoutError) as error:
        failure = {
            "schema_version": "1.0.0",
            "status": "failed_or_timed_out",
            "error": str(error),
            "execution_id": execution_id,
            "last_state": status.get("state") if status else None,
            "status_history": status_history,
            "submitted_at_utc": started_at.isoformat(),
            "sql_path": args.sql.name,
            "sql_sha256": sql_sha256,
        }
        (args.output_dir / "dune_execution_error.json").write_text(
            json.dumps(failure, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(failure["error"], file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
