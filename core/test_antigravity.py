import base64
import unittest
from pathlib import Path
from unittest.mock import patch

from advanced_editor.backend import _build_translation_config
from core.config import TranslationConfig
from core.services.translation import _call_llm_endpoint
from utils.endpoints import antigravity


class AntigravityTests(unittest.TestCase):
    def test_page_task_and_usage(self):
        def task(folder, model, prompt):
            self.assertEqual(model, "gemini-helium-low")
            self.assertEqual((Path(folder) / "page_part_1.png").read_bytes(), b"test")
            self.assertLess(prompt.index("first item"), prompt.index("page_part_1.png"))
            self.assertLess(prompt.index("page_part_1.png"), prompt.index("translate now"))
            return {"response": '{"1":"안녕"}', "usage": {"total_tokens": 42}}

        config = TranslationConfig(provider="Google Antigravity", model_name="gemini-helium-low")
        usage = {}
        with patch.object(antigravity, "_task", side_effect=task):
            result = _call_llm_endpoint(config, [
                {"text": "first item"},
                {"inline_data": {"data": base64.b64encode(b"test").decode()}},
            ], "translate now", usage_output=usage)
        self.assertEqual(result, '{"1":"안녕"}')
        self.assertEqual(usage["total"], 42)

    def test_editor_reroll_is_independent(self):
        settings = dict(provider="Codex", model_name="gpt-6.3-astra",
                        provider_models={"Google Antigravity": "gemini-4-neon-low"})
        with patch("advanced_editor.backend._load_saved_translation_settings", return_value=settings):
            self.assertEqual(_build_translation_config({}, reroll=True).provider, "Codex")
            settings["reroll_provider"] = "Google Antigravity"
            self.assertEqual(_build_translation_config({}).provider, "Codex")
            reroll = _build_translation_config({}, reroll=True)
            self.assertEqual(reroll.provider, "Google Antigravity")
            self.assertEqual(reroll.model_name, "gemini-4-neon-low")
