# S-05 HPC UIT verification — 2026-11-16 follow-up

**Notion status remains:** Chờ kiểm chứng.  
**Scope:** S-05 audit and controlled smoke-test readiness only. No M2 collection, training, GPU workload, or Slurm job was run.

## Evidence provenance

The HPC observations below were pasted by the user from a PuTTY session on 2026-11-16. Codex did not execute remote commands: no HPC terminal is connected to this workspace, and no SSH credential or new access path was used. The earlier 2026-11-15 readiness report remains a local-workstation snapshot and is not overwritten by this follow-up.

## Phase A — repository and task audit

- Read repository instructions in AGENTS.md, PROJECT_BRIEF.md, README.md, research/solana/README.md, tasks/S/README.md, tasks/M1/M1-05.md, the S-05 readiness report, and the environment/pipeline/job guides.
- Reviewed research/solana/validation/collect_hpc_capacity.py and the existing J1 Slurm submit/worker scripts. The collector is read-only but invokes nvidia-smi when run; do not run it on login01. The J1 submit wrapper is an ingestion-array workflow guarded by SOLMEV_HPC_PROFILE_VERIFIED=1 and is not a smoke-test command.
- No dedicated S-05 CPU smoke job template or HPC job log exists. The existing local SIF smoke is historical local-runtime evidence, not HPC runtime evidence.
- Git at audit: main at 83a77e1, aligned with origin/main. Three pre-existing untracked user outputs were present and left untouched: research/solana/data/analysis/, research/solana/pipeline/alpenglow_pre_post_qc.py, and research/solana/pipeline/evidence/m2-drive-storage/drive_storage_probe_result_v1.json.
- Phase A result: PASS. No workload was run during the audit.

## Phase B — read-only observations supplied by the user

| Check | Observed result | Classification and boundary |
|---|---|---|
| SSH/login | User reports successful SSH to login01. | VERIFIED as user-provided evidence; not re-executed by Codex. |
| Slurm/account | Slurm 25.05.8; association account uit. | VERIFIED as user-provided output; no job has been submitted. |
| Shared filesystems | /home reported 2.4T available; /datastore reported 81T available; user directory exists. | VERIFIED as shared-filesystem observations only. These do not establish a personal/project quota. |
| Storage quota | quota command absent; lfs quota unavailable. | UNKNOWN. Per-user/project quota, inode limits, scratch allocation, and retention remain unverified. |
| Partitions/GRES | defq, full, large, normal, and small reported up; MIG profiles 1g.18gb, 2g.35gb, 3g.71gb, and 7g.141gb visible in sinfo. | VERIFIED as cluster inventory supplied by user. The transcript does not prove account authorization for small/normal or CPU-only job access. |
| QOS limits | Four QOS rows were returned; details below. | VERIFIED as user-provided configuration output; this is not a storage quota or a successful allocation. |
| Runtime | Python 3.12.13 available; Python 3.11 and uv not found in the observed PATH. Apptainer/Singularity not found. | PARTIAL. The pinned SolanaMEV HPC runtime is not verified; the existing local SIF does not prove HPC execution. |
| Module discovery | module avail apptainer returned no candidate; module spider apptainer returned “Invalid command 'spider'”. | UNKNOWN. This module implementation does not support spider; the cluster's supported container runtime remains unidentified. |
| Existing user jobs | No current-user queue query is present in the supplied output. | UNKNOWN. Must check before any submit attempt. |
| Partition authorization | No scontrol show partition detail or CPU job result is present. | UNKNOWN. Must check before a CPU smoke test. |

### QOS limits observed

