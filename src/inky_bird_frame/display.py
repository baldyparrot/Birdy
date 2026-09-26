"""Display adapter: dispatches to the configured e-paper driver backend."""

from __future__ import annotations

import os
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

from .errors import MissingDependencyError

DISPLAY_DRIVER_ENV = "INKY_BIRD_DISPLAY_DRIVER"


class _InkyDisplay(Protocol):
    width: int
    height: int

    def set_image(self, image: object) -> None: ...

    def show(self) -> None: ...


def show_on_inky(image_path: Path) -> tuple[int, int]:
    """Push a rendered plate to the configured display hardware.

    Reads ``INKY_BIRD_DISPLAY_DRIVER`` (defaulting to ``inky``) so the
    display-node systemd/launchd unit, `display-cycle`, `display-image`,
    and `prepare-image --display` all resolve the same hardware backend
    without threading a config object through every call site.
    """
    driver = os.environ.get(DISPLAY_DRIVER_ENV, "inky").strip().lower()
    if driver == "good_display":
        from .good_display import show_on_good_display

        return show_on_good_display(image_path)
    if driver != "inky":
        raise MissingDependencyError(
            f"Unknown {DISPLAY_DRIVER_ENV}: {driver!r} (expected 'inky' or 'good_display')"
        )
    return _show_on_pimoroni_inky(image_path)


def _show_on_pimoroni_inky(image_path: Path) -> tuple[int, int]:
    try:
        from PIL import Image
    except ModuleNotFoundError as exc:
        raise MissingDependencyError("Pillow is required to load display images") from exc
    try:
        module = import_module("inky.auto")
    except ModuleNotFoundError as exc:
        raise MissingDependencyError("Pimoroni Inky is required for display output") from exc

    image = Image.open(image_path).convert("RGB")
    auto = cast(Callable[[], _InkyDisplay], module.auto)
    display = auto()
    expected_size = (display.width, display.height)
    if image.size != expected_size:
        raise ValueError(f"image size {image.size} does not match display size {expected_size}")
    display.set_image(image)
    display.show()
    return expected_size
