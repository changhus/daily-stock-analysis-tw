# -*- coding: utf-8 -*-
"""Characterization tests for SystemConfigService (Knife-3 pre-split).

Pins current public-API behavior of the 6,791-line
src/services/system_config_service.py BEFORE it is split, so the split
can prove behavior unchanged. Behavior descriptions only; no new
requirements are introduced here.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import Config
from src.core.config_manager import ConfigManager
from src.services.system_config_service import (
    ConfigConflictError,
    ConfigValidationError,
    SystemConfigService,
    check_database_path_usable,
    check_dir_writable,
)

MASK = "*" * 6


class CharacterizationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env_path = Path(self.temp_dir.name) / ".env"
        self._write_env(
            "STOCK_LIST=2330.TW,2317.TW",
            "GEMINI_API_KEY=test-gemini-key",
            "LLM_USAGE_HMAC_SECRET=test-hmac-secret",
            "SCHEDULE_TIME=18:00",
            "LOG_LEVEL=INFO",
        )

    def tearDown(self) -> None:
        Config.reset_instance()
        os.environ.pop("ENV_FILE", None)
        self.temp_dir.cleanup()

    def _write_env(self, *lines: str) -> None:
        self.env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.environ["ENV_FILE"] = str(self.env_path)
        Config.reset_instance()
        self.manager = ConfigManager(env_path=self.env_path)
        self.service = SystemConfigService(manager=self.manager)

    def _items(self, **kw):
        payload = self.service.get_config(**kw)
        return payload, {i["key"]: i for i in payload["items"]}

    # --- schema / get_config shape -------------------------------------
    def test_get_schema_returns_grouped_categories(self):
        schema = self.service.get_schema()
        self.assertIsInstance(schema, dict)
        self.assertTrue(schema)

    def test_get_config_shape_and_sorting_keys(self):
        payload, items = self._items(include_schema=True)
        for key in ("config_version", "mask_token", "items",
                    "llm_yaml_active", "llm_model_providers", "updated_at"):
            self.assertIn(key, payload)
        self.assertEqual(payload["mask_token"], MASK)
        self.assertIn("STOCK_LIST", items)
        self.assertEqual(items["STOCK_LIST"]["value"], "2330.TW,2317.TW")
        self.assertTrue(items["STOCK_LIST"]["raw_value_exists"])
        self.assertIn("schema", items["STOCK_LIST"])

    def test_get_config_without_schema_omits_schema_field(self):
        _, items = self._items(include_schema=False)
        self.assertNotIn("schema", items["STOCK_LIST"])

    # --- masking ---------------------------------------------------------
    def test_server_masked_keys_are_masked_regular_keys_are_not(self):
        _, items = self._items()
        self.assertEqual(items["LLM_USAGE_HMAC_SECRET"]["value"], MASK)
        self.assertTrue(items["LLM_USAGE_HMAC_SECRET"]["is_masked"])
        self.assertEqual(items["GEMINI_API_KEY"]["value"], "test-gemini-key")
        self.assertFalse(items["GEMINI_API_KEY"]["is_masked"])

    def test_custom_mask_token_is_used(self):
        payload, items = self._items(mask_token="###")
        self.assertEqual(payload["mask_token"], "###")
        self.assertEqual(items["LLM_USAGE_HMAC_SECRET"]["value"], "###")

    # --- watchlist -------------------------------------------------------
    def test_watchlist_snapshot_splits_stock_list(self):
        watchlist, version = self.service.get_watchlist_snapshot()
        self.assertEqual(watchlist, ["2330.TW", "2317.TW"])
        self.assertEqual(version, self.manager.get_config_version())

    # --- validate --------------------------------------------------------
    def test_validate_accepts_well_formed_items_without_writing(self):
        before = self.env_path.read_text(encoding="utf-8")
        result = self.service.validate(
            items=[{"key": "SCHEDULE_TIME", "value": "19:30"}])
        self.assertTrue(result["valid"], result["issues"])
        self.assertEqual(self.env_path.read_text(encoding="utf-8"), before)

    def test_validate_rejects_bad_schedule_time(self):
        result = self.service.validate(
            items=[{"key": "SCHEDULE_TIME", "value": "99:99"}])
        self.assertFalse(result["valid"])
        self.assertTrue(any(i["severity"] == "error" for i in result["issues"]))

    # --- update ----------------------------------------------------------
    def test_update_persists_and_bumps_version(self):
        version = self.manager.get_config_version()
        result = self.service.update(
            config_version=version,
            items=[{"key": "SCHEDULE_TIME", "value": "19:30"}],
            reload_now=False)
        self.assertTrue(result["success"])
        self.assertEqual(result["applied_count"], 1)
        self.assertIn("SCHEDULE_TIME", result["updated_keys"])
        self.assertFalse(result["reload_triggered"])
        self.assertIn("SCHEDULE_TIME=19:30",
                      self.env_path.read_text(encoding="utf-8"))

    def test_update_stale_version_conflicts(self):
        with self.assertRaises(ConfigConflictError):
            self.service.update(
                config_version="stale-version",
                items=[{"key": "SCHEDULE_TIME", "value": "19:30"}],
                reload_now=False)

    def test_update_invalid_value_raises_validation_error(self):
        version = self.manager.get_config_version()
        with self.assertRaises(ConfigValidationError) as ctx:
            self.service.update(
                config_version=version,
                items=[{"key": "SCHEDULE_TIME", "value": "99:99"}],
                reload_now=False)
        self.assertTrue(ctx.exception.issues)

    def test_update_masked_placeholder_is_skipped_not_written(self):
        version = self.manager.get_config_version()
        result = self.service.update(
            config_version=version,
            items=[{"key": "LLM_USAGE_HMAC_SECRET", "value": MASK}],
            reload_now=False)
        self.assertEqual(result["skipped_masked_count"], 1)
        self.assertIn("LLM_USAGE_HMAC_SECRET=test-hmac-secret",
                      self.env_path.read_text(encoding="utf-8"))

    # --- export / import ---------------------------------------------------
    def test_export_env_returns_raw_content_and_version(self):
        payload = self.service.export_env()
        self.assertIn("STOCK_LIST=2330.TW,2317.TW", payload["content"])
        self.assertEqual(payload["config_version"],
                         self.manager.get_config_version())
        self.assertEqual(self.service.export_desktop_env(), payload)

    def test_import_env_stale_version_conflicts(self):
        with self.assertRaises(ConfigConflictError):
            self.service.import_env(config_version="stale",
                                    content="LOG_LEVEL=DEBUG\n",
                                    reload_now=False)

    def test_import_env_merges_assignments(self):
        version = self.manager.get_config_version()
        result = self.service.import_env(
            config_version=version, content="LOG_LEVEL=DEBUG\n",
            reload_now=False)
        self.assertTrue(result["success"])
        self.assertIn("LOG_LEVEL=DEBUG",
                      self.env_path.read_text(encoding="utf-8"))
        self.assertIn("STOCK_LIST=2330.TW,2317.TW",
                      self.env_path.read_text(encoding="utf-8"))

    # --- setup status ------------------------------------------------------
    def test_setup_status_empty_config_reports_gaps(self):
        self._write_env("")
        with patch.dict(os.environ, {}, clear=True):
            status = self.service.get_setup_status()
        self.assertFalse(status["is_complete"])
        self.assertFalse(status["ready_for_smoke"])
        self.assertEqual(status["next_step_key"], "llm_primary")
        keys = [c["key"] for c in status["checks"]]
        self.assertEqual(keys, ["llm_primary", "llm_agent", "stock_list",
                                "notification", "storage"])

    def test_setup_status_minimal_config_complete(self):
        self._write_env(
            "LITELLM_MODEL=gemini/gemini-3-flash-preview",
            "GEMINI_API_KEY=test-gemini-key",
            "STOCK_LIST=2330.TW",
        )
        with patch.dict(os.environ, {}, clear=True):
            status = self.service.get_setup_status()
        self.assertTrue(status["is_complete"])
        self.assertTrue(status["ready_for_smoke"])
        self.assertIsNone(status["next_step_key"])
        checks = {c["key"]: c for c in status["checks"]}
        self.assertEqual(checks["llm_primary"]["status"], "configured")
        self.assertEqual(checks["stock_list"]["status"], "configured")
        self.assertEqual(checks["notification"]["status"], "optional")

    # --- module helpers ------------------------------------------------------
    def test_check_dir_writable(self):
        self.assertTrue(check_dir_writable(self.temp_dir.name))
        self.assertFalse(check_dir_writable(""))
        self.assertFalse(check_dir_writable(None))
        self.assertFalse(check_dir_writable(str(self.env_path)))  # a file

    def test_check_database_path_usable(self):
        self.assertTrue(check_database_path_usable(
            str(Path(self.temp_dir.name) / "new.db")))
        self.assertFalse(check_database_path_usable(""))
        self.assertFalse(check_database_path_usable(None))
        self.assertFalse(check_database_path_usable(self.temp_dir.name))

    def test_exceptions_carry_payloads(self):
        err = ConfigValidationError(issues=[{"key": "X"}])
        self.assertEqual(err.issues, [{"key": "X"}])
        conflict = ConfigConflictError(current_version="v9")
        self.assertEqual(conflict.current_version, "v9")


if __name__ == "__main__":
    unittest.main()
