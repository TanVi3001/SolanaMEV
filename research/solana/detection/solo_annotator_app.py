#!/usr/bin/env python3
"""M3-04 Solo Annotator — Fast, Conflict-Safe Local Web UI for labels_manual.csv.

Zero external dependencies (Python 3 standard library only).
Supports BOTH:
  - Pass 1: `labels_manual.csv` (writes `annotator_vi_label`, `annotator_vi_reason`)
  - Blind Pass 2: `labels_manual_pass2_blind.csv` (writes `annotator_vi_pass2_label`,
    `annotator_vi_pass2_reason`)

Safety guards against mislabeling & CSV corruption:
  1. Auto-detects Pass 1 vs Pass 2 columns from the CSV header (refuses unknown schemas).
  2. Verifies `sample_id` + `row_index` match on every save (HTTP 409 Conflict if mismatched).
  3. Validates label against VALID_LABELS (`positive`, `negative`, `ambiguous`, `insufficient_evidence`).
  4. Atomic save (`*.tmp` -> `os.replace`) with a one-time `.bak` backup on startup.
  5. 300 ms keyboard debounce on hotkeys (`1`/`2`/`3`/`4`) + Undo (`Z`) + Solscan 1-click links.

Usage:
  python solo_annotator_app.py --csv path/to/labels_manual.csv --port 8765
  python solo_annotator_app.py --demo   # creates a 5-row synthetic demo CSV and runs safety tests
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

VALID_LABELS = ("positive", "negative", "ambiguous", "insufficient_evidence")


class CsvAnnotationStore:
    """Thread-safe, atomic CSV store with row-ID conflict verification."""

    def __init__(self, csv_path: Path) -> None:
        self.csv_path = csv_path.resolve()
        if not self.csv_path.exists():
            raise FileNotFoundError(f"CSV not found: {self.csv_path}")
        self._lock = threading.Lock()
        self.fieldnames: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.mode: str = ""
        self.label_col: str = ""
        self.reason_col: str = ""
        self._load()
        # One-time safety backup before any edits
        bak = self.csv_path.with_suffix(self.csv_path.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(self.csv_path, bak)

    def _load(self) -> None:
        with self.csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                raise ValueError("CSV has no header row")
            self.fieldnames = list(reader.fieldnames)
            self.rows = [dict(r) for r in reader]

        if "sample_id" not in self.fieldnames:
            raise ValueError("CSV missing required 'sample_id' column")

        if "annotator_vi_pass2_label" in self.fieldnames:
            self.mode = "pass2_blind"
            self.label_col = "annotator_vi_pass2_label"
            self.reason_col = "annotator_vi_pass2_reason"
        elif "annotator_vi_label" in self.fieldnames:
            self.mode = "pass1"
            self.label_col = "annotator_vi_label"
            self.reason_col = "annotator_vi_reason"
        else:
            raise ValueError(
                "Unrecognized CSV schema: expected 'annotator_vi_label' or 'annotator_vi_pass2_label'"
            )

        # Ensure unique sample_ids
        ids = [r["sample_id"] for r in self.rows]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate sample_id detected in CSV; aborting to prevent mislabeling")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            labeled = sum(1 for r in self.rows if (r.get(self.label_col) or "").strip() in VALID_LABELS)
            counts = {lbl: 0 for lbl in VALID_LABELS}
            for r in self.rows:
                val = (r.get(self.label_col) or "").strip()
                if val in counts:
                    counts[val] += 1
            return {
                "csv_name": self.csv_path.name,
                "mode": self.mode,
                "label_col": self.label_col,
                "reason_col": self.reason_col,
                "total": len(self.rows),
                "labeled": labeled,
                "counts": counts,
                "rows": [
                    {
                        "row_index": i,
                        "sample_id": r.get("sample_id", ""),
                        "epoch": r.get("epoch", ""),
                        "slot": r.get("slot", ""),
                        "frontrun_sig": r.get("frontrun_sig", ""),
                        "victim_sig": r.get("victim_sig", ""),
                        "backrun_sig": r.get("backrun_sig", ""),
                        "pool": r.get("pool", ""),
                        "base_mint": r.get("base_mint", ""),
                        "target_mint": r.get("target_mint", ""),
                        "stratum": r.get("stratum", ""),
                        "detector_flag": "" if self.mode == "pass2_blind" else r.get("detector_flag", ""),
                        "label": (r.get(self.label_col) or "").strip(),
                        "reason": (r.get(self.reason_col) or "").strip(),
                    }
                    for i, r in enumerate(self.rows)
                ],
            }

    def update_row(
        self,
        *,
        row_index: int,
        sample_id: str,
        label: str,
        reason: str,
    ) -> dict[str, Any]:
        clean_label = label.strip()
        if clean_label != "" and clean_label not in VALID_LABELS:
            raise ValueError(f"Invalid label {clean_label!r}; allowed={VALID_LABELS} or empty (undo)")

        with self._lock:
            if not (0 <= row_index < len(self.rows)):
                raise IndexError(f"row_index {row_index} out of range")
            row = self.rows[row_index]
            if row.get("sample_id") != sample_id:
                raise RuntimeError(
                    f"CONFLICT: row {row_index} has sample_id={row.get('sample_id')!r}, "
                    f"but request sent {sample_id!r}"
                )
            prev_label = (row.get(self.label_col) or "").strip()
            row[self.label_col] = clean_label
            if self.reason_col in self.fieldnames:
                row[self.reason_col] = reason.strip()
            self._atomic_write()
            return {
                "ok": True,
                "row_index": row_index,
                "sample_id": sample_id,
                "prev_label": prev_label,
                "new_label": clean_label,
                "reason": reason.strip(),
            }

    def _atomic_write(self) -> None:
        tmp_path = self.csv_path.with_suffix(self.csv_path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=self.fieldnames)
            writer.writeheader()
            for r in self.rows:
                writer.writerow(r)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.csv_path)


HTML_UI = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>SolanaMEV M3-04 — Solo Annotator</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:20px; }
  .wrap { max-width: 960px; margin: 0 auto; }
  .bar { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:14px; }
  .badge { background:#1e293b; border:1px solid #334155; padding:6px 12px; border-radius:8px; font-size:13px; }
  .badge.blind { background:#4c1d95; border-color:#7c3aed; }
  .card { background:#1e293b; border:1px solid #334155; border-radius:12px; padding:18px; margin-bottom:14px; }
  .grid { display:grid; grid-template-columns: 160px 1fr; gap:8px 12px; font-size:14px; }
  .lbl { color:#94a3b8; font-weight:600; }
  a { color:#38bdf8; text-decoration:none; word-break:break-all; }
  a:hover { text-decoration:underline; }
  .btns { display:grid; grid-template-columns: repeat(4, 1fr); gap:10px; margin:14px 0; }
  button { padding:12px 10px; border:none; border-radius:8px; font-weight:700; cursor:pointer; font-size:14px; color:#fff; }
  .b-pos { background:#16a34a; } .b-neg { background:#dc2626; } .b-amb { background:#d97706; } .b-ins { background:#475569; }
  .b-nav { background:#334155; padding:8px 14px; font-weight:600; }
  button:hover { filter:brightness(1.1); }
  input[type=text] { width:100%; box-sizing:border-box; padding:10px; border-radius:8px; border:1px solid #475569; background:#0f172a; color:#f8fafc; font-size:14px; }
  .status { font-size:13px; color:#34d399; min-height:20px; margin-top:6px; }
  .warn { background:#78350f; border:1px solid #f59e0b; padding:8px 12px; border-radius:8px; margin-bottom:10px; font-size:13px; display:none; }
  code { background:#0f172a; padding:2px 6px; border-radius:4px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="bar">
    <h2 style="margin:0">SolanaMEV M3-04 — Solo Annotator</h2>
    <div id="modeBadge" class="badge">Loading...</div>
    <div id="progBadge" class="badge">0 / 0</div>
  </div>
  <div class="bar">
    <div>
      <button class="b-nav" onclick="step(-1)">← Trước (A)</button>
      <button class="b-nav" onclick="step(1)">Sau (D) →</button>
      <button class="b-nav" onclick="jumpNextUnlabeled()">Chưa gán kế tiếp (N)</button>
      <button class="b-nav" onclick="openAllSolscan()" style="background:#0284c7;">Mở cả 3 Tx Solscan (O)</button>
      <button class="b-nav" onclick="undoCurrent()">Xóa nhãn (Z)</button>
      <select id="filterSel" onchange="applyFilter()" style="padding:8px 10px; border-radius:8px; background:#1e293b; color:#e2e8f0; border:1px solid #475569; font-size:13px;">
        <option value="all">Lọc: Tất cả</option>
        <option value="unlabeled">Chưa gán</option>
        <option value="positive">Positive</option>
        <option value="negative">Negative</option>
        <option value="ambiguous">Ambiguous</option>
        <option value="insufficient_evidence">Insufficient</option>
      </select>
    </div>
    <div id="counts" style="font-size:13px; color:#94a3b8;"></div>
  </div>
  <div id="overwriteWarn" class="warn"></div>
  <div class="card">
    <div class="grid" id="metaGrid"></div>
  </div>
  <div class="card">
    <div style="margin-bottom:8px; font-size:13px; color:#94a3b8;">Ghi chú lý do (tùy chọn — gõ xong bấm nút nhãn bên dưới, hoặc bấm Esc để thoát ô nhập rồi nhấn phím 1/2/3/4):</div>
    <input type="text" id="reasonInput" placeholder="VD: Rõ Front-Victim-Back cùng pool, cùng attacker..." />
    <div class="btns">
      <button class="b-pos" onclick="saveLabel('positive')">[1] POSITIVE (Sandwich)</button>
      <button class="b-neg" onclick="saveLabel('negative')">[2] NEGATIVE (Không phải)</button>
      <button class="b-amb" onclick="saveLabel('ambiguous')">[3] AMBIGUOUS (Mơ hồ)</button>
      <button class="b-ins" onclick="saveLabel('insufficient_evidence')">[4] INSUFFICIENT</button>
    </div>
    <div id="statusMsg" class="status"></div>
  </div>
</div>
<script>
let STATE = null, VIEW = [], IDX = 0, LAST_KEY_TS = 0;
function solTx(sig){ return sig ? `<a target="_blank" href="https://solscan.io/tx/${sig}">${sig} ↗</a>` : '<span style="color:#64748b">(trống)</span>'; }
function solAcc(acc){ return acc ? `<a target="_blank" href="https://solscan.io/account/${acc}">${acc} ↗</a>` : '<span style="color:#64748b">(trống)</span>'; }
function applyFilter(keepSampleId=null){
  if(!STATE) return;
  const f = document.getElementById('filterSel').value;
  VIEW = STATE.rows.filter(r => f === 'all' ? true : (f === 'unlabeled' ? !r.label : r.label === f));
  if(keepSampleId){
    const pos = VIEW.findIndex(r => r.sample_id === keepSampleId);
    IDX = pos >= 0 ? pos : 0;
  } else {
    IDX = 0;
  }
  render();
}
function openAllSolscan(){
  if(!VIEW.length) return;
  const row = VIEW[IDX];
  [row.frontrun_sig, row.victim_sig, row.backrun_sig].filter(Boolean).forEach(sig => {
    window.open(`https://solscan.io/tx/${sig}`, '_blank', 'noopener');
  });
}
async function loadState(){
  const r = await fetch('/api/state');
  STATE = await r.json();
  const mb = document.getElementById('modeBadge');
  mb.textContent = `${STATE.csv_name} · ${STATE.mode === 'pass2_blind' ? 'BLIND PASS 2 (Intra-rater κ)' : 'PASS 1 (Solo Vĩ)'}`;
  mb.className = 'badge' + (STATE.mode === 'pass2_blind' ? ' blind' : '');
  VIEW = STATE.rows.slice();
  jumpNextUnlabeled(true);
}
function render(){
  if(!STATE) return;
  document.getElementById('counts').textContent = `Pos: ${STATE.counts.positive} | Neg: ${STATE.counts.negative} | Amb: ${STATE.counts.ambiguous} | Insuf: ${STATE.counts.insufficient_evidence}`;
  if(!VIEW.length){
    document.getElementById('progBadge').textContent = `Đã gán: ${STATE.labeled} / ${STATE.total} (Bộ lọc: 0 mẫu)`;
    document.getElementById('overwriteWarn').style.display = 'none';
    document.getElementById('metaGrid').innerHTML = '<div class="lbl">Thông báo</div><div>Không có mẫu nào khớp bộ lọc hiện tại.</div>';
    return;
  }
  IDX = Math.max(0, Math.min(VIEW.length - 1, IDX));
  const row = VIEW[IDX];
  document.getElementById('progBadge').textContent = `Đã gán: ${STATE.labeled} / ${STATE.total} (Xem ${IDX+1}/${VIEW.length})`;
  const warn = document.getElementById('overwriteWarn');
  if(row.label){
    warn.style.display = 'block';
    warn.innerHTML = `⚠️ Mẫu <b>${row.sample_id}</b> đã được gán nhãn: <code>${row.label}</code>. Bấm phím mới sẽ cập nhật đè nhãn này.`;
  } else { warn.style.display = 'none'; }
  document.getElementById('reasonInput').value = row.reason || '';
  const g = document.getElementById('metaGrid');
  g.innerHTML = `
    <div class="lbl">Sample ID</div><div><b>${row.sample_id}</b> · Epoch <code>${row.epoch}</code> · Slot <code>${row.slot}</code></div>
    <div class="lbl">Stratum / Flag</div><div><code>${row.stratum || 'blind'}</code> ${row.detector_flag ? '· ' + row.detector_flag : '(ẩn để tránh bias)'}</div>
    <div class="lbl">Frontrun Tx</div><div>${solTx(row.frontrun_sig)}</div>
    <div class="lbl">Victim Tx</div><div>${solTx(row.victim_sig)}</div>
    <div class="lbl">Backrun Tx</div><div>${solTx(row.backrun_sig)}</div>
    <div class="lbl">Pool / Mints</div><div>${solAcc(row.pool)}<br/><small>Base: ${row.base_mint} → Target: ${row.target_mint}</small></div>
  `;
}
async function saveLabel(label){
  if(!VIEW.length) return;
  const now = Date.now();
  if(now - LAST_KEY_TS < 300) return; // 300ms anti-double-tap guard
  LAST_KEY_TS = now;
  const row = VIEW[IDX];
  const reason = document.getElementById('reasonInput').value;
  const res = await fetch('/api/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({row_index: row.row_index, sample_id: row.sample_id, label, reason})
  });
  const data = await res.json();
  if(!res.ok){
    document.getElementById('statusMsg').style.color = '#f87171';
    document.getElementById('statusMsg').textContent = 'LỖI LƯU: ' + (data.error || res.statusText);
    return;
  }
  const prev = row.label;
  if(prev && STATE.counts[prev] !== undefined) STATE.counts[prev]--;
  if(label && STATE.counts[label] !== undefined) STATE.counts[label]++;
  if(!prev && label) STATE.labeled++;
  if(prev && !label) STATE.labeled--;
  row.label = label; row.reason = reason;
  document.getElementById('statusMsg').style.color = '#34d399';
  document.getElementById('statusMsg').textContent = `✓ Đã lưu nguyên tử ${row.sample_id} = "${label || '(trống)'}"`;
  const f = document.getElementById('filterSel').value;
  if(f !== 'all'){
    applyFilter();
  } else {
    if(label && IDX < VIEW.length - 1){ IDX++; }
    render();
  }
}
function undoCurrent(){ saveLabel(''); }
function step(d){ IDX = Math.max(0, Math.min(VIEW.length - 1, IDX + d)); render(); }
function jumpNextUnlabeled(fromStart=false){
  if(!VIEW.length){ render(); return; }
  const start = fromStart ? 0 : IDX + 1;
  for(let i = start; i < VIEW.length; i++){ if(!VIEW[i].label){ IDX = i; render(); return; } }
  for(let i = 0; i < start; i++){ if(!VIEW[i].label){ IDX = i; render(); return; } }
  render();
}
document.addEventListener('keydown', (e)=>{
  if(document.activeElement.tagName === 'INPUT'){
    if(e.key === 'Escape') document.activeElement.blur();
    return;
  }
  if(e.key === '1') saveLabel('positive');
  else if(e.key === '2') saveLabel('negative');
  else if(e.key === '3') saveLabel('ambiguous');
  else if(e.key === '4') saveLabel('insufficient_evidence');
  else if(e.key === 'o' || e.key === 'O') openAllSolscan();
  else if(e.key === 'a' || e.key === 'ArrowLeft') step(-1);
  else if(e.key === 'd' || e.key === 'ArrowRight') step(1);
  else if(e.key === 'n' || e.key === 'N') jumpNextUnlabeled();
  else if(e.key === 'z' || e.key === 'Z') undoCurrent();
});
loadState();
</script>
</body>
</html>
"""


