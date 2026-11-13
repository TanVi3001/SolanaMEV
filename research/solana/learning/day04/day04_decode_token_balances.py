"""Day 04 â€” Read-only token balance and CPI analysis for Solana getTransaction JSON.

Usage:
    python day04_decode_token_balances.py transaction_raw.json
    python day04_decode_token_balances.py PATH_TO_JSON output.csv

No wallet or private key is required.
"""
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

input_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('transaction_raw.json')
output_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path('transaction_token_deltas.csv')

with input_path.open('r', encoding='utf-8-sig') as f:
    response = json.load(f)

if response.get('error'):
    raise ValueError(f"RPC error in file: {response['error']}")
tx = response.get('result')
if tx is None:
    raise ValueError('JSON result is null: no transaction to analyze')
meta = tx.get('meta')
if not isinstance(meta, dict):
    raise ValueError('Missing execution metadata: cannot read token balance records')

pre_records = meta.get('preTokenBalances')
post_records = meta.get('postTokenBalances')
if pre_records is None or post_records is None:
    raise ValueError('Missing preTokenBalances/postTokenBalances; cannot assume zeros')

def index_records(records):
    result = {}
    for row in records:
        key = (row['accountIndex'], row['mint'])
        if key in result:
            raise ValueError(f'Duplicate balance record key {key}')
        result[key] = row
    return result

pre = index_records(pre_records)
post = index_records(post_records)
keys = tx.get('transaction', {}).get('message', {}).get('accountKeys', [])
signatures = tx.get('transaction', {}).get('signatures', [])

rows = []
for idx, mint in sorted(set(pre) | set(post)):
    before = pre.get((idx, mint))
    after = post.get((idx, mint))
    sample = after or before
    amount_obj = sample['uiTokenAmount']
    decimals = int(amount_obj['decimals'])

    before_raw = None if before is None else int(before['uiTokenAmount']['amount'])
    after_raw = None if after is None else int(after['uiTokenAmount']['amount'])
    complete = before is not None and after is not None
    raw_delta = (after_raw - before_raw) if complete else None
    token_delta = (Decimal(raw_delta) / Decimal(10 ** decimals)) if complete else None

    key_item = keys[idx] if 0 <= idx < len(keys) else None
    account_pubkey = (key_item.get('pubkey') if isinstance(key_item, dict)
                      else key_item if isinstance(key_item, str) else '')

    rows.append({
        'slot': tx.get('slot', ''),
        'signature': signatures[0] if signatures else '',
        'account_index': idx,
        'token_account': account_pubkey,
        'mint': mint,
        'token_authority_owner': sample.get('owner') or '',
        'decimals': decimals,
        'pre_amount_raw': '' if before_raw is None else before_raw,
        'post_amount_raw': '' if after_raw is None else after_raw,
        'delta_raw': '' if raw_delta is None else raw_delta,
        'delta_tokens': '' if token_delta is None else format(token_delta, 'f'),
        'evidence_status': 'complete_pre_post' if complete else 'missing_pre_or_post',
    })

columns = [
    'slot', 'signature', 'account_index', 'token_account', 'mint',
    'token_authority_owner', 'decimals', 'pre_amount_raw',
    'post_amount_raw', 'delta_raw', 'delta_tokens', 'evidence_status',
]
with output_path.open('w', encoding='utf-8-sig', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)

print(f'Slot: {tx.get("slot")}')
print(f'Token balance records: {len(rows)}')
for row in rows:
    print(f'  index {row["account_index"]}: '
          f'{row["mint"][:8]}... delta={row["delta_tokens"] or "UNKNOWN"} '
          f'({row["evidence_status"]})')
print(f'Exported: {output_path}')

print('CPI instructions:')
for group in meta.get('innerInstructions') or []:
    print(f'  top-level instruction index {group.get("index")}:')
    for ins in group.get('instructions', []):
        print(f'    programId={ins.get("programId") or ins.get("programIdIndex")}, '
              f'stackHeight={ins.get("stackHeight")}')