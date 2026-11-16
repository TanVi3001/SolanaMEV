# M2-03 past-validator sidecar alias check — 2026-11-17

## Result

The public GCS metadata for `1020/past-validators.json` matches the size and provider MD5 of the previously full-audited `1019/validators.json`. The same holds for `1024/past-validators.json` versus `1023/validators.json`.

| Target schedule epoch | `past-validators.json` | Saved predecessor sidecar | Size + GCS MD5 |
|---:|---|---|---|
| 1020 | 1,772,482 bytes; `4ubJl2R0OfGfLv2Y7SMOGQ==` | `1019/validators.json`; 1,772,482 bytes; same MD5 | Match |
| 1024 | 1,774,050 bytes; `HHrlJs7dkfJU6bL5pzcxUQ==` | `1023/validators.json`; 1,774,050 bytes; same MD5 | Match |

This is a bounded metadata comparison, not an independent provider check. No object body was downloaded (`2` metadata requests; `0` payload bytes). Equal size and GCS MD5 are strong evidence that these are duplicate payloads; a fresh SHA-256 read-back of `past-validators.json` was not done.

## Why this does not close leader mapping

At pinned parser commit [`80676f563d29e43216ea15fe0eb69be65c36c4ce`](https://github.com/marinade-finance/solana-snapshot-parser/tree/80676f563d29e43216ea15fe0eb69be65c36c4ce), `StakeMeta` contains stake-account data, active/activating/deactivating delegation and its voter key ([source](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs#L20-L53)). The schedule generator instead reads `bank.epoch_vote_accounts(epoch)` and calls `leader_schedule_from_vote_accounts`, emitting both vote and node public keys ([source](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs#L962-L1077)). The previously audited predecessor sidecars have no node-identity field. A matching `past-validators.json` object therefore supplies no new mapping evidence in this screen.

This does not prove that no other historical source exists, reconstruct e1020/e1024, or explain the ValidBlocks e1064 omission. M2-03 remains `Chờ kiểm chứng`.

## Reproduction

From the repository root, with Python 3.11+ and network access:

```powershell
python research/solana/pipeline/audit_m2_03_past_validator_alias.py
```

The script reads the checked-in predecessor-sidecar audit and requests only GCS JSON object metadata for the two `past-validators.json` objects. It writes the machine-readable report to `research/solana/pipeline/evidence/m2-03/past-validator-sidecar-alias-20261117.json`.

## Evidence

- Prior full-sidecar report: [`validator-sidecar-full-probe-20261114-r1.json`](validator-sidecar-full-probe-20261114-r1.json), SHA-256 `91987e15637da00ecbebf1c403fd5944511c56d45cdb2c7deea3ce695b176d24`.
- Machine-readable result: [`past-validator-sidecar-alias-20261117.json`](past-validator-sidecar-alias-20261117.json).
- Script: [`audit_m2_03_past_validator_alias.py`](../../audit_m2_03_past_validator_alias.py).
