# Native Mnemosyne support

## Goal

Support Mnemosyne as a first-class fact source and write target without changing the existing Holographic workflow.
Keep scripts deterministic and read-only against provider databases.
Use Mnemosyne tools for all semantic writes so embeddings, caches, provenance and approval policy remain provider-owned.

## Implementation

1. Add a standard-library SQLite adapter for active global working and episodic memories.
Resolve the profile-local store, including explicitly configured profile banks, and support an explicit source path without silently changing the provider binding.
Exclude expired, superseded, session-private and ambiguous identifiers before publishing any text.
2. Add provider-specific report routing and extraction instructions.
Mnemosyne candidates stay in Mnemosyne rather than being copied automatically into MEMORY.md or USER.md.
Use remember, get, update, invalidate and forget tools with explicit global scope, provenance and readback.
Keep deduplication and destructive changes approval-driven and never substitute importance for truth confidence.
3. Gate extraction on the selected provider, matching database, readable policy and explicit cron availability.
Keep existing provider skip contexts unchanged and explain any blocking configuration.
4. Reuse the existing copy-cleanup pipeline for deleted or inactive indexed Mnemosyne memories.
Never infer a deletion from an unreadable store, and never clean another profile or the shared surface.
5. Add provider-aware cron prompts, recognized-stock migration, installation diagnostics, examples and documentation.
Preserve custom prompts and existing schedules.

## Agreed verification seams

- Dream CLI and deterministic reports using disposable SQLite stores, including scope, expiry, duplicate IDs, read-only behavior and copy cleanup.
- Extraction gate including provider mismatch, cron skip policy, approval and source-path mismatch.
- Cron installer and stock prompt migration without installing production jobs.

Run targeted tests after each slice, then the complete unittest suite and CI Ruff rules.
Review the final diff and report any unverified live-provider behavior explicitly.
Do not commit, push, install the plugin or modify production memory/configuration as part of this implementation.

## Baseline

The checkout is clean on branch mnemosyne-support at e0d9551.
The baseline suite runs 1191 tests with six skips and one timing-sensitive failure in the screen-speed benchmark.
Investigate that benchmark separately without weakening its performance requirement.
