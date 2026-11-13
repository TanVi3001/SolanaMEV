# S-05 UIT access-path evidence — 2026-11-13

## Evidence collected

| Evidence | Observation | What it does not establish |
| --- | --- | --- |
| [UIT Data and IT Department guidance](https://phongdl.uit.edu.vn/huong-dan) | The page says users outside campus need to connect to the UIT network by VPN before accessing OpenStack. Its OpenVPN section distinguishes staff and student configuration files. | The guidance is about OpenStack; it does not state that VPN is required for `slurm.uit.edu.vn`, nor does it grant a Slurm account. |
| [UIT support forum: connecting to `slurm.uit.edu.vn`](https://forum.uit.edu.vn/t/xin-ho-tro-ket-noi-voi-slurm-uit-edu-vn/161197) | A May 2026 user reported successful OpenVPN and SSH login, followed by VS Code dynamic port-forwarding rejection. A UIT support reply said not to connect to Slurm using VS Code and suggested WinSCP. | This single support exchange does not document the general shell policy, permitted login method for this account, quota, partitions, GRES/MIG, or job limits. It is not evidence that this workstation can reach Slurm. |
| Project workstation, current read-only adapter check | Both `OpenVPN Data Channel Offload` and `OpenVPN TAP-Windows6` adapters report `Disconnected`. | No VPN connection was initiated. No SSH authentication, remote command, quota read, Slurm query, or GPU request was attempted. |
| Earlier project TCP probe | [`m1-05-hpc-access-probe-20261113.json`](m1-05-hpc-access-probe-20261113.json) records DNS resolution but TCP/22 timeouts to both resolved addresses, with no active VPN interface at that time. | It does not establish quota or compute allocation and is not a test from the UIT VPN. |

## Consequence for M2

The public UIT information improves the access checklist but does not open S-05. Do not use VS Code Remote-SSH for this host based on the UIT support reply. Before running the read-only [`collect_hpc_capacity.py`](collect_hpc_capacity.py), the account owner still needs the UIT-approved access path and confirmation that shell commands are permitted. Run the collector only on an approved login node; it submits no job. Check GPU visibility only inside an approved allocation.

No CAR or snapshot bodies were downloaded. The local E: volume has about 32.8 GB free in the latest disk check, while the research plan's full raw-plus-Parquet estimate is in terabytes. S-05 quota, scratch, Slurm, and GRES/MIG remain unverified, so broad M2 ingestion stays gated.

## Reproduction / review

- The public pages above are the primary references for the access-path observations; the forum response is support guidance, not a capacity record.
- Recheck the VPN adapter state with `Get-NetAdapter` filtered to OpenVPN/TAP/TUN adapters. This is read-only.
- Do not paste passwords, VPN profiles, SSH private keys, or account quota output into chat. Redact usernames and host paths before committing any capacity report.

**S-05 status: Chờ kiểm chứng.** The next evidence must come from the account's authorized UIT access and allocation, not from public documentation alone.
