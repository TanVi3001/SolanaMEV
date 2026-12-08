"""Sourced, slot-aligned USD valuation for already-computed victim losses.

This module deliberately does not infer a victim's counterfactual loss from a
swap or a detector label.  It only values a token-denominated loss produced by
an explicitly named replay/measurement method and joins it to a sourced price
series using the latest observation at or before the victim slot.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlsplit


TOOL_VERSION = "e1-victim-usd-loss-v1.0.0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
USD_QUANTUM = Decimal("0.00000001")


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be a decimal number") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _required_text(row: Mapping[str, Any], key: str) -> str:
    value = str(row.get(key, "")).strip()
    if not value:
        raise ValueError(f"missing required field: {key}")
    return value


def _safe_source_uri(value: str) -> str:
    parsed = urlsplit(value)
    sensitive = re.compile(r"(key|token|secret|password|authorization|auth)", re.I)
    if parsed.username or parsed.password:
        raise ValueError("source_uri must not contain userinfo or credentials")
    if any(sensitive.search(key) for key, _ in parse_qsl(parsed.query, keep_blank_values=True)):
        raise ValueError("source_uri must not include credential-like query parameters")
    if parsed.fragment and sensitive.search(parsed.fragment):
        raise ValueError("source_uri must not include credential-like fragments")
    return value


@dataclass(frozen=True)
class VictimTokenLoss:
    case_id: str
    epoch: int
    victim_slot: int
    token_mint: str
    loss_amount_raw: int
    token_decimals: int
    loss_definition: str
    loss_method_version: str

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "VictimTokenLoss":
        result = cls(
            case_id=_required_text(row, "case_id"),
            epoch=int(row["epoch"]),
            victim_slot=int(row["victim_slot"]),
            token_mint=_required_text(row, "token_mint"),
            loss_amount_raw=int(row["loss_amount_raw"]),
            token_decimals=int(row["token_decimals"]),
            loss_definition=_required_text(row, "loss_definition"),
            loss_method_version=_required_text(row, "loss_method_version"),
        )
        if result.epoch < 0 or result.victim_slot < 0:
            raise ValueError("epoch and victim_slot must be non-negative")
        if result.loss_amount_raw < 0:
            raise ValueError("loss_amount_raw must be non-negative; encode only measured loss")
        if not 0 <= result.token_decimals <= 30:
            raise ValueError("token_decimals must be in [0, 30]")
        return result


@dataclass(frozen=True)
class PricePoint:
    token_mint: str
    slot: int
    price_usd: Decimal
    source_id: str
    source_uri: str
    source_sha256: str

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "PricePoint":
        result = cls(
            token_mint=_required_text(row, "token_mint"),
            slot=int(row["slot"]),
            price_usd=_decimal(row.get("price_usd"), "price_usd"),
            source_id=_required_text(row, "source_id"),
            source_uri=_safe_source_uri(_required_text(row, "source_uri")),
            source_sha256=_required_text(row, "source_sha256").lower(),
        )
        if result.slot < 0:
            raise ValueError("price slot must be non-negative")
        if result.price_usd <= 0:
            raise ValueError("price_usd must be greater than zero")
        if not SHA256_RE.fullmatch(result.source_sha256):
            raise ValueError("source_sha256 must be a lowercase 64-character SHA-256")
        return result


def value_victim_losses(
    losses: Iterable[VictimTokenLoss],
    prices: Iterable[PricePoint],
    *,
    join_tolerance_slots: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Value losses using a no-look-ahead as-of join and fail-closed coverage.

    Duplicate case IDs are rejected. Exact duplicate price rows are collapsed;
    conflicting prices at the same mint/slot are rejected instead of selecting
    a convenient source. A price after the victim slot is never used.
    """
    if join_tolerance_slots < 0:
        raise ValueError("join_tolerance_slots must be non-negative")

    loss_rows = list(losses)
    price_rows = list(prices)
    ids = [row.case_id for row in loss_rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case_id in victim loss input")
    definitions = {row.loss_definition for row in loss_rows}
    methods = {row.loss_method_version for row in loss_rows}
    if len(definitions) > 1 or len(methods) > 1:
        raise ValueError("loss definition/method must be consistent within a report")

    price_by_mint_slot: dict[tuple[str, int], PricePoint] = {}
    for point in price_rows:
        key = (point.token_mint, point.slot)
        previous = price_by_mint_slot.get(key)
        if previous is not None and previous != point:
            raise ValueError(f"conflicting price observations for mint/slot {key}")
        price_by_mint_slot[key] = point

    by_mint: dict[str, list[PricePoint]] = {}
    for point in price_by_mint_slot.values():
        by_mint.setdefault(point.token_mint, []).append(point)
    for points in by_mint.values():
        points.sort(key=lambda point: point.slot)

    output: list[dict[str, Any]] = []
    priced_total = Decimal(0)
    priced_count = 0
    for loss in sorted(loss_rows, key=lambda row: (row.epoch, row.victim_slot, row.case_id)):
        points = by_mint.get(loss.token_mint, [])
        slots = [point.slot for point in points]
        idx = bisect.bisect_right(slots, loss.victim_slot) - 1
        point = points[idx] if idx >= 0 else None
        age = loss.victim_slot - point.slot if point else None
        status = "PRICED"
        usd_value: Decimal | None = None
        if point is None:
            status = "NO_PRIOR_PRICE_FOR_MINT"
        elif age is None or age > join_tolerance_slots:
            status = "PRICE_STALE"
        else:
            token_amount = Decimal(loss.loss_amount_raw) / (Decimal(10) ** loss.token_decimals)
            usd_value = (token_amount * point.price_usd).quantize(USD_QUANTUM, rounding=ROUND_HALF_EVEN)
            priced_total += usd_value
            priced_count += 1

        output.append({
            "case_id": loss.case_id,
            "epoch": loss.epoch,
            "victim_slot": loss.victim_slot,
            "token_mint": loss.token_mint,
            "loss_amount_raw": loss.loss_amount_raw,
            "token_decimals": loss.token_decimals,
            "loss_amount_token": format(Decimal(loss.loss_amount_raw) / (Decimal(10) ** loss.token_decimals), "f"),
            "loss_definition": loss.loss_definition,
            "loss_method_version": loss.loss_method_version,
            "valuation_status": status,
            "price_slot": point.slot if point else None,
            "price_age_slots": age,
            "price_usd": format(point.price_usd, "f") if point else None,
            "usd_loss": format(usd_value, "f") if usd_value is not None else None,
            "price_source_id": point.source_id if point else None,
            "price_source_uri": point.source_uri if point else None,
            "price_source_sha256": point.source_sha256 if point else None,
        })

    total = len(loss_rows)
    complete = total > 0 and priced_count == total
    source_meta = sorted({(p.source_id, p.source_uri, p.source_sha256) for p in price_rows})
    report = {
        "schema_version": "solanamev.e1_victim_usd_loss.v1",
        "tool_version": TOOL_VERSION,
        "status": "COMPLETE_PRICED" if complete else ("BLOCKED_NO_CASES" if total == 0 else "BLOCKED_INCOMPLETE_PRICE_COVERAGE"),
        "join": {
            "type": "backward_asof_by_token_mint_and_slot",
            "join_tolerance_slots": join_tolerance_slots,
            "future_price_allowed": False,
        },
        "loss_definition": next(iter(definitions)) if definitions else None,
        "loss_method_version": next(iter(methods)) if methods else None,
        "case_count": total,
        "priced_case_count": priced_count,
        "unpriced_case_count": total - priced_count,
        "priced_case_coverage_pct": round(priced_count * 100.0 / total, 6) if total else None,
        "priced_subtotal_usd": format(priced_total.quantize(USD_QUANTUM, rounding=ROUND_HALF_EVEN), "f"),
        "paper_key_value_usd_m": (
            format((priced_total / Decimal(1_000_000)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN), "f")
            if complete else None
        ),
        "price_sources": [
            {"source_id": sid, "source_uri": uri, "source_sha256": digest}
            for sid, uri, digest in source_meta
        ],
        "scientific_limit": "This tool values externally computed token-denominated victim loss; it does not estimate the counterfactual loss itself.",
    }
    return output, report


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)


