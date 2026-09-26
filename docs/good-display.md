# Good Display GDEH133E01 hardware variant

This fork substitutes a **Good Display GDEH133E01** panel on their "EPD and
HAT Board" (13.3", E Ink Spectra 6, 1600x1200) for the upstream project's
Pimoroni Inky Impression 13.3" (PIM774). Everything on the controller side
(discovery, Codex generation, the review pipeline, catalog, HTTP service) is
unmodified and runs exactly as documented in [`installation.md`](installation.md)
regardless of which panel the display node drives.

This document covers only what's different: the display-node hardware, the
`good_display` driver module, and what still needs to be confirmed once the
physical panel is in hand.

## Read this first: what could not be verified

Good Display's own site (good-display.com and e-paper-display.com) returns
HTTP 403 to every automated fetch attempted while building this adapter, so
**no part of this document was written from a GDEH133E01 datasheet obtained
directly from Good Display.** Everything below is instead grounded in two
public, real, working references for the same panel generation:

- Waveshare's `13.3inch_e-Paper_E` Raspberry Pi driver
  (`epd13in3E.py` / `epdconfig.py`), which drives a Good Display E6 13.3"
  panel behind Waveshare's own HAT+ board
  (github.com/waveshare/e-Paper).
- Good Display's own official example repository
  (github.com/gooddisplayepaper/E-paperExample_GoodDisplay), which confirms
  the same GPIO/bcm2835-based driver architecture is used consistently
  across their panel line, though it does not yet include a Raspberry Pi
  port of this specific 13.3" E6 panel.

