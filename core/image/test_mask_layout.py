from unittest import TestCase

import cv2
import numpy as np

from core.image.image_utils import binary_mask_rect, calculate_centroid_expansion_box
from core.pipeline import _safe_area_box_for_mask, _safe_area_dimensions_for_mask


class MaskLayoutTest(TestCase):
    def test_cropped_layout_keeps_page_rounding_and_mask_extent(self):
        for x, y in ((0, 0), (20, 18), (21, 19), (64, 40)):
            with self.subTest(x=x, y=y):
                mask = np.zeros((70, 100), dtype=np.uint8)
                mask[y:y + 30, x:x + 36] = 255
                bbox, center, safe = _safe_area_box_for_mask(mask, 3, (100, 70))
                self.assertEqual(center, (x + 17.5, y + 14.5))
                self.assertEqual(bbox, (round(x + 2.5), round(y + 2.5), 30, 24))
                self.assertEqual(calculate_centroid_expansion_box(mask, 3), (bbox, center))
                expected = cv2.distanceTransform(
                    np.pad(mask, 1), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
                )[1:-1, 1:-1] >= 3
                np.testing.assert_array_equal(safe, expected)

    def test_empty_and_strided_masks_and_zero_padding(self):
        mask = np.zeros((60, 80), dtype=bool)
        self.assertIsNone(_safe_area_dimensions_for_mask(mask, 0, (80, 60)))
        mask[20:40, 30:50] = True
        self.assertEqual(binary_mask_rect(mask[:, ::2]), (15, 20, 10, 20))
        self.assertEqual(binary_mask_rect(np.array([[-2, 0, 3]])), (2, 0, 1, 1))
        self.assertTrue(_safe_area_box_for_mask(mask, 0, (80, 60))[2].all())
        self.assertEqual(calculate_centroid_expansion_box(mask, 0)[0], (30, 20, 18, 18))

    def test_unequal_padding_and_connected_lobes_keep_full_frame_result(self):
        mask = np.zeros((165, 187), dtype=np.uint8)
        cv2.circle(mask, (39, 60), 20, 255, -1)
        cv2.circle(mask, (126, 60), 20, 255, -1)
        mask[59:62, 39:126] = 255
        box, center, moved = calculate_centroid_expansion_box(mask, 4, 3, 5, return_constricted=True)
        self.assertTrue(moved)
        self.assertEqual(center, (39.0, 60.0))
        self.assertEqual(box[0] + box[2] / 2, center[0])
        self.assertEqual(box[1] + box[3] / 2, center[1])
