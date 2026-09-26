from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from inky_bird_frame import display
from inky_bird_frame.errors import MissingDependencyError


class ShowOnInkyDispatchTests(unittest.TestCase):
    def test_defaults_to_pimoroni_inky_when_env_var_is_unset(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(display.DISPLAY_DRIVER_ENV, None)
            with patch(
                "inky_bird_frame.display._show_on_pimoroni_inky", return_value=(1600, 1200)
            ) as pimoroni:
                result = display.show_on_inky(Path("plate.png"))

        pimoroni.assert_called_once_with(Path("plate.png"))
        self.assertEqual(result, (1600, 1200))

    def test_dispatches_to_good_display_driver(self) -> None:
        with (
            patch.dict(os.environ, {display.DISPLAY_DRIVER_ENV: "good_display"}),
            patch(
                "inky_bird_frame.good_display.show_on_good_display",
                return_value=(1600, 1200),
            ) as good_display,
        ):
            result = display.show_on_inky(Path("plate.png"))

        good_display.assert_called_once_with(Path("plate.png"))
        self.assertEqual(result, (1600, 1200))

    def test_driver_selection_is_case_insensitive_and_trims_whitespace(self) -> None:
        with (
            patch.dict(os.environ, {display.DISPLAY_DRIVER_ENV: " Good_Display \n"}),
            patch(
                "inky_bird_frame.good_display.show_on_good_display",
                return_value=(1600, 1200),
            ) as good_display,
        ):
            display.show_on_inky(Path("plate.png"))

        good_display.assert_called_once_with(Path("plate.png"))

    def test_rejects_unknown_driver(self) -> None:
        with (
            patch.dict(os.environ, {display.DISPLAY_DRIVER_ENV: "waveshare"}),
            self.assertRaisesRegex(MissingDependencyError, "Unknown"),
        ):
            display.show_on_inky(Path("plate.png"))


if __name__ == "__main__":
    unittest.main()
