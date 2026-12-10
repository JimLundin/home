+++
id = "0wan8rp4"
title = "Declare the Charybdis keymap in Workspace and sync it to the keyboard"
kind = "spec"
status = "open"
priority = "normal"
labels = ["keyboard", "charybdis"]
created = 2026-12-10T20:39:52Z
+++

## Problem

The Charybdis Nano's keymap lives only on the keyboard, in VIA's dynamic keymap, and Workspace depends on parts of it. A firmware reset on 2026-12-10 wiped it. Restoring the layout from VIA's own export (`Documents\charybdis_nano.layout.json`) brought back a stale Tab thumb, `LT(1,KC_TAB)`, so the Apps layer stopped working: Workspace reads a held Right Alt as Apps and needs `MT(MOD_RALT,KC_TAB)` there.

Commits `3f7e2e2` and `6d00bf5` patch that one key: the desktop reads layer 0, row 3, column 0 over VIA's raw HID channel at start and on every device broadcast, and writes the Apps thumb back if it differs. That covers the key Workspace needs, but:

- the rest of the keymap still has no source but VIA's UI and a JSON export outside the repo, which drifts from what Workspace expects;
- loading that export in VIA fights the repair until the next device change;
- the laptop's layout is declared in `settings/layout.py` while the Charybdis's equivalent is not declared anywhere Workspace can read, check or draw.

## Intended design

To shape. The direction: Workspace declares the Charybdis's whole keymap in its own format, in `settings/`, and owns putting it on the keyboard, so VIA's app and its export are no longer the source of truth and a reset needs no manual step.

Questions to settle:

- **Format.** A board of the keyboard model's own bindings (`keyboard.actions`), shared with the laptop's Miryoku layout where the two agree, or a separate firmware keymap of QMK keycodes. Sharing would let the key map view draw both keyboards from one declaration.
- **Transport.** Keep VIA's dynamic keymap protocol as the transport only (per-key `0x04`/`0x05`, or the buffer commands `0x12`/`0x13`) on the stock firmware, or build and flash our own QMK firmware again (retired in `13ab186`).
- **Scope.** Whether Workspace owns every key on every layer, or only a declared set, leaving the rest to the person.
- **Writing.** Write only keys that differ, so the EEPROM isn't rewritten on every plug-in. Report a keyboard on another VIA protocol rather than writing in the wrong encoding, as the Apps thumb repair does.
- **What it replaces.** The `AppsThumb` repair and `settings/layout.py`'s `APPS_THUMB` fold into the whole-keymap sync.

## Acceptance

- The Charybdis's keymap is declared once in the repo, and nothing else is its source.
- After a firmware reset, plugging the Charybdis in restores the whole declared keymap with no VIA step.
- A keymap that already matches gets no writes.
- The desktop log records each key it writes, with the keycode it replaced.
- The README's Charybdis section no longer mentions VIA's app or a layout export.

## Notes

- 2026-12-10T20:39:52Z laptop·claude note: opened.
