import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from core.caching import UnifiedCache
from core.config import (
    MangaTranslatorConfig,
    RenderingConfig,
    TagStyleConfig,
    TranslationConfig,
)
from core.editor_session import load_session, save_pipeline_edit_session
from core.pipeline import (
    INSIDE_BUBBLE_RENDER_TAGS,
    _apply_tag_style_overrides,
    _is_punctuation_only_speech,
    _restore_punctuation_only_speech,
)
from core.services.translation import (
    _build_rosetta_instruction,
    _build_system_prompt_translation,
    _korean_dialogue_rules,
    _normalize_local_gemma_tag,
    call_translation_api_batch,
)
from core.tag_styles import (
    TAG_DEFINITIONS,
    normalize_tag_style_table,
    tag_styles_to_table,
)
from core.text.text_processing import extract_translation_tag


class DialogueTagsTest(unittest.TestCase):
    def test_japanese_to_korean_dialogue_rules_are_shared_without_changing_ocr(self):
        rules = _korean_dialogue_rules("Japanese", "Korean")
        self.assertIn("Korean Dialogue Voice", rules)
        self.assertIn("Korean Localization", rules)
        for mode in ("one-step", "two-step"):
            with self.subTest(mode=mode):
                prompt = _build_system_prompt_translation(
                    "Korean", mode, "rtl", input_language="Japanese"
                )
                self.assertIn("그렇구나...", prompt)
                self.assertIn(rules, prompt)
                self.assertIn("그럼... 가자", prompt)
                self.assertIn("silence before speaking is an important beat", prompt)
                self.assertIn("Preserve ellipsis-only items exactly", prompt)
                self.assertIn("punctuation in the OCR transcription", prompt)
        foreign = _build_system_prompt_translation("English", "one-step", "rtl", input_language="Japanese")
        other_source = _build_system_prompt_translation("Korean", "one-step", "rtl", input_language="Chinese")
        self.assertNotIn("Korean Dialogue Pauses", foreign)
        self.assertNotIn("Korean Dialogue Pauses", other_source)
        self.assertNotIn("Korean Dialogue Voice", foreign)
        self.assertNotIn("Korean Dialogue Voice", other_source)
        self.assertIn(rules, _build_rosetta_instruction("Korean", input_language="Japanese"))

        cache = UnifiedCache.__new__(UnifiedCache)
        config = TranslationConfig(input_language="Japanese", output_language="Korean", temperature=0.0)
        old_key = cache.get_translation_cache_key(["crop"], "page", config)
        new_key = cache.get_translation_cache_key(
            ["crop"], "page", config, translation_rules=rules
        )
        self.assertNotEqual(old_key, new_key)

    def test_only_ocr_verified_ellipsis_or_reaction_marks_qualify(self):
        for text in ("…", "......", "<BE>！</BE>", "？\n！？", "⁉", "⋮", "・・・"):
            with self.subTest(text=text):
                self.assertTrue(_is_punctuation_only_speech(text))
        for text in ("", "[OCR FAILED]", ".", "・", "え…", "なに？", "あっ！", "3.5"):
            with self.subTest(text=text):
                self.assertFalse(_is_punctuation_only_speech(text))

    def test_punctuation_restores_only_its_own_cleaned_pixels_and_has_no_edit_box(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = Image.new("RGB", (24, 20), "black")
            cleaned = Image.new("RGB", original.size, "white")
            punctuation, dialogue = (1, 1, 16, 18), (8, 1, 20, 18)
            bubbles = [
                {"bbox": punctuation, "skip_render": True, "skip_reason": "source_punctuation_only"},
                {"bbox": dialogue},
            ]
            punctuation_mask = np.zeros((20, 24), dtype=np.uint8)
            punctuation_mask[9, 6:13] = 255
            dialogue_mask = np.zeros_like(punctuation_mask)
            dialogue_mask[9, 12:19] = 255
            restored = _restore_punctuation_only_speech(cleaned, original, bubbles, [
                {"bbox": punctuation, "clean_mask": punctuation_mask},
                {"bbox": dialogue, "clean_mask": dialogue_mask},
            ])
            expected = np.full((20, 24, 3), 255, dtype=np.uint8)
            expected[9, 6:12] = 0
            np.testing.assert_array_equal(restored, expected)
            source = root / "source.png"
            original.save(source)
            for count, expected_texts in ((2, ["뭐야?"]), (1, [])):
                path = save_pipeline_edit_session(
                    session_path=root / f"session{count}.json", source_image_path=source,
                    translated_output_path=None, base_image=restored,
                    sorted_bubble_data=bubbles[:count], translated_texts=["…", "뭐야?"][:count],
                    source_ocr_texts=["…", "なに？"][:count], processed_bubbles_info=[],
                    config=MangaTranslatorConfig(yolo_model_path=""),
                    main_min_font=8, main_max_font=24, osb_min_font=8, osb_max_font=24,
                    padding_pixels=2, osb_padding_pixels=2, osb_outline_width=0,
                )
                session = load_session(path)
                self.assertEqual([region["translation"] for region in session["regions"]], expected_texts)

    def test_punctuation_uses_its_lobe_when_conjoined_cleaning_erased_the_marks(self):
        punctuation, dialogue = (1, 1, 15, 18), (9, 1, 22, 18)
        original = Image.new("RGB", (24, 20), "black")
        cleaned = Image.new("RGB", original.size, "white")
        parent_mask = np.zeros((20, 24), dtype=np.uint8)
        parent_mask[9, 5:19] = 255
        dialogue_mask = np.zeros_like(parent_mask)
        dialogue_mask[9, 11:19] = 255
        child_mask = np.zeros_like(parent_mask)
        child_mask[9, 5:14] = 255
        bubbles = [
            {"bbox": punctuation, "skip_render": True, "skip_reason": "source_punctuation_only"},
            {"bbox": dialogue},
        ]
        processed = [
            {"bbox": (1, 1, 22, 18), "clean_mask": parent_mask, "conjoined_parent_cleaning": True},
            {
                "bbox": punctuation,
                "clean_mask": np.zeros_like(parent_mask),
                "base_mask": child_mask,
                "conjoined_child_overlay_only": True,
            },
            {"bbox": dialogue, "clean_mask": dialogue_mask, "conjoined_child_overlay_only": True},
        ]
        restored = _restore_punctuation_only_speech(cleaned, original, bubbles, processed)
        expected = np.full((20, 24, 3), 255, dtype=np.uint8)
        expected[9, 5:11] = 0
        np.testing.assert_array_equal(restored, expected)

    def test_shouting_is_recognized_as_dialogue_and_removed_before_drawing(self):
        self.assertEqual(extract_translation_tag("<BS>그만해!</BS>"), ("BS", "그만해!"))
        self.assertIn("BS", INSIDE_BUBBLE_RENDER_TAGS)
        self.assertEqual(_normalize_local_gemma_tag("SHOUTING"), "BS")
        self.assertEqual(_normalize_local_gemma_tag("BOLD"), "BE")
        self.assertEqual(_normalize_local_gemma_tag("BS"), "BS")

    def test_old_settings_seed_an_independent_shouting_style(self):
        styles = normalize_tag_style_table({"BE": {"font_pack": "emphasis", "max_font_size": 48}})
        self.assertEqual(styles["BS"]["max_font_size"], styles["BE"]["max_font_size"])
        self.assertEqual(styles["BS"]["font_pack"], "HY_POP/HY피오피B.TTF")
        styles["BS"]["font_pack"] = "shout"
        restored = normalize_tag_style_table(tag_styles_to_table(styles))
        self.assertEqual(restored["BE"]["font_pack"], "emphasis")
        self.assertEqual(restored["BS"]["font_pack"], "shout")
        self.assertEqual(list(TAG_DEFINITIONS).index("BS"), list(TAG_DEFINITIONS).index("BE") + 1)

    def test_rendering_uses_separate_fonts_and_sizes(self):
        with tempfile.TemporaryDirectory() as directory:
            emphasis = Path(directory) / "emphasis"
            shout = Path(directory) / "shout"
            emphasis.mkdir()
            shout.mkdir()
            config = MangaTranslatorConfig(yolo_model_path="", rendering=RenderingConfig(tag_styles={
                "BE": TagStyleConfig(font_dir=str(emphasis), min_font_size=10, max_font_size=30),
                "BS": TagStyleConfig(font_dir=str(shout), min_font_size=14, max_font_size=48),
            }))
            with patch("core.pipeline.find_font_variants", return_value={"regular": "font.ttf"}):
                be = _apply_tag_style_overrides("BE", config, directory, 8, 16, 1.0, 1.0)
                bs = _apply_tag_style_overrides("BS", config, directory, 8, 16, 1.0, 1.0)
            self.assertEqual(be[:3], (str(emphasis), 10, 30))
            self.assertEqual(bs[:3], (str(shout), 14, 48))

    def test_classification_prompt_and_output_work_in_both_translation_modes(self):
        saved = json.loads((Path(__file__).resolve().parents[1] / "config.public.json").read_text(encoding="utf-8"))
        for key in ("special_instructions", "batch_special_instructions"):
            instructions = saved[key]
            self.assertIn("<BS>...</BS>", instructions)
            self.assertIn("not actually shouted", instructions)
            self.assertIn("Quiet anger", instructions)
        for mode in ("one-step", "two-step"):
            with self.subTest(mode=mode):
                config = TranslationConfig(provider="Codex", model_name="test", translation_mode=mode,
                                           special_instructions=instructions)
                cache = Mock()
                cache.get_translation.return_value = (None, None)
                replies = ([json.dumps({"1": "<BS>やめろ!</BS> || <BS>그만해!</BS>"})]
                           if mode == "one-step" else
                           [json.dumps({"1": "<BS>やめろ!</BS>"}), json.dumps({"1": "<BS>그만해!</BS>"})])
                with patch("core.services.translation.get_cache", return_value=cache), patch(
                    "core.services.translation._call_llm_endpoint", side_effect=replies
                ) as endpoint:
                    result = call_translation_api_batch(config=config, images_b64=["image"],
                                                        mime_types=["image/png"], full_image_b64="",
                                                        full_image_mime_type="image/png",
                                                        bubble_metadata=[{}])
                self.assertEqual(result, ["<BS>그만해!</BS>"])
                self.assertIn("<BS>...</BS>", endpoint.call_args.args[2])

    def test_pipeline_session_retains_shouting_tag_and_plain_translation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = Image.new("RGB", (120, 120), "white")
            source = root / "source.png"
            image.save(source)
            path = save_pipeline_edit_session(
                session_path=root / "session.json", source_image_path=source,
                translated_output_path=None, base_image=image,
                sorted_bubble_data=[{"bbox": [10, 10, 110, 110]}],
                translated_texts=["<BS>그만해!</BS>"], source_ocr_texts=["やめろ!"],
                processed_bubbles_info=[], config=MangaTranslatorConfig(yolo_model_path=""),
                main_min_font=8, main_max_font=24, osb_min_font=8, osb_max_font=24,
                padding_pixels=2, osb_padding_pixels=2, osb_outline_width=0,
            )
            region = load_session(path)["regions"][0]
            self.assertEqual(region["render_tag"], "BS")
            self.assertEqual(region["translation"], "그만해!")
