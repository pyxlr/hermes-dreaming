# Mnemosyne memory backend

Set `fact_source` to `mnemosyne` in the selected Hermes home's `dreaming.json`.
No export and no additional Python dependency are required.
The installed Mnemosyne Hermes provider must expose its tools to the selected runtime.

```json
{
  "fact_source": "mnemosyne",
  "precheck": {
    "actionable_keys": ["new_facts_reviewed", "promotions", "fact_decays", "conflicts", "md_decays", "quarantined", "alerts", "memory_pressure", "mnemosyne_duplicates"]
  }
}
```

## Store binding and privacy

The default store is `$HERMES_HOME/mnemosyne/data/mnemosyne.db`.
When `memory.mnemosyne.profile_isolation` is enabled, named profiles use `mnemosyne/data/banks/<sanitized-profile>/mnemosyne.db`, matching the provider's home-name fallback.
An explicit `fact_store_path` or `DREAM_FACT_STORE` selects a read-only source, but extraction refuses it unless it is the same file as the provider-bound store.
For a runtime using an explicit provider `agent_identity`, set `"mnemosyne": {"agent_identity": "research"}` in dreaming.json to mirror that identity.
This setting describes the existing provider binding and does not reconfigure Hermes or Mnemosyne.
When identity is unknown, do not guess a bank or enable extraction.
The adapter deliberately does not fall back to a standalone `MNEMOSYNE_DATA_DIR` when a Hermes home is supplied.
Existing directory symlinks are supported.

Only active `scope=global` rows from `working_memory` and `episodic_memory` participate.
Session-private rows, superseded rows and expired rows never enter the report.
Expiry comparisons use SQLite `julianday`, including timezone offsets; invalid expiry values fail closed.
Schemas missing visibility fields fail visibly rather than treating old rows as global.
Duplicate IDs across the two tiers are omitted because the provider's ID-only tools cannot address them unambiguously.
Importance is not truth confidence and is never mapped to Holographic trust.
The shared surface, canonical facts, persona and triples remain provider-owned and are not exported into this plugin's candidate pool.

## Enable extraction deliberately

Mnemosyne skips cron contexts by default.
The checker explains that block and the extraction gate remains asleep without advancing its cursor.
For native jobs, explicitly remove `cron` from the provider's existing `memory.mnemosyne.skip_contexts` list while retaining other exclusions you require.
For example:

```yaml
memory:
  provider: mnemosyne
  mnemosyne:
    skip_contexts: [flush, subagent, background, skill_loop]
```

This plugin never changes that setting itself.
Keep the `memory` toolset enabled because Hermes uses it to expose provider tools.
Restart the relevant runtime after authorized provider initialization changes.
Configuration checks prove intent, not successful initialization or tool availability; the agent must stop on a missing tool or `memory_unavailable` response.

## Native workflow

Candidates already reside in Mnemosyne and are not automatically copied into MEMORY.md or USER.md.
The nightly pass corroborates them, reports possible conflicts and decay, and presents bounded duplicate questions with both exact IDs and texts.
The model uses Mnemosyne tools for approved corrections and replacements, then reads exact IDs back.
Working-memory corrections may use `mnemosyne_update`; episodic corrections use Remember, readback and Invalidate because the installed provider updates working memories only.
Invalidation responses and recall exclusion must be verified; `mnemosyne_get` does not expose validity.
Extraction uses `mnemosyne_remember` with explicit global scope, disabled secondary extraction and original message provenance.
Queued or staged writes are reported as pending, never as saved; the job must not approve its own writes.
The provider owns embeddings, cache invalidation and write policy.
No script writes semantic changes directly to SQLite.

Sleep is not triggered automatically by this plugin.
Mnemosyne's own consolidation remains separate and requires an explicit request.
Holographic-only confirmations, trust feedback, keywords, bridge and task-outcome reports are not emulated with different meanings.
`--memory-outcomes` and `--memory-explain` continue to report unsupported for Mnemosyne.

## Verification and cron migration

From the checkout:

```bash
python3 skills/dreaming/scripts/dream.py --hermes-home /absolute/test/home --dry-run
python3 skills/dreaming/scripts/install.py --hermes-home /absolute/test/home --check
python3 skills/dreaming/scripts/install_cron.py --hermes-home /absolute/test/home --upgrade --dry-run
```

Run the cron installer with Hermes' interpreter when plugin registry or cron API access is needed.
After reviewing the preview, repeat the last command without `--dry-run` only when applying changes is authorized.
Recognized stock prompts migrate between providers; custom prompts are preserved and reported for manual adaptation.
Schedules, delivery, model pins and unrelated jobs retain the existing installer semantics.

## Cleanup and remaining boundaries

The sweep binds its copy index to the exact source database in `cache/dream-mnemosyne-store.json`.
A changed store or an existing unbound index prevents cleanup rather than scrubbing another provider's copies.
Use isolated state paths and a fresh copy index when migrating from Holographic; preserve the old diary and state as a backup.
For previously indexed IDs, deletion, expiry or supersession removes this plugin's copies using its existing payload, reject, cooldown, diary and cron-log scrub pipeline.
A missing, locked, corrupt or unsupported store does not imply deletion.
Cleanup does not delete Mnemosyne rows, Hermes source sessions or external backups.
Previously swept IDs remain obligations so delayed or restored copies are cleaned again, while active IDs and independent extra sources are preserved.
An ID that was never indexed cannot reliably identify older untagged copies.

Duplicate questions use cooldowns and reopen after an unanswered cron handover.
After a human says an exact reported pair is distinct, run `dream-reject.py --hermes-home /absolute/home --not-mnemosyne-duplicates <pair_key>` in a manual session.
The key must come from that home's current `cache/dream.json`; this changes only the question state, never the provider store.

Mnemosyne's get/update tools do not offer compare-and-swap.
Read-before-write and exact readback reduce accidental changes but do not guarantee an atomic replacement across concurrent writers.
Provider mutation behavior and model adherence must be validated in an isolated live Hermes profile before production rollout.
The automated suite exercises CLI/gate/installer behavior with disposable SQLite stores, not production provider writes or remote LLM calls.