def make_handler(store: CsvAnnotationStore) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                raw = HTML_UI.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif self.path == "/api/state":
                self._send_json(HTTPStatus.OK, store.snapshot())
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:
            if self.path != "/api/save":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            try:
                res = store.update_row(
                    row_index=int(body["row_index"]),
                    sample_id=str(body["sample_id"]),
                    label=str(body.get("label", "")),
                    reason=str(body.get("reason", "")),
                )
                self._send_json(HTTPStatus.OK, res)
            except RuntimeError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
            except (ValueError, IndexError, KeyError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return Handler


def run_demo_safety_tests() -> dict[str, Any]:
    """Create a 5-row synthetic Pass-1 + Pass-2 demo and verify zero conflicts / zero mislabeling."""
    from m3_04_annotation import build_stratified_sample, write_blind_recheck_csv, write_labels_csv

    tmp_dir = Path(tempfile.mkdtemp(prefix="solmev_annotator_demo_"))
    pools = {
        "flagged_m3_01": [
            {"epoch": 1064, "slot": 459653010 + i, "frontrun_sig": f"FR_SIG_{i}", "victim_sig": f"VIC_SIG_{i}",
             "backrun_sig": f"BR_SIG_{i}", "pool": "POOL_RAYDIUM_DEMO", "base_mint": "So111...", "target_mint": "EPjFW...",
             "detector_flag": "flagged_m3_01"}
            for i in range(4)
        ],
        "unflagged_negative_pool": [
            {"epoch": 1063, "slot": 459640010 + i, "frontrun_sig": "", "victim_sig": f"NEG_SIG_{i}",
             "backrun_sig": "", "pool": "POOL_ORCA_DEMO", "base_mint": "So111...", "target_mint": "EPjFW...",
             "detector_flag": "unflagged_negative_pool"}
            for i in range(4)
        ],
    }
    items, _ = build_stratified_sample(pools, total_unique=5, cross_check_count=2, annotator_mode="solo")
    p1_csv = tmp_dir / "demo_labels_manual.csv"
    p2_csv = tmp_dir / "demo_labels_manual_pass2_blind.csv"
    write_labels_csv(items, p1_csv)
    write_blind_recheck_csv(items, p2_csv)

    # Test 1: Pass 1 store & atomic save
    s1 = CsvAnnotationStore(p1_csv)
    assert s1.mode == "pass1" and s1.label_col == "annotator_vi_label"
    r0_id = s1.rows[0]["sample_id"]
    s1.update_row(row_index=0, sample_id=r0_id, label="positive", reason="demo test ok")

    # Test 2: Row-ID mismatch MUST raise Conflict (prevents labeling the wrong row)
    conflict_caught = False
    try:
        s1.update_row(row_index=0, sample_id="WRONG-ID", label="negative", reason="should fail")
    except RuntimeError:
        conflict_caught = True
    assert conflict_caught, "Row-ID conflict guard failed!"

    # Test 3: Invalid label MUST raise ValueError
    invalid_caught = False
    try:
        s1.update_row(row_index=0, sample_id=r0_id, label="typo_label", reason="should fail")
    except ValueError:
        invalid_caught = True
    assert invalid_caught, "Invalid label guard failed!"

    # Test 4: Verify untouched rows + disk reload integrity (no mislabeling of neighbors)
    s1_reload = CsvAnnotationStore(p1_csv)
    assert s1_reload.rows[0]["annotator_vi_label"] == "positive"
    assert s1_reload.rows[0]["annotator_vi_reason"] == "demo test ok"
    assert s1_reload.rows[0]["annotator_duy_label"] == ""
    assert all(r["annotator_vi_label"] == "" for r in s1_reload.rows[1:])

    # Test 5: Pass 2 blind mode writes strictly to pass2 column and hides detector_flag
    s2 = CsvAnnotationStore(p2_csv)
    assert s2.mode == "pass2_blind" and s2.label_col == "annotator_vi_pass2_label"
    snap2 = s2.snapshot()
    assert all(r["detector_flag"] == "" for r in snap2["rows"])
    p2_id = s2.rows[0]["sample_id"]
    s2.update_row(row_index=0, sample_id=p2_id, label="positive", reason="blind pass2 ok")
    s2_reload = CsvAnnotationStore(p2_csv)
    assert s2_reload.rows[0]["annotator_vi_pass2_label"] == "positive"

    return {
        "status": "ALL_5_SAFETY_TESTS_PASS",
        "demo_dir": str(tmp_dir),
        "pass1_csv": str(p1_csv),
        "pass2_csv": str(p2_csv),
        "checks": [
            "PASS 1: Auto-detect pass1 vs pass2_blind schema",
            "PASS 2: Row-ID mismatch rejected with Conflict (cannot label wrong row)",
            "PASS 3: Invalid label rejected (strict 4-label enum)",
            "PASS 4: Atomic save + reload integrity (neighbor rows & duy cols untouched)",
            "PASS 5: Blind Pass-2 hides detector_flag & writes only pass2 columns",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Path to labels_manual.csv or labels_manual_pass2_blind.csv")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--demo", action="store_true", help="Run automated safety & conflict tests on a 5-row demo")
    args = parser.parse_args()

    if args.demo:
        print(json.dumps(run_demo_safety_tests(), indent=2, ensure_ascii=False))
        return 0

    if not args.csv:
        parser.error("Provide --csv path/to/labels_manual.csv (or use --demo)")

    store = CsvAnnotationStore(args.csv)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store))
    url = f"http://127.0.0.1:{args.port}/"
    print(f"SolanaMEV Solo Annotator running at {url} (mode={store.mode}, rows={len(store.rows)})")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