| QOS | Max wall/job | Max jobs | Max submitted | Max resources/job | Max resources/user |
|---|---:|---:|---:|---|---|
| mig1-18 | 3 days | 3 | 50 | 4 CPU, 56G RAM, one 1g.18gb MIG | 12 CPU, 168G RAM, up to three 1g.18gb MIG |
| mig2-35 | 3 days | 5 | 50 | 8 CPU, 64G RAM, one 2g.35gb MIG | 24 CPU, 192G RAM, up to five 2g.35gb MIG |
| mig3-71 | 3 days | 3 | 50 | 16 CPU, 128G RAM, one 3g.71gb MIG | 48 CPU, 384G RAM, up to three 3g.71gb MIG |
| mig7-141 | 3 days | 3 | 50 | 32 CPU, 256G RAM, one 7g.141gb MIG | 96 CPU, 768G RAM, up to three 7g.141gb MIG |

The GVHD rule of at most three concurrent jobs per account is stricter than mig2-35's QOS value of five and remains the effective cap. MaxTRESMins, GrpTRES, and GrpTRESMins were blank in the output; no GPU-hour budget can be inferred. QOS limits do not demonstrate access to a specific partition, allocation success, filesystem quota, or throughput.

## Phase C — CPU smoke test

**BLOCKED — not submitted and no job script prepared for submission.** Preconditions still missing: account access to a CPU-only job in small or normal is not demonstrated, current queue usage is unknown, and detailed partition restrictions have not been read. The only safe next step is the prepared read-only check script listed below. Do not set SOLMEV_HPC_PROFILE_VERIFIED or invoke the J1 submit wrapper based on these partial observations.

## Phase D — MIG smoke test

**BLOCKED — not run.** No CPU smoke has passed, no GRES allocation has been granted, and no GPU visibility check was run inside a compute-node allocation. The inventory and QOS caps do not establish a successful MIG allocation.

## Phase E — quota and runtime

- Shared filesystem free space is known only from the supplied df output; personal/project quota and retention are UNKNOWN.
- The available HPC Python is 3.12.13; the pinned project runtime targets Python 3.11 and needs PyArrow/Polars/DuckDB/PyTorch/PyG. No dependency environment was verified on HPC.
- Apptainer/Singularity is UNKNOWN/BLOCKED on the cluster. Do not install system packages or rebuild the existing local SIF for this task.
- The representative 48–60 MIG GPU-hour budget is UNKNOWN. It cannot be estimated from inventory/QOS limits or nvidia-smi alone.

## Phase F — prepared read-only follow-up

Script: research/solana/validation/s05-hpc-readonly-followup.sh  
State: **PREPARED — NOT EXECUTED**. It checks the current user's Slurm queue, the small/normal partition configuration, and the module command help. It does not submit jobs, request GPUs, write files, inspect credentials, or run collection.

After transferring the script to the user-owned datastore directory using the approved file-transfer method, run:

    bash /datastore/dungtrt/s05-hpc-readonly-followup.sh

Copy the complete terminal output back for review. The script output is not yet an HPC log; it only becomes evidence after execution and review. Keep stdout/stderr in the user's PuTTY transcript; do not create a broad dataset or run a collector that calls nvidia-smi on login01.

## Acceptance status

| S-05 Definition of Done item | Result | Evidence boundary |
|---|---|---|
| Report quota/actual limits or clearly identify blockers | PASS | QOS limits recorded; personal/project quota explicitly UNKNOWN because quota tools were unavailable. |
| Evidence that a Slurm job works | BLOCKED | No job submitted; partition authorization and current queue are not established. |
| Suitable MIG configuration, if permission exists | PARTIAL | Cluster GRES inventory and QOS caps observed; no allocation or account/partition authorization evidence. |
| SolanaMEV HPC runtime or viable alternative verified | BLOCKED | Python 3.12 only in observed PATH; uv and container runtime not found; dependencies not verified. |
| Reproducible logs and scripts | PARTIAL | Existing local collector/J1 scripts reviewed and a read-only follow-up script prepared; no HPC job log exists. |
| Representative pilot sufficient to assess 48–60 MIG GPU-hours | BLOCKED | No MIG allocation or representative pilot; QOS/inventory are insufficient. |
| Final report checked against GVHD rules | PASS | Rules are recorded; no login-node workload, large partition, GPU job, or collection was run. |

