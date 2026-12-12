import base64
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from core.config import MangaTranslatorConfig, RenderingConfig, TagStyleConfig, TranslationConfig
from core.editor_session import apply_region_tag_font, load_session, save_pipeline_edit_session
from core.pipeline import _align_translation_results_to_items
from core.services.translation import call_translation_api_batch
from core.speaker_addon import HEART_TUNE_PROFILE, HINA, HINA_WORK_PROFILE, SPEAKER_MARKER, YAMABUKI, yamabuki_font


class SpeakerAddonTest(TestCase):
    def test_hina_prompt_and_metadata_stay_with_her_work_and_spoken_balloons(self):
        config = TranslationConfig(
            provider="Codex", model_name="test", input_language="Japanese",
            output_language="Korean", send_full_page_context=True,
        )
        marker = f"[[speaker:{HINA}]]"
        lines = [
            f"<BN>ほんま!?</BN> || <BN>진짜가!?</BN>{marker}",
            f"<BT>どうしよう</BT> || <BT>어쩌지</BT>{marker}",
            f"<BN>仁科さん!</BN> || <BN>니시나 양!</BN>{SPEAKER_MARKER}",
            f"<SFX>ポン</SFX> || <SFX>톡</SFX>{marker}",
            "<BN>ありがとう</BN> || <BN>고마워</BN>",
        ]
        items = [
            {"bbox": (10, 20, 40, 60), "is_outside_text": index == 3}
            for index in range(len(lines))
        ]
        cache = Mock()
        cache.get_translation.return_value = None, None
        with BytesIO() as buffer:
            Image.new("RGB", (60, 80), "white").save(buffer, format="JPEG")
            image = base64.b64encode(buffer.getvalue()).decode()

        def translate(profile, page=image):
            return call_translation_api_batch(
                config, [image] * len(items), page, ["image/jpeg"] * len(items), "image/jpeg",
                items, character_profile_name=profile, page_size=(200, 200),
            )

        reply = json.dumps(dict(enumerate(lines, 1)))
        with patch("core.services.translation.get_cache", return_value=cache), patch(
            "core.services.translation._call_llm_endpoint", return_value=reply,
        ) as endpoint:
            translations = translate(HINA_WORK_PROFILE)
            prompt = endpoint.call_args.args[2]
            for phrase in ("仁科ひな", "초기 번역", "표준어로 남긴", "괘안겠나", "이기 뭐꼬", "뭐 하고 있나?"):
                self.assertIn(phrase, prompt)
            self.assertNotIn("야마부키 아리스", prompt)
            self.assertEqual(translations[0], "<BN>진짜가!?</BN>")
            self.assertTrue(all("[[speaker:" not in line for line in translations))
            self.assertEqual([item.get("speaker_id") for item in items], [HINA, None, None, None, None])
            self.assertIsNone(yamabuki_font(items[0], "BN"))

            stored = cache.set_translation.call_args
            cache.get_translation.return_value = stored.args[1], stored.kwargs["ocr_texts"]
            items[0].pop("speaker_id")
            self.assertEqual(translate(HINA_WORK_PROFILE), translations)
            self.assertEqual(items[0]["speaker_id"], HINA)
            endpoint.assert_called_once()

            cache.get_translation.return_value = None, None
            endpoint.return_value = reply.replace(marker, "").replace(SPEAKER_MARKER, "")
            for title, page in (("다른 작품", image), (HINA_WORK_PROFILE, "")):
                translate(title, page)
                self.assertNotIn("OPTIONAL SPEAKER ADD-ON", endpoint.call_args.args[2])

    def test_only_the_selected_work_gets_the_addon_and_cache_restores_metadata(self):
        config = TranslationConfig(
            provider="Codex", model_name="test", input_language="Japanese",
            output_language="Korean", send_full_page_context=True,
        )
        items = [{"bbox": (10, 20, 40, 60)}, {"bbox": (20, 40, 80, 120), "is_outside_text": True}]
        reply = json.dumps({
            "1": f"<BN>任せろ</BN> || <BN>맡겨라.</BN>{SPEAKER_MARKER}",
            "2": f"<SFX>ポン</SFX> || <SFX>톡</SFX>{SPEAKER_MARKER}",
        })
        cache = Mock()
        cache.get_translation.return_value = None, None

        def translate(profile, page="page"):
            return call_translation_api_batch(
                config, ["crop1", "crop2"], page, ["image/jpeg"] * 2, "image/jpeg",
                items, character_profile_name=profile, page_size=(200, 200),
            )

        with patch("core.services.translation.get_cache", return_value=cache), patch(
            "core.services.translation._call_llm_endpoint", return_value=reply
        ) as endpoint:
            self.assertEqual(translate(HEART_TUNE_PROFILE), ["<BN>맡겨라</BN>", "<SFX>톡</SFX>"])
            cache_key, cached_strings = cache.set_translation.call_args.args
            cached_ocr = cache.set_translation.call_args.kwargs["ocr_texts"]
            self.assertEqual(items[0]["speaker_id"], YAMABUKI)
            self.assertNotIn("speaker_id", items[1])
            self.assertIn("1=50,100,200,300", endpoint.call_args.args[2])
            self.assertNotIn("2=100", endpoint.call_args.args[2])
            self.assertTrue(cache.get_translation_cache_key.call_args.kwargs["speaker_prompt"])
            items[0].pop("speaker_id")
            cache.get_translation.return_value = cached_strings, cached_ocr
            self.assertEqual(translate(HEART_TUNE_PROFILE)[0], "<BN>맡겨라</BN>")
            self.assertEqual(items[0]["speaker_id"], YAMABUKI)
            endpoint.assert_called_once()
            self.assertEqual(cache.get_translation.call_args.args, (cache_key,))
            cache.get_translation.return_value = None, None
            self.assertEqual(translate("하트튠")[0], "<BN>맡겨라</BN>")
            self.assertEqual(items[0]["speaker_id"], YAMABUKI)
            endpoint.return_value = reply.replace(SPEAKER_MARKER, "")
            for profile, page in (("다른 작품", "page"), (HEART_TUNE_PROFILE, "")):
                translate(profile, page)
                self.assertNotIn("OPTIONAL SPEAKER ADD-ON", endpoint.call_args.args[2])
                self.assertFalse(cache.get_translation_cache_key.call_args.kwargs["speaker_prompt"])

    def test_async_matching_keeps_speaker_attached_to_its_own_region(self):
        first = {"bbox": (1, 1, 2, 2)}
        second = {"bbox": (2, 2, 3, 3)}
        target = [dict(second), dict(first)]
        aligned = _align_translation_results_to_items(
            [{**first, "speaker_id": YAMABUKI}, second], ["one", "two"], ["一", "二"], target, "Codex"
        )
        self.assertEqual(aligned, (["two", "one"], ["二", "一"]))
        self.assertNotIn("speaker_id", target[0])
        self.assertEqual(target[1]["speaker_id"], YAMABUKI)

    def test_editor_session_saves_speaker_and_preserves_tag_or_manual_font(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            image = Image.new("RGB", (160, 120), "white")
            source = root / "source.png"
            image.save(source)
            caption_font = root / "custom.ttf"
            caption_font.touch()
            styles = {"BS": TagStyleConfig(font_dir=str(caption_font))}
            config = MangaTranslatorConfig(
                yolo_model_path="", editor_character_profile_name=HEART_TUNE_PROFILE,
                rendering=RenderingConfig(tag_styles=styles),
            )
            speaker = {"speaker_id": YAMABUKI}
            voice_font = str(root / "voice.ttf")
            with patch("core.editor_session.yamabuki_font", side_effect=lambda region, tag: (
                voice_font if region.get("speaker_id") == YAMABUKI and tag == "BN" else None
            )):
                path = save_pipeline_edit_session(
                    session_path=root / "session.json", source_image_path=source,
                    translated_output_path=None, base_image=image,
                    sorted_bubble_data=[
                        {**speaker, "bbox": (1, 1, 75, 100)}, {**speaker, "bbox": (76, 1, 150, 100)}
                    ],
                    translated_texts=["<BN>맡겨라</BN>", "<BS>그만해!</BS>"],
                    source_ocr_texts=["任せろ", "やめろ"], processed_bubbles_info=[], config=config,
                    main_min_font=8, main_max_font=24, osb_min_font=8, osb_max_font=24,
                    padding_pixels=2, osb_padding_pixels=2, osb_outline_width=0,
                )
                a, b = load_session(path)["regions"]
                self.assertEqual((a["speaker_id"], b["speaker_id"]), (YAMABUKI, YAMABUKI))
                self.assertEqual(a["render"]["font_dir"], voice_font)
                self.assertEqual(b["render"]["font_dir"], str(caption_font))
                a["font_manual"] = True
                a["render"]["font_dir"] = str(caption_font)
                self.assertFalse(apply_region_tag_font(a, styles))
                self.assertEqual(a["render"]["font_dir"], str(caption_font))
                self.assertIsNone(yamabuki_font(a, "BN"))
