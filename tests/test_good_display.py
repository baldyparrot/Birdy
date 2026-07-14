from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from inky_bird_frame import good_display
from inky_bird_frame.errors import MissingDependencyError


class PackImageTests(unittest.TestCase):
    def test_rotates_landscape_canvas_into_native_portrait_orientation(self) -> None:
        image = Image.new("RGB", good_display.CANVAS_SIZE, color=(255, 255, 255))

        packed = good_display._pack_image(image)

        # Two panel pixels are packed per byte, split across the two
        # half-panel chip-selects, so the byte count must match exactly
        # half the native portrait pixel count.
        expected_bytes = (good_display.PANEL_WIDTH * good_display.PANEL_HEIGHT) // 2
        self.assertEqual(len(packed), expected_bytes)

    def test_accepts_already_portrait_images_without_rotating(self) -> None:
        image = Image.new(
            "RGB", (good_display.PANEL_WIDTH, good_display.PANEL_HEIGHT), color=(0, 0, 0)
        )

        packed = good_display._pack_image(image)

        expected_bytes = (good_display.PANEL_WIDTH * good_display.PANEL_HEIGHT) // 2
        self.assertEqual(len(packed), expected_bytes)
        # An all-black portrait image should quantize entirely to palette
        # index 0 (black), packed two-per-byte as 0x00.
        self.assertTrue(all(byte == 0x00 for byte in packed))

    def test_rejects_mismatched_image_size(self) -> None:
        image = Image.new("RGB", (100, 100), color=(255, 255, 255))

        with self.assertRaises(ValueError):
            good_display._pack_image(image)


class ShowOnGoodDisplayTests(unittest.TestCase):
    def test_raises_missing_dependency_when_hardware_libraries_are_unavailable(self) -> None:
        # spidev/gpiozero are Raspberry Pi-only and are not installed in
        # this (or any non-Pi) test environment, so this exercises the
        # real ModuleNotFoundError path rather than a mocked one.
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "plate.png"
            Image.new("RGB", good_display.CANVAS_SIZE, color=(255, 255, 255)).save(path)

            with self.assertRaises(MissingDependencyError):
                good_display.show_on_good_display(path)


if __name__ == "__main__":
    unittest.main()
