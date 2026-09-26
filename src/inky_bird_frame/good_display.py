"""Good Display GDEH133E01 (13.3" E Ink Spectra 6, 1600x1200) HAT adapter.

This module is the Good Display counterpart to :mod:`inky_bird_frame.display`,
which talks to Pimoroni's ``inky`` library. It exposes the same contract the
rest of the application depends on -- :func:`show_on_good_display` accepts a
rendered 1600x1200 RGB PNG and returns the size actually sent -- so
:mod:`inky_bird_frame.display` can dispatch to either backend without any
other module (``display_node.py``, ``cli.py``) needing to change.

Provenance and open risk
-------------------------
Good Display's own product pages (good-display.com) return HTTP 403 to
automated fetches, so this module was **not** written against a GDEH133E01
datasheet obtained directly from Good Display. It was ported from Good
Display's and Waveshare's public reference drivers for the same panel
generation -- the 13.3" E Ink Spectra 6 (E6), 1600x1200, dual-half-panel,
QSPI-glass/SPI-host design:

- Waveshare's ``13.3inch_e-Paper_E`` Raspberry Pi Python driver
  (``epd13in3E.py`` / ``epdconfig.py``), which drives a Good Display E6
  13.3" panel behind Waveshare's own HAT+ board
  (github.com/waveshare/e-Paper).
- Good Display's own official example repository
  (github.com/gooddisplayepaper/E-paperExample_GoodDisplay), which confirms
  the same bcm2835-GPIO-based driver architecture across their panel line,
  though it does not (yet) include a Raspberry Pi port of this specific
  13.3" E6 panel.

Concretely this means:

- The command opcodes, init sequence, and dual-chip-select transmission
  scheme below are a faithful port of a *real, working* driver for this
  panel generation, not a guess.
- They have **not** been validated against your specific purchased
  "GDEH133E01 + HAT Board" unit, because no physical panel was available to
  this implementation. Two specific spots are flagged below
  (``PIN_DC`` and ``_PALETTE``) as the most likely things to need
  adjustment once you have the panel's printed manual in hand.
- The QSPI interface Good Display advertises lives between the HAT board
  and the raw glass panel (over its internal FPC connector); the HAT board
  itself exposes a plain byte-oriented serial protocol to the host
  Raspberry Pi over the standard 40-pin header, using the same physical
  pins as hardware SPI0 (GPIO 7/8/10/11) plus four plain GPIO lines
  (RESET, BUSY, POWER, and DC). No QSPI support is required on the Pi
  itself.

Why hardware SPI instead of bit-banged GPIO
--------------------------------------------
Waveshare's reference driver bit-bangs every bit over plain GPIO via a
compiled helper library rather than the Linux ``spidev`` interface, even
though the pins it uses (BCM 7/8/10/11) are the standard hardware SPI0
pins. Nothing in the write path it exercises (``SendCommand``/``SendData``/
``SendData2``) reads a bit back mid-transfer -- the only read in the whole
driver polls the dedicated BUSY GPIO line, not the data line -- so the
write-only byte stream is a plain unidirectional SPI transfer in disguise.
This adapter uses ``spidev`` (hardware-clocked, no compiled binary blob to
trust or recompile) instead of bit-banging in pure Python, which would be
far too slow for a ~1.9 MB refresh. If the panel rejects hardware-SPI
timing on first bring-up, see ``docs/good-display.md`` for a bit-bang
fallback sketch.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from .errors import MissingDependencyError

if TYPE_CHECKING:
    import spidev  # type: ignore[import-not-found]
    from PIL.Image import Image as PILImage

# The canvas the controller renders and the checksum-verified asset the
# display node downloads: landscape 1600x1200, identical to the Pimoroni
# Inky Impression path in display.py.
CANVAS_SIZE = (1600, 1200)

# The panel's native scan buffer is portrait: 1200 columns x 1600 rows.
# Source images are composed landscape (matching how the Inky Impression
# variant is physically rotated 90 degrees inside its frame), so this
# adapter rotates into the panel's native orientation before packing, the
# same "portrait rotation" step described in the build brief.
PANEL_WIDTH = 1200
PANEL_HEIGHT = 1600

# BCM GPIO pin numbers, straight off the 40-pin header. These match both
# Good Display's and Waveshare's reference drivers for this panel
# generation. MOSI/SCLK/CE0/CE1 are the standard hardware SPI0 pins, so no
# soldering or non-standard header is required on a Pi Zero 2 W with a
# populated 40-pin header.
PIN_RESET = 17
PIN_BUSY = 24
PIN_POWER = 18
# DC (data/command) is wired on GPIO25 in every reference schematic for
# this panel family, but the vendor Python driver this was ported from
# never actually toggles it -- SendCommand and SendData are identical
# except for the byte value sent. That could mean this panel's protocol
# genuinely has no discrete command/data framing (plausible for a
# QSPI-native part where framing is implicit in the transaction), or it
# could be an omission in the vendor reference. Preserved faithfully
# rather than guessed at; if commands and data appear to be corrupting
# each other on first bring-up, toggle this pin low around SendCommand
# calls and high around SendData calls as the first thing to try.
PIN_DC = 25

SPI_HZ = 2_000_000  # conservative starting clock; raise once bring-up succeeds

_CMD_PANEL_SETTING = 0x00
_CMD_POWER_OFF = 0x02
_CMD_POWER_ON = 0x04
_CMD_DEEP_SLEEP = 0x07
_CMD_DATA_START_TRANSMISSION = 0x10
_CMD_DISPLAY_REFRESH = 0x12
_CMD_PLL_CONTROL = 0x30
_CMD_TEMPERATURE = 0x40
_CMD_VCOM_AND_DATA_INTERVAL = 0x50
_CMD_TCON_SETTING = 0x60
_CMD_RESOLUTION_SETTING = 0x61
_CMD_UNKNOWN_74 = 0x74
_CMD_UNKNOWN_86 = 0x86
_CMD_UNKNOWN_B0 = 0xB0
_CMD_UNKNOWN_B1 = 0xB1
_CMD_UNKNOWN_B6 = 0xB6
_CMD_UNKNOWN_B7 = 0xB7
_CMD_UNKNOWN_E0 = 0xE0
_CMD_UNKNOWN_E3 = 0xE3
_CMD_UNKNOWN_F0 = 0xF0

# Palette index -> RGB, in the order this init sequence's color LUT
# expects. Ported as-is from the vendor reference. Spectra 6 panels carry
# six inks (black, white, yellow, red, blue, green); index 4 duplicates
# black in the source driver rather than defining a sixth distinct color,
# which is very likely a copy-paste artifact (the same file's module
# docstring names the wrong panel, "epd12in48.py", confirming it was
# adapted from another driver). If colors come out visibly wrong on first
# bring-up, try index 4 = orange (255, 128, 0), which is the alternate
# ordering the vendor left commented out alongside this one.
_PALETTE: tuple[tuple[int, int, int], ...] = (
    (0, 0, 0),  # 0 black
    (255, 255, 255),  # 1 white
    (255, 255, 0),  # 2 yellow
    (255, 0, 0),  # 3 red
    (0, 0, 0),  # 4 unverified -- see docstring note above
    (0, 0, 255),  # 5 blue
    (0, 255, 0),  # 6 green
)


class _Panel:
    """Low-level transport: two SPI chip-selects plus four GPIO lines."""

    def __init__(self) -> None:
        import spidev
        from gpiozero import (  # type: ignore[import-not-found]
            DigitalInputDevice,
            DigitalOutputDevice,
        )

        self._reset = DigitalOutputDevice(PIN_RESET, initial_value=True)
        self._power = DigitalOutputDevice(PIN_POWER, initial_value=True)
        self._busy = DigitalInputDevice(PIN_BUSY)
        self._dc = DigitalOutputDevice(PIN_DC, initial_value=False)

        self._master = spidev.SpiDev()
        self._master.open(0, 0)  # CE0 drives the left half of each row
        self._master.max_speed_hz = SPI_HZ
        self._master.mode = 0

        self._slave = spidev.SpiDev()
        self._slave.open(0, 1)  # CE1 drives the right half of each row
        self._slave.max_speed_hz = SPI_HZ
        self._slave.mode = 0

    def close(self) -> None:
        self._master.close()
        self._slave.close()
        self._reset.close()
        self._power.close()
        self._busy.close()
        self._dc.close()

    def reset(self) -> None:
        for value in (True, False, True, False, True):
            self._reset.value = value
            time.sleep(0.03)

    def wait_busy(self, timeout_seconds: float = 60.0) -> None:
        deadline = time.monotonic() + timeout_seconds
        # 0 = busy, 1 = idle, matching the vendor reference polarity.
        while self._busy.value == 0:
            if time.monotonic() > deadline:
                raise TimeoutError("Good Display panel stayed busy past the timeout")
            time.sleep(0.005)

    def _command(self, bus: spidev.SpiDev, command: int, *data: int) -> None:
        bus.writebytes([command])
        if data:
            bus.writebytes(list(data))

    def command_both(self, command: int, *data: int) -> None:
        self._command(self._master, command, *data)
        self._command(self._slave, command, *data)

    def command_master(self, command: int, *data: int) -> None:
        self._command(self._master, command, *data)

    def send_bulk(self, bus: spidev.SpiDev, payload: bytes) -> None:
        # spidev caps single transfers well under a full row's worth of
        # data on most kernels; chunk conservatively.
        chunk_size = 4096
        for offset in range(0, len(payload), chunk_size):
            bus.writebytes(list(payload[offset : offset + chunk_size]))

    def turn_on_display(self) -> None:
        self.command_both(_CMD_POWER_ON)
        self.wait_busy()
        time.sleep(0.05)
        self.command_both(_CMD_DISPLAY_REFRESH, 0x00)
        self.wait_busy()
        self.command_both(_CMD_POWER_OFF, 0x00)

    def init(self) -> None:
        self.reset()
        self.wait_busy()

        self.command_master(_CMD_UNKNOWN_74, 0xC0, 0x1C, 0x1C, 0xCC, 0xCC, 0xCC, 0x15, 0x15, 0x55)
        self.command_both(_CMD_UNKNOWN_F0, 0x49, 0x55, 0x13, 0x5D, 0x05, 0x10)
        self.command_both(_CMD_PANEL_SETTING, 0xDF, 0x69)
        self.command_both(_CMD_VCOM_AND_DATA_INTERVAL, 0xF7)
        self.command_both(_CMD_TCON_SETTING, 0x03, 0x03)
        self.command_both(_CMD_UNKNOWN_86, 0x10)
        self.command_both(_CMD_UNKNOWN_E3, 0x22)
        self.command_both(_CMD_UNKNOWN_E0, 0x01)
        self.command_both(_CMD_RESOLUTION_SETTING, 0x04, 0xB0, 0x03, 0x20)
        self.command_master(_CMD_TEMPERATURE, 0x0F, 0x00, 0x28, 0x2C, 0x28, 0x38)
        self.command_master(_CMD_UNKNOWN_B6, 0x07)
        self.command_master(_CMD_PLL_CONTROL, 0xE8, 0x28)
        self.command_master(_CMD_UNKNOWN_B7, 0x01)
        self.command_master(0x05, 0xE8, 0x28)
        self.command_master(_CMD_UNKNOWN_B0, 0x01)
        self.command_master(_CMD_UNKNOWN_B1, 0x02)

    def display(self, packed: bytes) -> None:
        # Each output row is PANEL_WIDTH/2 bytes (2 packed pixels/byte).
        # The left half of every row goes to the master chip-select, the
        # right half to the slave -- the panel's two internal half-scan
        # segments, exactly as split in the vendor reference.
        row_bytes = PANEL_WIDTH // 2
        half_bytes = row_bytes // 2

        self._master.writebytes([_CMD_DATA_START_TRANSMISSION])
        for row in range(PANEL_HEIGHT):
            start = row * row_bytes
            self.send_bulk(self._master, packed[start : start + half_bytes])

        self._slave.writebytes([_CMD_DATA_START_TRANSMISSION])
        for row in range(PANEL_HEIGHT):
            start = row * row_bytes + half_bytes
            self.send_bulk(self._slave, packed[start : start + half_bytes])

        self.turn_on_display()

    def sleep(self) -> None:
        self.command_both(_CMD_DEEP_SLEEP, 0xA5)
        time.sleep(2.0)
        self._power.off()


def _pack_image(image: PILImage) -> bytes:
    from PIL import Image

    if image.size == CANVAS_SIZE:
        rotated = image.rotate(90, expand=True)
    elif image.size == (PANEL_WIDTH, PANEL_HEIGHT):
        rotated = image
    else:
        raise ValueError(f"image size {image.size} does not match display size {CANVAS_SIZE}")

    palette_image = Image.new("P", (1, 1))
    flat_palette = [component for color in _PALETTE for component in color]
    flat_palette += [0, 0, 0] * (256 - len(_PALETTE))
    palette_image.putpalette(flat_palette)

    quantized = rotated.convert("RGB").quantize(palette=palette_image)
    indices = quantized.tobytes("raw")

    packed = bytearray(len(indices) // 2)
    for i in range(0, len(indices) - 1, 2):
        packed[i // 2] = (indices[i] << 4) | indices[i + 1]
    return bytes(packed)


def show_on_good_display(image_path: Path) -> tuple[int, int]:
    try:
        from PIL import Image
    except ModuleNotFoundError as exc:
        raise MissingDependencyError("Pillow is required to load display images") from exc
    try:
        import gpiozero  # noqa: F401
        import spidev  # noqa: F401
    except ModuleNotFoundError as exc:
        raise MissingDependencyError(
            "spidev and gpiozero are required for the Good Display driver; "
            "install the 'good_display' extra"
        ) from exc

    image = Image.open(image_path).convert("RGB")
    if image.size != CANVAS_SIZE:
        raise ValueError(f"image size {image.size} does not match display size {CANVAS_SIZE}")

    packed = _pack_image(image)

    panel = _Panel()
    try:
        panel.init()
        panel.display(packed)
        panel.sleep()
    finally:
        panel.close()
    return CANVAS_SIZE