**Fully evidenced: 2/7 criteria; partial: 2/7; blocked: 3/7.** S-05 remains Chờ kiểm chứng. No Notion status change is justified.

## Actions not taken

No SSH credential was read or used; no admin/GVHD contact was made; no quota package was installed; no project/HPC data was changed or deleted; no Slurm job, GPU check, container run, or M2 collection was executed; no existing user outputs were staged, committed, or pushed.

## Phase B follow-up — partition and queue evidence — 2026-11-16

**Source:** a second user-pasted PuTTY transcript. The first pasted attempt included a bracketed-paste control prefix and an incomplete shell block; the subsequent complete run returned the results below. Codex did not execute these remote commands.

- Identity output: user dungtrt, host login01.
- The user-scoped squeue output showed one job (42457) in PENDING on normal and no RUNNING jobs. This job is left untouched. This is a user-scoped queue snapshot, not yet an account-wide count for account uit.
- scontrol reports both small and normal UP, AllowAccounts=uit, and AllowQos includes mig1-18, mig2-35, mig3-71, mig7-141 plus their unlimited variants. The account association and partition configuration are consistent with using account uit and the standard mig1-18 QOS on small. This is configuration evidence, not proof of a successful allocation.
- module --help identifies Environment Modules 4.6.0; this command set has no spider subcommand. The prior module avail apptainer result had no candidate. The cluster runtime is still UNKNOWN.

### CPU smoke gate — status correction

The partition-configuration check is now satisfied for small/normal. The user's queue shows one pending and zero running jobs, but the GVHD concurrency ceiling is stated per account. Account uit may be shared; therefore, the user-scoped queue is not sufficient to prove the account-wide limit. Phase C remains **BLOCKED — NOT SUBMITTED** until a read-only account-wide queue check confirms fewer than three RUNNING/COMPLETING jobs and fewer than 50 submitted jobs. No CPU job script has been prepared for submission yet.

Next read-only check in PuTTY:

    squeue -A uit -o "%i|%P|%T|%M"

This lists job ID, partition, state, and elapsed time without job names or usernames. If Slurm rejects account-wide visibility, record the error and do not submit. If the output is available and the account-wide caps permit one job, prepare exactly one 1-CPU, 256-MB, 2-minute smoke job on small with no GPU request. Preserve pending job 42457.

The current module help output ended at a colon prompt in the pasted transcript. If PuTTY is still waiting there, press q once to leave the help pager; do not interrupt an active job.

## Phase B account-wide queue result — 2026-11-16

**Source:** user-pasted output of squeue -A uit. It returned one account-visible job: ID 42458, partition normal, PENDING, elapsed 0:00. No RUNNING/COMPLETING job appeared in this account-wide snapshot. The account queue count is therefore 1/50 submitted-or-pending and 0/3 concurrent at the time of the query. This is a snapshot and can change before submission.

With account uit allowed on small and mig1-18 allowed by both the partition and association, the pre-submit configuration and account-queue gates now permit preparation of one CPU-only smoke job. The previous job 42457 was not inferred to have completed or been cancelled; it is not present in this account-scoped output. No existing job has been modified.

## Phase C — controlled CPU smoke job prepared

**State: PREPARED — NOT SUBMITTED.** Local scripts:

- research/solana/validation/s05-cpu-smoke-20261116.sbatch
- research/solana/validation/s05-submit-cpu-smoke-once-20261116.sh

The job requests account uit, partition small, QOS mig1-18, 1 task, 1 CPU, 256 MB RAM, and 2 minutes. It requests no GPU and performs no package installation, network access, training, or data ingestion. It prints the compute hostname, Python path/version, and working directory; verifies it is not on a login node and that its working directory is writable; and writes one tiny job-ID-named result file. Slurm stdout/stderr use unique job-ID filenames under the dedicated datastore smoke directory.

