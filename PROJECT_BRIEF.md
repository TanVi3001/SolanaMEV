# SolanaMEV research project

## Purpose

This repository contains the reproducible source, research notes, and task-linked evidence for the Solana MEV study. The work is organized to match the M1–M7 milestone tracker and its supplementary verification tasks in Notion.

## Research direction

The current direction studies how Solana transaction ordering and protocol changes relate to MEV behavior, with feasibility work around transaction data coverage, DEX scope, labeling, replay, and later protocol-level analysis. The current proposal remains a research plan: this repository does not claim a validated research gap, ground-truth detector, or causal effect.

## Current status

- M1 environment and data pipeline are complete within their documented local and public-RPC fallback scope.
- M1-04 uses finalized public RPC because the Dune account is view-only. It is not a Dune result.
- M1-05 records local resource measurements and M2 projections. UIT HPC quota, SSH/VPN, Slurm, and GPU/MIG remain unverified under S-05.
- M2–M7 are roadmap frames; do not start data collection or analysis until explicitly planned and the required gates are met.

## Repository boundaries

Source code, pinned environment recipes, lockfiles, documentation, compact reports, and small public verification evidence belong here. Raw CAR/block data, Parquet datasets, caches, SIF images, temporary files, and machine-specific storage snapshots stay local and are excluded by .gitignore. The original paper and todo.docx are stored outside this repository.

## Source of truth

The Notion task tracker is authoritative for task status. The local task pages link each milestone/subtask to its source and evidence paths.
