# e1020/e1024 predecessor validator-sidecar check

**Result:** `NOT_MET`; M2-03 remains `Chờ kiểm chứng`.

## Scope and results

The target schedule epochs are e1020 and e1024. The candidate predecessor sidecars are e1019 and e1023. For each sidecar, the existing probe requested only bytes `0-8191` of `validators.json`. Two runs produced the same semantic observations.

| Source object | Target epoch | Object bytes | Generation | Sampled first-record fields | Direct node identity in sample |
| --- | ---: | ---: | --- | --- | --- |
| e1019/validators.json | 1020 | 1,772,482 | `1787300758030596` | commission, credits, Jito fields, stake, vote_account | No |
| e1023/validators.json | 1024 | 1,774,050 | `1787933265469016` | commission, credits, Jito fields, stake, vote_account | No |

Run 1 and Run 2 matched on epoch, generation, ETag, size, top-level slot, and field list. An independent GCS JSON API listing matched each HTTP Range response on generation and size, and its base64 MD5 decoded to the response ETag. Report checksums were also verified by the offline cross-checker. Across both runs, the server returned 32,768 bytes total; no complete sidecar or snapshot body was downloaded.

## Why this does not reconstruct the schedule

The pinned [leader-schedule implementation](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs) builds slot assignments from `epoch_stakes(E)` and emits both the vote account and its node identity from the same leader row. The pinned [parser README](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/README.md) states that `epoch_stakes(E)` is captured at the first slot of E−1. The pinned [stake-sidecar producer](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs) stores the stake delegation's voter pubkey in `validator`, which is not a node identity. The pinned [Buildkite workflow](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/.buildkite/snapshot-fetch-and-parse.yml) creates `past-validators.json` by copying the prior epoch's `validators.json`; it is not a separate schedule feed.

This evidence describes the complete first records in bounded prefixes. It is not a completeness assertion about all rows in the full objects and cannot be used as an assigned leader map. The full predecessor snapshots are approximately 110 GB each, while E: had 29,500,366,848 bytes free. No full object was fetched and no leader was imputed for skipped slots.

## Reproduction

From the repository root, run:

```powershell
python research\solana\pipeline\inspect_stake_sidecar_prefix.py `
  --epochs 1019 1023 --objects validators.json --timeout-seconds 20 `
  --report research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r1.json

python research\solana\pipeline\inspect_stake_sidecar_prefix.py `
  --epochs 1019 1023 --objects validators.json --timeout-seconds 20 `
  --report research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r2.json

python research\solana\pipeline\verify_predecessor_validator_prefix.py `
  --run1 research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r1.json `
  --run2 research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r2.json `
  --index-report research\solana\pipeline\evidence\m2-03\snapshot-index-probe-predecessor-20261114.json `
  --output research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-crosscheck-20261114.json

python -m unittest discover -s research\solana\pipeline\tests `
  -p 'test_m2_03_predecessor_validator_prefix.py' -v
```

The focused offline suite passed **6/6**. It checks matching reports, checksums, generation, size, MD5/ETag, byte range, rejection when a node identity unexpectedly appears in the sampled record, and rejection when the reports were produced by a different probe-script version.

## Evidence checksums

- Run 1 JSON: `ef4c2346066c84e19c934e959a1fc3f0656a647bed4b6997b57537fb63d39117`
- Run 2 JSON: `af24c6369b58109445213aad186da9026f5ae59fc34dce98879d12e1b72ab26d`
- GCS index JSON: `f50add13ae6bc6d5cd54287b0fc201849c3445744287959dd3df97fac23bb00b`
- Probe script: `a79a515cb6b25923bcc1fbf5015e8b710324949ccb58498db863b21fcae6af5e`
- Cross-check JSON: `8beb247b027b61841719a47ebaef86869df579ca87cfe24f60e14a12134a8335`

**Acceptance:** neither M2-03 DoD is met. The exact slot-to-leader source for the required frame and the e1064 −590 block-count discrepancy remain unresolved. S-05 is still unverified; this audit did not download CAR/snapshots or access HPC.