The submitter re-queries the account queue immediately before submission, stops at the GVHD caps of 50 submitted/pending or 3 running/completing jobs, and reserves a one-shot marker to prevent an accidental duplicate submission. If Slurm rejects the single submission, preserve the error and stop; do not alter the QOS or partition to retry.

To execute from the existing PuTTY session, first create the new project-specific directory and logs subdirectory on /datastore, then use the approved WinSCP transfer to place both scripts in that directory. Run only the one-shot submitter after confirming the transferred filenames. No HPC script has been transferred and no CPU job has been submitted in this workspace.

Phase D remains BLOCKED until the CPU smoke completes successfully and its .out/.err and Slurm state/exit code are reviewed. The 48–60 MIG GPU-hour pilot remains unmeasured. S-05 remains Chờ kiểm chứng.

## S-05 controlled smoke follow-up — 2026-11-17

**Evidence source:** PuTTY/PowerShell output pasted by the user. Codex did not connect to the HPC terminal or execute remote commands; no credentials were read or used. Per the Computer Use constraints for this environment, PuTTY terminal input/authentication is not automated. The next MIG step is therefore prepared for the user to run in the existing authenticated shell.

### Phase C — CPU smoke result

- Guarded submitter passed its account-wide queue gate (`submitted_or_pending=0`, `running_or_completing=0`) and submitted job `42466` to `small`, account `uit`, QOS `mig1-18`.
- Slurm accounting: `COMPLETED`, exit `0:0`, elapsed `00:00:00`; `ReqCPUS=1`, `AllocCPUS=2`; requested memory was 256 MB. The `.out` identified compute host `h200node01`, Python `3.12.13`, a writable datastore working directory, and `smoke_status=PASS`. The `.err` output was empty. The user also read back `cpu-smoke-42466.txt`, which reports `status=PASS`.
- The CPU allocation discrepancy is explained by the supplied scheduler configuration: `SelectType=select/cons_tres`, `SelectTypeParameters=CR_CORE_MEMORY`, and node topology `ThreadsPerCore=2`. Slurm's documentation says `CR_Core` allocates whole cores and counts all logical CPUs on each allocated core; one requested CPU is therefore accounted as two logical CPUs on this cluster. This is core-granularity accounting, not a batch-script error. See [Slurm configuration documentation](https://slurm.schedmd.com/slurm.conf.html).
- The reported `CPUAlloc=156` was node-wide at query time and is not attributed to job `42466`.

### Phase D — MIG smoke prepared, not executed

Prepared locally, **PREPARED — NOT EXECUTED**:

- `research/solana/validation/s05-mig-smoke-20261117.sbatch`: one `1g.18gb` MIG allocation, account `uit`, partition `small`, QOS `mig1-18`, one task, one requested CPU, 256 MB, maximum two minutes. The job records Slurm/host/GPU visibility, requires Slurm to expose a GPU allocation variable, and requires `nvidia-smi -L` to list at least one MIG device before PASS; it does not train, download models, or read research data.
- `research/solana/validation/s05-submit-mig-smoke-once-20261117.sh`: one-shot guard rechecks the live account queue, the `small` partition's account/QOS fields, and the `1g.18gb` GRES inventory before one `sbatch` attempt. It stops on unavailable/failed checks, the three-running or 50-submitted cap, or a previous attempt marker. It does not switch QOS or partition and does not retry.
- Dedicated remote destination: `/datastore/dungtrt/solanamev-s05-mig-smoke-20261117/`; logs are under `logs/`.

The live account queue has not been rechecked by Codex since the CPU job completed. The one-shot wrapper will refresh it immediately before submit. Because direct terminal input is not available to Codex in this session, **no MIG job was submitted**. This step remains pending user execution; a successful MIG result must include job ID, state/exit code, compute host, `.out`, and `.err`.

### Local artifact integrity check — 2026-11-17

