# port/gx9/novahold_pin — NOVAHOLD + T147 planepin + upstream disp.c hand-back (independent tree)

This directory is an **independent copy** of `port/gx9/novahold` with `port/gx9/planepin` linked in.
It never writes to `port/gx9/novahold/`, `port/gx9/planepin/`, or `out/GX9LDR_NOVAHOLD*.BIN`; its
artefact is `out/GX9LDR_NOVAHOLD_PIN_ZH.BIN`.

Read `reports/novahold-pin.md` for the full evidence, the upstream `repo/developer/src/disp.c`
mechanism → implementation table, the slot protocol, risks and the flight plan.  This file is the
short operator/engineer card.

## Build & test

```bash
sh port/gx9/novahold_pin/build_novahold_pin.sh
```
One command: stub assembly → compile → link @ `0x00A13000` → GXLD size check → **208** static checks
→ **256** unicorn assertions → the four unchanged NOVAHOLD suites (repair / idxflip / zh oracle /
zh diff) → `out/GX9LDR_NOVAHOLD_PIN_ZH.BIN` + `out/novahold_pin/build-info.txt`.

Expected artefact: **200,128 B**, sha256 `1d4e7b87e9842bddd8963b25b90c8841a5f5c2167f760f868aaa377b42f7a53d`
(two consecutive builds produce the same hash).

## What is in it

| piece | source | notes |
|---|---|---|
| freeze the swap funnel + paint the Interface page | `novahold_pin.c` (copy of `novahold.c`) | unchanged mechanism; band-level REPAIR + the 00:20 `DC_CLEAN_INV` fix are synced from the live tree |
| two planepin hooks (visibility applier entry, plane-source setter entry) | `planepin.c/.h`, `stub_pin.S`, `stub_pin.ld`, `blob_pin.S` | copies; only change: `planepin_uninstall()` no longer wipes the borrowed padding (release never wipes) |
| slot protocol 48+28+28 | `novahold_pin.c` (`slot_scan`/`seg_is_shape`) | 0xFF **or** byte-for-byte a known stub shape; cleanup at install only |
| upstream `buf_copy` hand-back | `novahold_pin.c` (`buf_copy_vis`, `rel_phase`) | two-phase: real swap → next exchange: wait RELWAIT, copy new front over F, hand back |
| `disp_release_wait_ms = 34` | `RELWAIT=` | only used when `COPY=1` |
| `SHADOW_D` substitute | `shadow_check()` | reads plane table `0x05F8D890+0x0c`; counters only |
| `vis_reapply` / `LOCK13` / real `SHADOW_D` | **not implemented** | see the report §4.4: the ABI/address is not measured on GX9; spec only, no guessed addresses |

## Card config (a:\NOVAHOLD.CFG)

Defaults in code: `PIN=0 ARM=1 VIS=1 OUT1=0 COPY=0 RELWAIT=34 SHADOW=1`.
The first flight uses every behaviour-changing mechanism OFF (`PIN=0 COPY=0`):

```
HOOK=1
FRAMES=600
HOLD=10000
SETTLE=3000
WAIT=10000
PANELW=864
PROBE=1
DRAW=1
INTACT=1
RERENDER=0
REPAIR=1
PIN=0
ARM=1
VIS=1
OUT1=0
COPY=0
RELWAIT=34
SHADOW=1
```

Log (`a:\NOVAHOLD.LOG`, truncate-write — the last write wins): `verdict=`, `why=0x`, `pin= arm=
pinwhy= ppinst= ppclean=`, `vis= visf= visu= viss= visbad= src= pinhit= pinsame= pinfor= pinbad=`,
`copy= relwait= relp= copies= shadow= shbad= shlast=`, `intact= repairs= rep_bands=`.

> **CFG size limit**: the payload reads the card config into `char cfgbuf[512]` with
> `p_file_read(..., 511)`, so **a CFG longer than 511 B is silently truncated** (keys after the cut
> are simply not applied).  The first-flight card config is 328 B / 18 keys.  Keep it under 511 B.

## Files

| file | identical to | role |
|---|---|---|
| `novahold_pin.c` | fork of `novahold.c` | the integration point (slot protocol, pin arm/disarm, two-phase release, log) |
| `sites.h`, `plat_gx9.c/.h`, `ui.c/.h`, `ui_i18n.c`, `stub.S`, `blob.S`, `novahold.ld` | `../novahold/` (which is byte-identical to `nova_min`/`nova_ui`/`hookdraw`) | unchanged copies; `check_novahold_pin.py` group 15 asserts that |
| `planepin.c/.h`, `stub_pin.S`, `stub_pin.ld`, `blob_pin.S` | `../planepin/` (only the uninstall fix) | the two T147 mechanisms |
| `check_novahold_pin.py` | extension of `../novahold/check_novahold.py` | 133 original red lines + 75 T147/disp.c checks |
| `test_novahold_pin_unicorn.py` | extension of `../novahold/test_novahold_unicorn.py` | 124 original scenarios + T1–T7 |
| `build_novahold_pin.sh` | — | the one command above |

## Hard rules kept here

- RAM only; no flash, no `0x70`, no `0x40000000`; Thumb bits on every firmware call.
- Every hook entry does bounded work.  The only wait is `RELWAIT` in the hand-back (upstream does the
  same inside `disp_swap_post`), and only when `COPY=1`.
- A site is written only after its 4 original bytes + continuation (+ the builder branch for the applier)
  match the analysed values; any mismatch = nothing written.
- **Release paths never wipe the trampolines**; a leftover stub is recognised byte-for-byte at the
  next install and cleaned there (a release may still be executing through it — the DISPHOLD bug).
