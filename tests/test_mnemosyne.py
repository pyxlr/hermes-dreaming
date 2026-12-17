"""Native Mnemosyne behavior through the dream CLI and extraction gate."""
import json
import contextlib
import io
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from test_fact_sources import FactSourceFixture
from test_dream import ROOT, _ts


class MnemosyneTests(FactSourceFixture):
    def setUp(self):
        super().setUp()
        self.db = self.home / "mnemosyne/data/mnemosyne.db"
        self.db.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            for table in ("working_memory", "episodic_memory"):
                conn.execute(f"CREATE TABLE {table} (id TEXT PRIMARY KEY, content TEXT, source TEXT, "
                             "timestamp TEXT, created_at TEXT, session_id TEXT, scope TEXT, importance REAL, "
                             "metadata_json TEXT, veracity TEXT, valid_until TEXT, superseded_by TEXT, "
                             "recall_count INTEGER, consolidated_at TEXT)")
        self.use(fact_source="mnemosyne")
        self.config = self.home / "dreaming.json"
        self.config.write_text(json.dumps(dict(self._old_config, fact_source="mnemosyne")))
        (self.home / "config.yaml").write_text("memory:\n  provider: mnemosyne\n")

    def memory(self, mid, text="Alex prefers morning training on Tuesdays", table="working_memory", **kw):
        row = dict(id=mid, content=text, source="preference", timestamp=_ts(1).isoformat(),
                   created_at=_ts(1).isoformat(), session_id="hermes_other", scope="global", importance=0.9,
                   metadata_json="{}", veracity="stated", valid_until=None, superseded_by=None,
                   recall_count=3, consolidated_at=None)
        row.update(kw)
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",
                         tuple(row.values()))

    def cli(self, *args):
        env = dict(os.environ, HERMES_HOME=str(self.home))
        env.pop("DREAM_FACT_STORE", None)
        env.pop("DREAM_FACT_SOURCE", None)
        result = subprocess.run([sys.executable, str(ROOT / "scripts/dream.py"),
                                 "--hermes-home", str(self.home), *args], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_cli_reads_both_tiers_and_excludes_private_expired_and_superseded(self):
        self.memory("wm-active")
        self.memory("em-active", table="episodic_memory")
        self.memory("private", scope="session", text="PRIVATE MUST NOT LEAK")
        self.memory("expired", valid_until=_ts(2).isoformat(), text="EXPIRED MUST NOT LEAK")
        self.memory("superseded", superseded_by="wm-active", text="OLD MUST NOT LEAK")
        self.memory("bad-date", valid_until="not-a-date", text="BAD DATE MUST NOT LEAK")
        before = self.db.read_bytes()
        result = self.cli("--dry-run")
        self.assertIn("facts: 2", result.stdout)
        self.assertNotIn("MUST NOT LEAK", result.stdout + result.stderr)
        self.assertEqual(self.db.read_bytes(), before)
        facts = __import__("test_dream").dream.load_facts()
        self.assertEqual({f["fact_id"] for f in facts}, {"wm-active", "em-active"})
        self.assertEqual(facts[0]["trust_score"], 0.5)
        self.assertEqual(facts[0]["origin"], "said")

    def test_ambiguous_ids_are_never_published(self):
        self.memory("collision", text="COLLISION MUST NOT LEAK")
        self.memory("collision", table="episodic_memory", scope="session")
        self.assertIn("facts: 0", self.cli("--dry-run").stdout)

    def test_native_report_routes_existing_candidates_without_copying_files(self):
        self.memory("candidate")
        out = self.run_dream()
        self.assertEqual(out["memory_backend"]["provider"], "mnemosyne")
        self.assertFalse(out["memory_backend"]["writes_available"])
        self.assertIn("skips cron", out["memory_backend"]["write_note"])
        self.assertEqual(self.mem_md.read_text(), "")
        candidates = out["new_facts"] + out["promotions"]
        self.assertEqual(candidates[0]["memory_provider"], "mnemosyne")
        self.assertTrue(candidates[0]["already_stored"])

    def gate(self):
        from test_extract_precheck import extract
        from test_dream import dream
        saved = extract._dream, extract.HOME, extract.STATE
        extract._dream, extract.HOME, extract.STATE = lambda: dream, self.home, self.home / "extract.json"
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                extract.main()
        finally:
            extract._dream, extract.HOME, extract.STATE = saved
        return json.loads(out.getvalue()), err.getvalue()

    def test_extraction_opens_only_after_explicit_cron_enablement(self):
        for i in range(4):
            self.add_message(f"Morning training on Tuesdays message {i}", days_ago=i+1)
        self.use(fact_source="mnemosyne", extract={"min_messages": 3})
        out, err = self.gate()
        self.assertEqual(out, {"wakeAgent": False})
        self.assertIn("skips cron", err)
        (self.home / "config.yaml").write_text(
            "memory:\n  provider: mnemosyne\n  write_approval: true\n  mnemosyne:\n    skip_contexts: []\n")
        out, err = self.gate()
        self.assertNotIn("wakeAgent", out, err)
        self.assertEqual(out["memory_backend"]["provider"], "mnemosyne")
        self.assertIn("mnemosyne_remember", out["task"])
        self.assertNotIn("fact_store add", out["task"])

    def test_extraction_refuses_another_database_without_advancing_cursor(self):
        (self.home / "config.yaml").write_text(
            "memory:\n  provider: mnemosyne\n  mnemosyne:\n    skip_contexts: []\n")
        self.use(fact_source="mnemosyne", fact_store_path=str(self.home / "other.db"))
        out, err = self.gate()
        self.assertEqual(out, {"wakeAgent": False})
        self.assertIn("differs", err)
        self.assertFalse((self.home / "extract.json").exists())

    def test_cleanup_removes_deleted_fact_copies_and_keeps_live_rows(self):
        from test_dream import dream
        self.memory("gone")
        self.memory("live", text="Alex uses a bicycle for commuting")
        dream.forget_sweep(home=str(self.home))
        cache = self.home / "cache"
        cache.mkdir(exist_ok=True)
        (cache / "dream.json").write_text(json.dumps({"new_facts": [
            {"fact_id": "gone", "content": "Alex prefers morning training on Tuesdays"},
            {"fact_id": "live", "content": "Alex uses a bicycle for commuting"}]}))
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("DELETE FROM working_memory WHERE id='gone'")
        before = self.db.read_bytes()
        summary = dream.forget_sweep(home=str(self.home))
        self.assertFalse(summary["errors"])
        self.assertGreater(summary["payload"], 0)
        self.assertEqual([f["fact_id"] for f in json.loads((cache / "dream.json").read_text())["new_facts"]],
                         ["live"])
        self.assertEqual(self.db.read_bytes(), before)

    def test_corrupt_store_never_implies_deleted_copies(self):
        from test_dream import dream
        self.memory("keep")
        dream.forget_sweep(home=str(self.home))
        cache = self.home / "cache"
        payload = cache / "dream.json"
        payload.write_text('{"new_facts":[{"fact_id":"keep","content":"keep me"}]}')
        self.db.write_bytes(b"not a database")
        summary = dream.forget_sweep(home=str(self.home))
        self.assertTrue(summary["errors"])
        self.assertIn("keep me", payload.read_text())

    def test_cron_prompts_select_mnemosyne_and_migrate_only_stock(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("mnemo_cron_test", ROOT / "scripts/install_cron.py")
        assert spec is not None and spec.loader is not None
        cron = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cron)
        cron.HOME = self.home
        night, extract = cron.provider_prompts()
        self.assertIn("mnemosyne_get", night)
        self.assertIn("mnemosyne_remember", extract)
        self.assertEqual(cron.prompt_status({"script": cron.DREAM_SCRIPT, "prompt": cron.DREAM_PROMPT}),
                         "stale-stock")
        self.assertEqual(cron.prompt_status({"script": cron.DREAM_SCRIPT, "prompt": night}), "current")
        self.assertEqual(cron.prompt_status({"script": cron.DREAM_SCRIPT, "prompt": "my custom prompt"}),
                         "custom")

    def test_expiry_offsets_follow_chronological_order(self):
        self.memory("past-offset", valid_until="2000-01-01T23:00:00+14:00")
        self.memory("future-offset", valid_until="2999-01-01T00:00:00-12:00")
        from test_dream import dream
        self.assertEqual([f["fact_id"] for f in dream.load_facts()], ["future-offset"])

    def test_unsupported_schema_is_reported_without_private_data(self):
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("ALTER TABLE working_memory DROP COLUMN scope")
        result = self.cli("--dry-run")
        self.assertIn("unsupported Mnemosyne schema", result.stdout + result.stderr)

    def test_source_switch_never_cleans_the_previous_stores_index(self):
        from test_dream import dream
        self.memory("keep")
        dream.forget_sweep(home=str(self.home))
        other = self.home / "other.db"
        other.write_bytes(self.db.read_bytes())
        with contextlib.closing(sqlite3.connect(other)) as conn, conn:
            conn.execute("DELETE FROM working_memory")
        self.use(fact_source="mnemosyne", fact_store_path=str(other))
        errors = []
        self.assertEqual(dream.load_forgotten(errors=errors), {})
        self.assertIn("another database", errors[0])

    def test_duplicates_are_questions_not_database_mutations(self):
        self.memory("one")
        self.memory("two", table="episodic_memory")
        before = self.db.read_bytes()
        out = self.run_dream()
        pair = out["mnemosyne_duplicates"][0]
        self.assertTrue(pair["approval_required"])
        self.assertEqual({pair["keep"]["fact_id"], pair["copy"]["fact_id"]}, {"one", "two"})
        self.assertEqual(self.db.read_bytes(), before)

    def test_installer_dry_run_creates_native_prompts_without_writes(self):
        import shutil
        skill = self.home / "skills/dreaming"
        shutil.copytree(ROOT, skill)
        result = subprocess.run([sys.executable, str(ROOT / "scripts/install_cron.py"),
                                 "--hermes-home", str(self.home), "--upgrade", "--dry-run"],
                                env=dict(os.environ, HERMES_HOME=str(self.home)),
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        plans = json.loads(result.stdout)
        creates = [p for p in plans if p["action"] == "create"]
        self.assertEqual(len(creates), 3)
        night = next(p for p in creates if p["script"] == "dream-precheck.py")
        self.assertIn("mnemosyne_get", night["payload"]["prompt"])
        self.assertEqual(night["payload"]["enabled_toolsets"], ["memory"])
        self.assertFalse((self.home / "cron/jobs.json").exists())

    def test_night_gate_preserves_native_controls_and_duplicate_only_work(self):
        from test_dream import precheck
        data = {"stats": {}, "memory_backend": {"provider": "mnemosyne", "writes_available": False},
                "mnemosyne_duplicates": [{"keep": {"fact_id": "a"}, "copy": {"fact_id": "b"}}],
                "new_facts": [{"fact_id": "a", "memory_provider": "mnemosyne", "memory_store": "episodic",
                               "already_stored": True}]}
        payload = precheck.compact_payload(data)
        self.assertEqual(payload["memory_backend"], data["memory_backend"])
        self.assertEqual(payload["mnemosyne_duplicates"], data["mnemosyne_duplicates"])
        self.assertEqual(payload["new_facts"][0]["memory_store"], "episodic")
        self.assertTrue(payload["new_facts"][0]["already_stored"])

    def test_cleanup_preserves_active_extra_sources_and_rechecks_deleted_copies(self):
        from test_dream import dream
        source = self.home / "extra.jsonl"
        source.write_text('{"id":"alive","content":"A useful independent fact"}\n')
        self.use(fact_source="mnemosyne", extra_fact_sources=[
            {"label": "extra", "fact_source": "jsonl", "fact_store_path": str(source)}])
        self.memory("gone")
        dream.forget_sweep(home=str(self.home))
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("DELETE FROM working_memory")
        payload = self.home / "cache/dream.json"
        def copies():
            payload.write_text(json.dumps({"new_facts": [
                {"fact_id": "gone", "content": "Alex prefers morning training on Tuesdays"},
                {"fact_id": "extra#alive", "content": "A useful independent fact"}]}))
        for _ in range(2):
            copies()
            summary = dream.forget_sweep(home=str(self.home))
            self.assertFalse(summary["errors"])
            self.assertEqual([f["fact_id"] for f in json.loads(payload.read_text())["new_facts"]], ["extra#alive"])

    def test_missing_tier_never_means_forgotten(self):
        from test_dream import dream
        self.memory("episode", table="episodic_memory")
        dream.forget_sweep(home=str(self.home))
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("DROP TABLE episodic_memory")
        errors = []
        self.assertEqual(dream.load_forgotten(errors=errors), {})
        self.assertIn("incomplete", errors[0])

    def test_missing_database_keeps_extraction_cursor_untouched(self):
        (self.home / "config.yaml").write_text("memory:\n  provider: mnemosyne\n  mnemosyne:\n    skip_contexts: []\n")
        self.db.unlink()
        out, err = self.gate()
        self.assertEqual(out, {"wakeAgent": False})
        self.assertIn("database missing", err)
        self.assertFalse((self.home / "extract.json").exists())

    def test_explicit_provider_identity_selects_matching_bank(self):
        from test_dream import dream
        (self.home / "config.yaml").write_text("memory:\n  provider: mnemosyne\n  mnemosyne:\n    profile_isolation: true\n")
        self.use(fact_source="mnemosyne", mnemosyne={"agent_identity": "research"})
        self.assertEqual(dream.fact_store_path(), str(self.home / "mnemosyne/data/banks/research/mnemosyne.db"))

    def test_duplicate_cooldown_requires_ack_and_respects_distinct_pairs(self):
        from test_dream import dream
        self.memory("one")
        self.memory("two", table="episodic_memory")
        state = str(self.home / "seen.json")
        first = self.run_dream(seen_state=state)
        self.assertEqual(len(first["mnemosyne_duplicates"]), 1)
        self.assertEqual(self.run_dream(seen_state=state)["mnemosyne_duplicates"], [])
        seen = json.loads(Path(state).read_text())
        seen.pop("mnemosyne_duplicates", None)
        seen["dup_not"] = {first["mnemosyne_duplicates"][0]["pair_key"]: {"at": dream._now().isoformat()}}
        Path(state).write_text(json.dumps(seen))
        self.assertEqual(self.run_dream(seen_state=state)["mnemosyne_duplicates"], [])

    def test_unanswered_duplicate_handover_is_repeated(self):
        self.memory("one")
        self.memory("two", table="episodic_memory")
        state = str(self.home / "seen.json")
        self.assertEqual(len(self.run_dream(seen_state=state, ack=False)["mnemosyne_duplicates"]), 1)
        self.assertEqual(len(self.run_dream(seen_state=state, ack=False)["mnemosyne_duplicates"]), 1)

    def test_distinct_pair_cli_uses_exact_current_report(self):
        self.memory("one")
        self.memory("two", table="episodic_memory")
        report = self.run_dream()
        cache = self.home / "cache"
        cache.mkdir(exist_ok=True)
        (cache / "dream.json").write_text(json.dumps(report))
        pair = report["mnemosyne_duplicates"][0]
        result = subprocess.run([sys.executable, str(ROOT / "scripts/dream-reject.py"),
                                 "--hermes-home", str(self.home), "--not-mnemosyne-duplicates", pair["pair_key"]],
                                env=dict(os.environ, HERMES_HOME=str(self.home)), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(pair["pair_key"], json.loads((cache / "dream-seen.json").read_text())["dup_not"])