- **Environment:** Windows PowerShell on the project workstation; local-only and read-only validation of the report, JSON and two prepared MIG scripts.
- **Checks:** parsed the report JSON; confirmed this follow-up heading occurs once; recalculated SHA-256 for the report, JSON, MIG batch script and guarded submitter and compared each result with its sidecar.
- **Result:** PASS for JSON parsing, unique report marker and 4/4 SHA-256 sidecars; PowerShell command exited 0. Static source review confirms the submitter is one-shot and fails closed on queue/partition/GRES checks.
- **Limit:** no local Bash runtime was available (the `bash.exe` entry is the WSL shim; Git Bash is absent), so Bash syntax was not runtime-tested. No remote transfer or submission occurred.
## Phase D submission — user-provided screenshot — 2026-11-17

**Evidence provenance:** screenshot supplied by the account owner. Codex did not connect to the HPC terminal or execute remote commands; no credentials were read or used.

- The first attempt pasted PowerShell continuation syntax into the PuTTY Bash prompt and produced Bash syntax/command-not-found errors. This attempt did not transfer the scripts. The following `pscp` command was run in PowerShell and showed all four files transferred at 100%.
- In the remote project directory, `sha256sum -c` reported `OK` for both `s05-mig-smoke-20261117.sbatch` and `s05-submit-mig-smoke-once-20261117.sh`.
- The guarded submitter reported `submitted_or_pending=0`, `running_or_completing=0`, `partition=small`, `account=uit`, `qos=mig1-18`, and `smallest_mig_gres=visible`; it submitted job **42471**.
- Expected logs: `/datastore/dungtrt/solanamev-s05-mig-smoke-20261117/logs/mig-42471.out` and `mig-42471.err`.

**Current result:** job 42471 is **SUBMITTED — RESULT NOT YET VERIFIED**. The screenshot does not show `squeue`/`sacct`, exit code, `.out`, `.err`, `nvidia-smi -L`, or `mig-smoke-42471.txt`; MIG smoke is not PASS yet. Do not resubmit. Next check only this job's state and logs, then record the result. S-05 remains **Chờ kiểm chứng**.
### Updated S-05 acceptance snapshot

| DoD criterion | Current result | Evidence boundary |
|---|---|---|
| Quota/limits reported or blocker identified | PASS | QOS limits are recorded; personal/project quota, scratch and retention remain explicitly UNKNOWN. |
| Slurm job works | PASS — user-provided | CPU smoke job `42466` completed successfully; no direct Codex HPC execution. |
| Suitable MIG configuration, if permission exists | PARTIAL | Partition/QOS/GRES configuration is present; allocation/visibility smoke is prepared but not executed. |
| SolanaMEV HPC runtime or viable alternative | BLOCKED | Python 3.12.13 is observed; pinned runtime/dependencies and Apptainer remain unverified. |
| Reproducible logs and scripts | PARTIAL | CPU and MIG scripts plus paths are recorded; CPU remote bytes were not SHA-256 read-back verified. |
| Representative 48–60 MIG GPU-hour pilot | BLOCKED | No MIG allocation/throughput pilot has run. |
| Final report checked against GVHD rules | PASS | CPU smoke complied; MIG script stays limited to `small`, smallest observed MIG, two minutes, and GPU visibility only. |

**Current count:** 3/7 PASS (including user-provided evidence), 2/7 PARTIAL, 2/7 BLOCKED. S-05 remains **Chờ kiểm chứng**. No dataset collection, training, admin contact, system package installation, or HPC data cleanup occurred.

**Next safe step at this report snapshot:** transfer the prepared MIG scripts and run the guarded submitter once. The user later provided evidence of transfer and submission; see the dated Phase D update below. Do not submit a duplicate.

## Phase D result analysis — 2026-11-17

**Evidence source:** terminal output pasted by the account owner. Codex did not connect to HPC or execute remote commands.

