import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, UnidentifiedImageError

from core import editor_session as editor


class EditorRenderCacheTest(TestCase):
    def setUp(self):
        editor._DECODED_IMAGE_CACHE.clear()
        editor._REGION_PATCH_CACHE.clear()
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(editor._DECODED_IMAGE_CACHE.clear)
        self.addCleanup(editor._REGION_PATCH_CACHE.clear)
        self.root = Path(self.temp.name)

    def test_repeated_reads_decode_once_and_return_independent_images(self):
        path = self.root / "page.png"
        Image.new("RGBA", (8, 8), "red").save(path)
        with patch("core.editor_session.Image.open", wraps=Image.open) as opened:
            first = editor._read_editor_image(path)
            first.putpixel((0, 0), (0, 0, 0, 0))
            second = editor._read_editor_image(path)
            third = editor._read_editor_image(path)
        self.assertEqual(opened.call_count, 1)
        self.assertIsNot(second, third)
        self.assertEqual(second.getpixel((0, 0)), (255, 0, 0, 255))

    def test_overwrite_with_preserved_size_and_timestamp_invalidates_cache(self):
        path = self.root / "page.bmp"
        Image.new("RGB", (8, 8), "red").save(path)
        original_stat = path.stat()
        self.assertEqual(editor._read_editor_image(path).getpixel((0, 0)), (255, 0, 0, 255))
        Image.new("RGB", (8, 8), "blue").save(path)
        os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
        self.assertEqual(path.stat().st_size, original_stat.st_size)
        self.assertEqual(path.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(editor._read_editor_image(path).getpixel((0, 0)), (0, 0, 255, 255))

    def test_cache_is_bounded_and_mode_specific(self):
        paths = [self.root / f"{i}.png" for i in range(2)]
        for path in paths:
            Image.new("RGB", (4, 4), "red").save(path)
        # Give the second asset different content so it is a distinct cached image.
        Image.new("RGB", (4, 4), "blue").save(paths[1])
        with patch.object(editor, "_DECODED_IMAGE_CACHE_MAX_BYTES", 64):
            editor._read_editor_image(paths[0])
            editor._read_editor_image(paths[1])
            self.assertEqual(len(editor._DECODED_IMAGE_CACHE), 1)
            self.assertEqual(editor._read_editor_image(paths[0], "L").mode, "L")
            self.assertLessEqual(sum(im.width * im.height * len(im.getbands())
                                     for im in editor._DECODED_IMAGE_CACHE.values()), 64)
        path = self.root / "bad.png"
        path.write_bytes(b"invalid image")
        with self.assertRaises(UnidentifiedImageError):
            editor._read_editor_image(path)
        Image.new("RGB", (4, 4), "green").save(path)
        self.assertEqual(editor._read_editor_image(path).getpixel((0, 0)), (0, 128, 0, 255))

    def test_concurrent_readers_do_not_share_mutable_pixels(self):
        path = self.root / "page.png"
        Image.new("RGBA", (16, 16), "white").save(path)
        def read(index):
            image = editor._read_editor_image(path)
            image.putpixel((0, 0), (index, 0, 0, 255))
            return image
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(read, range(12)))
        self.assertEqual([im.getpixel((0, 0))[0] for im in results], list(range(12)))
        self.assertEqual(editor._read_editor_image(path).getpixel((0, 0)), (255, 255, 255, 255))

    def test_cached_text_alpha_preserves_underlying_ink_and_reuses_the_layer(self):
        layer = Image.new("RGBA", (12, 12), (255, 255, 255, 0))
        layer.putpixel((3, 5), (255, 255, 255, 128))
        layer.putpixel((5, 5), (255, 255, 255, 255))
        region = {"bbox": [1, 1, 10, 10], "translation": "text"}
        with patch("core.editor_session._render_region_layer", return_value=layer) as render:
            for color in ("black", "blue"):
                # The gap lies inside the cached crop and touches the new glyphs.
                lower = Image.new("RGBA", layer.size, color)
                result = editor._apply_region_patch(lower, region, 1, [])
                self.assertEqual(result.getpixel((4, 5)), lower.getpixel((4, 5)))
                self.assertEqual(result.getpixel((5, 5)), (255, 255, 255, 255))
                self.assertEqual(result.getpixel((3, 5)), Image.alpha_composite(lower, layer).getpixel((3, 5)))
            render.assert_called_once()

    def test_owned_composite_updates_only_the_owned_accumulator(self):
        source = Image.new("RGBA", (10, 10), "white")
        background = source.copy()
        patch_value = ((2, 2), Image.new("RGBA", (2, 2), "red"))
        with patch("core.editor_session._cached_region_patch", return_value=(patch_value, [])):
            result = editor._apply_region_patch(source, {}, 1, [], copy_image=False)
        self.assertIs(result, source)
        self.assertEqual(background.getpixel((2, 2)), (255, 255, 255, 255))
        self.assertEqual(result.getpixel((2, 2)), (255, 0, 0, 255))


    def test_text_free_frame_cache_tracks_geometry_masks_background_and_output_info(self):
        base, font = self.root / "base.png", self.root / "font.ttf"
        Image.new("RGBA", (20, 20), "white").save(base)
        font.write_bytes(b"fixture")
        mask = self.root / "mask.bmp"
        Image.new("L", (20, 20), 255).save(mask)
        region = {"id": "r1", "bbox": [2, 2, 12, 12], "original_bbox": [2, 2, 12, 12],
                  "translation": "text", "render": {"font_dir": str(font)},
                  "mask_path": str(mask), "use_mask": True}
        session = {"base_image_path": str(base), "inpainted_image_path": str(base),
                   "inpainted_background_text_free": True, "regions": [region]}
        def render(image, current, index, errors):
            image.putpixel((3, 3), (20, 30, 40, 255))
            image.info["font_size"] = 17
            return image
        with patch("core.editor_session._render_region_onto", side_effect=render) as renderer:
            first, errors = editor.render_session_image(session)
            repeat, repeated_errors = editor.render_session_image(session)
            self.assertFalse(errors + repeated_errors)
            self.assertEqual(renderer.call_count, 1)
            self.assertEqual(repeat.info, first.info)
            repeat.putpixel((3, 3), (0, 0, 0, 0))
            third, _ = editor.render_session_image(session)
            self.assertEqual(third.getpixel((3, 3)), (20, 30, 40, 255))
            # Original geometry controls mask use even if the visible bbox is unchanged.
            region["original_bbox"] = [0, 0, 19, 19]
            editor.render_session_image(session)
            self.assertEqual(renderer.call_count, 2)
            stamp = mask.stat()
            Image.new("L", (20, 20), 0).save(mask)
            os.utime(mask, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            editor.render_session_image(session)
            self.assertEqual(renderer.call_count, 3)
            Image.new("RGBA", (20, 20), "blue").save(base)
            updated, _ = editor.render_session_image(session)
            self.assertEqual(renderer.call_count, 4)
            self.assertEqual(updated.getpixel((18, 18)), (0, 0, 255, 255))

    def test_text_free_render_warnings_are_not_suppressed_by_frame_cache(self):
        base = self.root / "base.png"
        Image.new("RGBA", (12, 12), "white").save(base)
        session = {"base_image_path": str(base), "inpainted_image_path": str(base),
                   "inpainted_background_text_free": True,
                   "regions": [{"id": "r1", "translation": "text"}]}
        def render(image, region, index, errors):
            errors.append("fixture warning")
            return image
        with patch("core.editor_session._render_region_onto", side_effect=render) as renderer:
            for _ in range(2):
                _, errors = editor.render_session_image(session)
                self.assertEqual(errors, ["fixture warning"])
            self.assertEqual(renderer.call_count, 2)


    def test_frame_rendered_while_mask_changes_is_not_cached_under_old_mask(self):
        base, mask, font = self.root / "base.png", self.root / "mask.bmp", self.root / "font.ttf"
        Image.new("RGBA", (12, 12), "white").save(base)
        Image.new("L", (12, 12), 255).save(mask)
        original_mask = mask.read_bytes()
        font.write_bytes(b"fixture")
        session = {"base_image_path": str(base), "inpainted_image_path": str(base),
                   "inpainted_background_text_free": True,
                   "regions": [{"id": "r1", "translation": "text", "bbox": [0, 0, 10, 10],
                                "use_mask": True, "mask_path": str(mask),
                                "render": {"font_dir": str(font)}}]}
        def render(image, region, index, errors):
            Image.new("L", (12, 12), 0).save(mask)
            image.putpixel((3, 3), (10, 20, 30, 255))
            return image
        with patch("core.editor_session._render_region_onto", side_effect=render) as renderer:
            editor.render_session_image(session)
            mask.write_bytes(original_mask)
            editor.render_session_image(session)
            self.assertEqual(renderer.call_count, 2)

    def test_edit_reuses_unchanged_ink_and_keeps_layout_metadata(self):
        base, font = self.root / "base.png", self.root / "test.ttf"
        Image.new("RGBA", (20, 20), "white").save(base)
        font.write_bytes(b"fixture")
        session = {
            "inpainted_image_path": str(base),
            "inpainted_background_text_free": True,
            "regions": [
                {"bbox": [x, 2, x + 8, 10], "translation": text, "render": {"font_dir": str(font)}}
                for x, text in ((1, "first"), (10, "second"))
            ],
        }

        def draw(size, region, index, errors):
            layer = Image.new("RGBA", size)
            layer.putpixel((index, 2), (len(region["translation"]), 0, 0, 255))
            layer.info["font_size"] = index + 10
            return layer

        with patch.object(editor, "_render_region_layer", side_effect=draw) as render:
            first, _ = editor.render_session_image(session)
            session["regions"][0]["translation"] = "changed"
            second, errors = editor.render_session_image(session)
            self.assertFalse(errors)
            self.assertEqual(render.call_count, 3)
            self.assertEqual(first.info["font_size"], 12)
            self.assertEqual(second.info, first.info)
            self.assertNotEqual(first.getpixel((1, 2)), second.getpixel((1, 2)))
            self.assertEqual(first.getpixel((2, 2)), second.getpixel((2, 2)))

    def test_region_cache_does_not_keep_ink_if_mask_changed_during_render(self):
        mask = self.root / "mask.bmp"
        mask.write_bytes(b"before")
        region = {"translation": "ink", "use_mask": True, "mask_path": str(mask)}

        def draw(size, region, index, errors):
            mask.write_bytes(b"during")
            return Image.new("RGBA", size, "red")

        with patch.object(editor, "_render_region_layer", side_effect=draw) as render:
            editor._cached_region_patch((10, 10), region, 1)
            mask.write_bytes(b"before")
            editor._cached_region_patch((10, 10), region, 1)
            self.assertEqual(render.call_count, 2)