def _write_with_sha(path: Path, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    for target, content in ((path, payload), (sidecar, f"{digest}  {path.name}\n".encode("ascii"))):
        if target.exists():
            if target.read_bytes() != content:
                raise FileExistsError(f"refusing to overwrite differing artifact: {target}")
        else:
            _atomic_write(target, content)
    return digest


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--losses", required=True, type=Path, help="CSV with token-denominated measured victim loss")
    parser.add_argument("--prices", required=True, type=Path, help="CSV with sourced historical USD prices")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--join-tolerance-slots", required=True, type=int)
    args = parser.parse_args(argv)

    losses = [VictimTokenLoss.from_mapping(row) for row in _read_csv(args.losses)]
    prices = [PricePoint.from_mapping(row) for row in _read_csv(args.prices)]
    valued_rows, report = value_victim_losses(losses, prices, join_tolerance_slots=args.join_tolerance_slots)
    report["inputs"] = {
        "losses_path": args.losses.as_posix(), "losses_sha256": sha256_file(args.losses),
        "prices_path": args.prices.as_posix(), "prices_sha256": sha256_file(args.prices),
    }

    columns = list(valued_rows[0]) if valued_rows else [
        "case_id", "epoch", "victim_slot", "token_mint", "loss_amount_raw", "token_decimals",
        "loss_amount_token", "loss_definition", "loss_method_version", "valuation_status", "price_slot",
        "price_age_slots", "price_usd", "usd_loss", "price_source_id", "price_source_uri", "price_source_sha256",
    ]
    from io import StringIO
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(valued_rows)
    cases_path = args.output_dir / "victim-losses-usd.csv"
    report_path = args.output_dir / "victim-loss-report.json"
    _write_with_sha(cases_path, buffer.getvalue().encode("utf-8"))
    report["output_cases_csv_sha256"] = sha256_file(cases_path)
    report_payload = (json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_with_sha(report_path, report_payload)
    print(json.dumps({"status": report["status"], "case_count": report["case_count"], "priced_case_count": report["priced_case_count"], "paper_key_value_usd_m": report["paper_key_value_usd_m"], "report": report_path.as_posix()}, ensure_ascii=False))
    return 0 if report["status"] == "COMPLETE_PRICED" else 2


if __name__ == "__main__":
    sys.exit(run_cli())