- Slurm accounting for job `42471`: `FAILED`, exit `6:0`, elapsed `00:00:00`, partition `small`, requested 1 CPU / 256M; allocated CPUs were 2 under the observed whole-core policy.
- The requested MIG allocation itself succeeded on `h200node01`: `CUDA_VISIBLE_DEVICES` was `MIG-d786d081-93a0-54a6-9564-8203656e6ec8`, and `nvidia-smi -L` listed `MIG 1g.18gb Device 0` with the same UUID. This verifies the requested profile was allocated and visible in the job.
- The job exited with code 6 because the script's original grep expression required single spaces. `nvidia-smi -L` aligns its columns with multiple spaces, so the validator returned a false negative after printing the MIG listing. The full `nvidia-smi` summary was not reached and `mig-smoke-42471.txt` was not created. This is a smoke-script defect, not a Slurm allocation denial.
- The local batch script is corrected to accept variable whitespace: `MIG[[:space:]]+[^[:space:]]+[[:space:]]+Device[[:space:]]+[0-9]+`. A local PowerShell regex-semantics check against the supplied `nvidia-smi -L` line passed, and the CUDA-visible MIG UUID matched the listed UUID. No local GNU grep/Bash runtime was available to execute that exact ERE.
- The script now differs from the version whose remote checksum passed before job `42471`; the corrected file has not been retransferred or rerun. The original S-05 request limited this smoke to one submitted job, so no second job is submitted automatically. A corrected repeat needs explicit scope authorization.

### Current interpretation

| Check | Result | Evidence |
|---|---|---|
| Slurm accepted a `gpu:1g.18gb:1` request | PASS | Job ran on `h200node01`; GPU/MIG environment was present. |
| MIG device visible in allocation | PASS | `CUDA_VISIBLE_DEVICES` MIG UUID matches the `MIG 1g.18gb` UUID in `nvidia-smi -L`. |
| Smoke script exit / result artifact | FAIL — validator false negative | Job exit `6:0`; error was the too-strict whitespace regex; result file absent. |
| Corrected validator, local semantic check | PASS | PowerShell regex equivalent matched the observed line and UUID. Exact Bash/grep runtime remains unverified. |
| End-to-end MIG smoke PASS | NOT ACHIEVED | Requires a corrected job completion; no repeat was submitted under the one-job constraint. |

**Revised S-05 DoD snapshot:** 4/7 PASS, 1/7 PARTIAL, 2/7 BLOCKED. “Suitable MIG configuration, if permission exists” is now PASS for allocation and visibility only. Reproducible runtime/logging remains PARTIAL because the smoke harness exited nonzero; approved SolanaMEV runtime and representative 48–60 MIG GPU-hour pilot remain BLOCKED. S-05 stays **Chờ kiểm chứng**.

**Decision under current scope:** do not submit a second job. The one-job allowance has been used; retain the verified MIG allocation/visibility evidence and classify the end-to-end smoke harness as failed due to the validator defect.
## Phase E — HPC runtime availability — user-provided output — 2026-11-17

**Evidence provenance:** read-only PuTTY output pasted by the account owner. Codex did not execute commands on HPC. No module was loaded, no package was installed, and no job was submitted.

- Filtered `module avail` output listed `python3` and `python312`; no Python 3.11, `uv`, Apptainer, or Singularity module appeared.
- `command -v` reported `python3.11`, `python311`, `uv`, `apptainer`, and `singularity` unavailable. Python 3.12.13 is at `/cm/local/apps/python3/bin/python3.12`.
- The repository environment manifest at `research/solana/environment/pyproject.toml` requires `requires-python = "==3.11.*"`. Python 3.12.13 therefore does not satisfy the pinned runtime; no dependency compatibility is claimed.
- Personal/project quota and scratch/retention are still UNKNOWN. The earlier `quota` and `lfs quota` commands were unavailable; shared `df` free space is not a personal quota.

**Phase E interpretation:** runtime remains BLOCKED; quota remains UNKNOWN. This updates evidence only and does not change the S-05 Notion status or DoD.