Treat the adapter as **code-complete but hardware-unverified**. Before
wiring up live discovery, work through the checkpoint in
["Prove the panel without Codex"](#prove-the-panel-without-codex) below and
be ready to adjust the two spots flagged in
`src/inky_bird_frame/good_display.py`:

1. **`PIN_DC`** — the vendor driver this was ported from never toggles the
   DC (data/command) GPIO line, even though it's wired. That could mean
   this panel's protocol has no discrete command/data framing, or it could
   be an omission in the vendor reference (the same file's own module
   docstring names the wrong panel, `epd12in48.py`, which is itself
   evidence of copy-paste history). If commands and data appear to
   corrupt each other on first bring-up, toggling this pin around
   `SendCommand`/`SendData` calls is the first thing to try.
2. **`_PALETTE`** — the color-index-to-nibble mapping the init sequence's
   LUT expects. Ported as-is from the vendor reference; if colors come out
   wrong, the module docstring notes the alternate ordering the vendor
   left commented out alongside it.

If your purchased HAT ships with a printed manual or USB stick, cross-check
its pin table and init sequence against `good_display.py` before power-up.

## What "QSPI" actually means for this build

The brief's open engineering question was whether QSPI vs. standard SPI
would make the driver interface diverge meaningfully from a typical panel
swap. Based on the Waveshare reference for the same panel generation, it
does not, for one specific reason:

**QSPI is used between the HAT board and the raw glass panel**, over the
panel's internal FPC connector. It is not exposed to the Raspberry Pi. The
HAT board itself exposes a plain, byte-oriented serial protocol to the
host on the standard 40-pin header — the exact same physical pins as
hardware SPI0, plus four plain GPIO lines:

| Signal | BCM GPIO | Physical pin | Notes |
| --- | --- | --- | --- |
| SCLK | 11 | 23 | SPI0 SCLK |
| MOSI | 10 | 19 | SPI0 MOSI |
| CE0 (master CS) | 8 | 24 | drives the left half of each row |
| CE1 (slave CS) | 7 | 26 | drives the right half of each row |
| RESET | 17 | 11 | |
| BUSY | 24 | 18 | input; 0 = busy, 1 = idle |
| POWER | 18 | 12 | HAT power-enable |
| DC | 25 | 22 | wired but unused in the reference driver; see above |

The panel is internally split into two half-scan segments, each with its
own chip-select (`CE0`/`CE1`) — a consequence of the resolution, not
anything QSPI-specific. Nothing here requires soldering or a
non-40-pin header.

## Why the adapter uses `spidev` instead of bit-banging

The Waveshare reference bit-bangs every bit over plain GPIO through a
compiled helper library, even though the pins it uses are the standard
hardware SPI0 pins. Digging into why: nothing in the write path it
actually exercises (`SendCommand`/`SendData`/`SendData2`) reads a bit back
mid-transfer — the only read in the whole driver polls the dedicated BUSY
GPIO line, not the data line. That means the write-only byte stream is a
plain unidirectional SPI transfer wearing a disguise, and `spidev`
(hardware-clocked, no compiled binary blob to trust or recompile) should
be a safe, faster substitute. `src/inky_bird_frame/good_display.py` takes
that bet. A full-panel refresh pushes roughly 1.9 MB (1200x1600 px, 2
pixels packed per byte, split across two chip-selects); pure-Python
bit-banging that volume of data through `gpiozero` would take minutes
instead of the "tens of seconds" the upstream project reports for the
Pimoroni panel. If hardware SPI turns out to be incompatible with this
panel's timing on first bring-up, the fallback is to port the bit-bang
loop from `epdconfig.py`'s `spi_writebyte`/`spi_writebyte2` using
`gpiozero.DigitalOutputDevice` on `PIN_SCLK`/`PIN_MOSI` — expect that path
to be much slower.

## GPIO/SPI compatibility with Raspberry Pi Zero 2 W

- All eight signals above live on the standard 40-pin header; a Pi Zero 2 W
  needs a **pre-soldered 40-pin header** (it doesn't ship with one) but no
  other modification. This matches the same caveat the upstream project
  documents for the Pimoroni panel.
- The two chip-selects (CE0 **and** CE1) must both be available. Raspberry
  Pi OS's boot config needs `dtparam=spi=on` only — **do not** add
  `dtoverlay=spi0-0cs` (the setting the upstream Pimoroni doctor check
  looks for), since that overlay frees GPIO7/GPIO8 for other uses by
  disabling the hardware chip-selects this HAT needs on both lines.
  `inky-bird-frame doctor display` checks for the right setting
  automatically once `display_node.driver = "good_display"` is set.
- Current draw during refresh has not been independently confirmed against
  the Pi Zero 2 W's onboard 5V rail — the bill of materials in the build
  brief assumes the panel draws power parasitically off the Pi's 5V header
  pins the way most Waveshare/Good Display e-paper HATs do, with no
  separate barrel-jack input. Confirm this against your specific HAT's
  manual before relying on the 5V 2.5A Micro-USB supply alone; if the
  panel needs more current than the Pi's onboard regulation can pass
  through during a refresh, brownouts during `TurnOnDisplay` are the
  symptom to watch for.

## Installing the display-node dependencies

Where the upstream guide installs Pimoroni's environment and the `[inky]`
extra, install a plain virtualenv and the `[good_display]` extra instead:

```bash
python3 -m venv "$HOME/.virtualenvs/good-display"
"$HOME/.virtualenvs/good-display/bin/python" -m pip install --upgrade pip
git clone https://github.com/veteranbv/inky-bird-frame.git   # or this fork
cd inky-bird-frame
"$HOME/.virtualenvs/good-display/bin/python" -m pip install -e '.[good_display]'
```

`deploy/install-display-local.sh` reads `display_node.driver` from your
config file automatically and installs the matching extra
(`good_display.venv` under `~/.virtualenvs/good-display` by default) and
exports `INKY_BIRD_DISPLAY_DRIVER=good_display` in the systemd unit it
generates, so `display-cycle` picks the right backend without further
configuration once installed as a service.

Set `display_node.driver = "good_display"` in your display node's
`config.toml` (see `config.example.toml`).

## Prove the panel without Codex

This mirrors checkpoint 3 in [`installation.md`](installation.md#3-connect-the-display-to-the-controller):
send the repo's included Eastern Bluebird plate directly, with no
controller or Codex involved.

```bash
cd "$HOME/inky-bird-frame"
export INKY_BIRD_DISPLAY_DRIVER=good_display
"$HOME/.virtualenvs/good-display/bin/inky-bird-frame" display-image \
  catalog/species/12942-eastern-bluebird/display.png
```

Do not continue to live rotation until this succeeds. If it fails, `doctor
display` reports `good_display_hardware` and `boot_config` checks that
narrow down whether the issue is the SPI device nodes, the boot
configuration, or something the panel itself is rejecting:

```bash
"$HOME/.virtualenvs/good-display/bin/inky-bird-frame" doctor display \
  --config "$HOME/.config/inky-bird-frame/config.toml"
```

## Everything else

Once the panel test above succeeds, the rest of
[`installation.md`](installation.md) applies unchanged: connecting to the
controller, installing the systemd timer, and verifying automatic
recovery. The only display-node-specific difference throughout is the
`driver = "good_display"` config value and the `[good_display]` extra in
place of `[inky]`.
