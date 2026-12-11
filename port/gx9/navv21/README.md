# navv21 — navv20 + a LUT strength that actually does something

`out/GX9LDR_NAVV21.BIN` (sealed, raw + 40 B GX9S trailer) · `out/NOVALANG_NAVV21.BIN` (navv20's pack,
byte-identical: navv21 adds no string to the catalogue).

    sh port/gx9/navv21/build_navv21.sh      # compiles, runs every suite, publishes the BIN
    python port/gx9/navv21/mk_cards_navv21.py   # the two desktop cards

> **Status: offline only.** Nothing in this directory has been on a real GX9. Every claim below is
> backed by a unicorn run against the real firmware bytes and the real payload; the sentences that
> need the camera say so.

---

## 1 What the Looks page's third row used to be

navv13 shipped the Looks page as three rows:

| row | navv13..navv20 |
|---|---|
| LUT On/Off | real: writes flags 0x07 / mode 7 into the live 3D-LUT section |
| LUT select | real: identity vs `a:\NOVALUT.BIN` |
| LUT strength | **`*` preview** — the engine had no strength knob, so the four values only changed what the row *displayed* |

The GX9 firmware genuinely has no strength field; `reports/upstream-port-2026-12-11.md` §1.4/§3 says
so and rates upstream's `lutc.c` at **0 unknowns and 0 firmware addresses**. That is the whole idea of
navv21: strength is not a missing firmware setting, it is **a table we compute ourselves**.

## 2 What a strength rung actually is

`lutc.c:53-61` (`lut9_strength`) mixes the card table with the identity table:

    out[x] = identity[x] + s/100 * (card[x] - identity[x])        (per 6-bit component,
                                                                 rounding half away from zero)

so a rung is a **different 729-node table**, not a parameter. navv21 ports that file **verbatim**
(`lut9.c`) and feeds the result through the node order navv13 already owns:

    lut3d_unpack(card)  ->  lut9_strength(s)  ->  lut3d_pack()  ->  g_lut3d_pack[1]  ->  section

`g_lut3d_pack[1]` is the array the navv20 relay and `lut3d_menu_apply()` already read, so **a strength
change uses the existing write path**. No new hook, no new firmware address, no new site.

### Why five rungs and not upstream's 0..100

Upstream's parameter is continuous (`s` 0..100). The menu row is cycled with one key press, and this
menu's row budget is the list the firmware's own model gives it; a 101-entry list is not usable on a
body with up/down keys, and it would be a *fifth* place where "how many values may a row have"
lives. We use the five rungs upstream's own preview path walks in 25 steps — 0 / 25 / 50 / 75 / 100 —
which covers identity, the three interior states and the untouched table, and keeps every assertion
below expressible as an exact integer relation. The scale lives in **one** place (`LUT_STR_STEPS`,
`lut9_strength_s()`), so widening it later is a one-line change plus its test.

### The three anchors (all byte-exact, all asserted)

| rung | table | why it matters |
|---:|---|---|
| 0 (0%) | **== the identity table** | "strength 0" is pixel-identical to "no LUT" (the LUT is still *switched on*; that is what the On/Off row is for) |
| 2 (50%) | **== round-half-up midpoint** of identity and card, per component | the verifiable middle state: every component with a gap ≥ 2 lands strictly between the two endpoints, and the ladder 0/25/50/75/100 is monotone per component |
| 4 (100%) | **== the card table, copied byte for byte**, with the card's own serial | navv21 at the default rung writes **exactly navv20's 2924 section bytes** (flags/value/mode/2916 nodes/signature); the copy is a copy, not a 100% blend, so a future change to the blend cannot move the default |

The signature is how the firmware is told a new table arrived (it compares bytes 0..2 and
u16@4/u16@6). A mixed table therefore gets its own serial: `(card_serial & 0x00FFFFFF) | ((0x4D+rung) << 24)`
— four distinct values that never collide with the card's own serial and are stable across boots.

## 3 The row

`LUT strength` = `0% / 25% / 50% / 75% / 100%`, default **100%**.

| card | row | confirm |
|---|---|---|
| `LUTHOOK=1 LUTPROBE=0` | **real** (no `*`) | recompute table → `lut3d_menu_apply()` writes it → rung saved to `a:\NOVAUI.CFG` |
| `LUTHOOK=0` | `*` preview | "Preview only", nothing written |
| `LUTPROBE=1` | `*` preview | "Probe: display only", nothing written (that card must not write a section) |
| no `a:\NOVALUT.BIN` | real | "No card LUT", the row goes back to the rung in force, nothing written |

**Persistence is on the card, never in camera flash.** The rung is a `LUTSTR=` line in
`a:\NOVAUI.CFG` — the file nav_store already owns a share of. `lut_cfg.c` rewrites *only that key*
and copies every other byte verbatim (verified in both directions against the real
`navlib/nav_store.c`), writes once, reads back, and refuses on any doubt. A missing/oversized/damaged
file is never truncated; a refused save leaves the picture alone and says `Strength not saved`.
Deleting the line returns the default 100%. On the next boot `lut3d_init()` reads the rung **only when
a LUT switch asked for this module**, so `LUTHOOK=0 LUTPROBE=0` still opens no card file at all.

## 4 Boundaries that are tested, not promised

* `LUTHOOK=0 LUTPROBE=0` → **the whole flight is navv20's**, byte for byte: framebuffer, log, patch
  words, store audit, card files (`test_navv21_equiv.py`, 108 checks). The only visible difference on
  such a card is the row's own value list (4 → 5 entries), which is why the equivalence is asserted
  as a *page model* comparison on the Looks page (labels, liveness, every other row) rather than a
  framebuffer one.
* the relay (`lut_relay.S`) is **byte-identical to navv20's** — navv21 does not touch the zero-stack
  hook, and the suite re-derives "no push / no `sub sp` / no `bl`" from the linked bytes.
* `lut3d_lite.c` differs from navv19's copy by **one appended function** (`lut3d_unpack`, the inverse
  of `lut3d_pack`, same permutation table) and nothing else; `check_navv21.py` proves it by removing
  the block and comparing the file to navv19's byte for byte.
* the three new modules contain **no literal in the firmware range** `[0x01000000,0x08000000)`
  (`check_navv21.py`); that is the "0 firmware addresses" property of the port.

## 5 What is proven, and with what

| suite | assertions | what it proves |
|---|---:|---|
| `test_navv21_lut9.py` | 129 | `lut9.c` == **the untouched `repo/developer/src/lutc.c`** compiled for armv7 and run in the same unicorn: 5 rungs × 6 tables, sampler on 729 node centres + 300 edge probes, compose, blend, luma, preview, clamping, 8 fuzz batches — 0 diffs, plus an independent Python model of the same formula |
| `test_navv21_str.py` | 44 | the rung → table rule: `rung 4` == the card table byte for byte and keeps its serial, `rung 0` == identity, `1..3` == `pack(nova_lut9_strength(unpack(card)))` computed with **upstream's** code, the 50% midpoint per 6-bit field, the ladder, `unpack(pack(x)) == x` |
| `test_navv21_cfg.py` | 78 | `a:\NOVAUI.CFG` round trip on the real `lut_cfg.c` **and** the real `navlib/nav_store.c`: create/substitute/append, CRLF, case, comment-only, no-trailing-newline, 1 KiB bound, out-of-range, short write, write-that-loses, read error, counters, and "the other owner's keys survive both directions" |
| `test_navv21_strength.py` | 84 | the engine against **real firmware bytes**, with navv20 linked as the reference: at rung 4 the written section is navv20's 0xB78 bytes; rungs 0..4 write the mixed table; relay path writes the rung; set() alone writes nothing; no card / bad rung / off |
| `test_navv21_menu.py` | 68 | the **real payload** in unicorn: the operator's key sequence on the Looks page, the section bytes after the confirm, the `LUTSTR` line on the card, and a reboot from that card showing 75% — plus the LUTHOOK=0 / LUTPROBE=1 / no-card cases |
| `check_navv21.py` | 76 | static properties (symbols, no firmware literal, lut3d_lite diff, relay identity, stack frames, strings, menu wiring, card contract) |
| `test_navv21_equiv.py` | 108 | `LUTHOOK=0 LUTPROBE=0`: navv21 == navv20 (frame, log, patch words, stores, card files), and the Looks page model differs only in the strength row's value list |
| **navv19's 921** | 921 | `check_navv19` (128) + `fixes` (209) + `whitelist` (392) + `evidence` (117) + `equiv` (75), files unchanged, re-run against this BIN |
| **navv20's own** | 230 | `test_navv20_lutlr.py` (157) + `test_navv20_probe.py` (73), unchanged, against this BIN |
| `test_lut3d_pack.py` | 39 | the section writer vs the original NOVA `lut3d.c` (inherited, unchanged) |

## 6 Source map

| file | status | note |
|---|---|---|
| everything except the rows below | navv20, byte-identical | the parent's sources |
| `lut9.c` / `lut9.h` | **new** | `repo/developer/src/lutc.c`, verbatim, plus the 5-rung scale |
| `lut_str.c` / `lut_str.h` | **new** | rung + card table → packed table + serial (uses `lut9.c` + `lut3d_lite.c` only) |
| `lut_cfg.c` / `lut_cfg.h` | **new** | the `LUTSTR=` key in `a:\NOVAUI.CFG` (read-modify-write, read-back verified) |
| `lut3d_lite.c/.h` | +`lut3d_unpack` | the inverse of `lut3d_pack`, same permutation table; nothing else changed |
| `lut_hook.c/.h` | +strength | keeps the PURE card table, `g_lut3d_pack[1]` is the EFFECTIVE one; `lut3d_strength_set()`; boot read of the rung; `lut3d_pack_table()` for the suite |
| `nav_pages_v8.c/.h` | row 2 | five rungs, default 100%, `nav_page_set_lut_live()` — the `*` follows the card config |
| `navanav.c` | row 2 + log | the confirm, the card save, the boot/page sync, `lutstr=/lutstrp=/lutstrsrc=/lutstrset=/lutcfgw=/lutlive=` |
| `build_navv21.sh`, `check_navv21.py`, `mk_cards_navv21.py`, `test_navv21_*.py`, `README.md` | new | this build |
| `_scratch/apply_navv21.py` | helper | the 24 anchored edits that turn a fresh navv20 copy into this source tree; re-running it on a fresh copy reproduces these files byte for byte (that is how a navv20 re-sync is done) |

Baseline inputs: `port/gx9/navv2..navv20`, `novahold`, `novanav`, `hookdraw` and `repo/` are
manifest-gated by the build (hashed before and after; a change in either window refuses to publish).

## 7 Cards

`python mk_cards_navv21.py` builds and verifies two desktop cards; each carries `GX9LDR.BIN`,
`NOVAHOLD.CFG` (all six key masks), `NOVALANG.BIN`, `NOVALUT.BIN`, `NOVAUI.CFG` (`LUTSTR=2` — the card
boots at 50%, which is how "the rung is on the card" is shown without opening the menu) and a
`怎么用.txt`:

* `GX9卡-navv21-LUT` — `REAL=0 LUTHOOK=1 LUTPROBE=0`
* `GX9卡-navv21-LUT探针` — `REAL=0 LUTHOOK=0 LUTPROBE=1`

`NOVALUT.BIN` is a **synthetic test look** (contrast +25%, saturation +30%, neutral kept), not a film
emulation: it exists so the row has a table to mix with and the effect is visible. The card builder
generates it with the project's own `tools/gen_lut_bin.py` packer and validates the CRC the payload
checks.

## 8 Not proven

* **The camera.** No flight. What a real GX9 will show for a 50% table, and whether its own
  signature comparison really reloads on every rung change, is inference from the firmware's compare
  code plus navv13's measured behaviour — **not measured**.
* **Mixed-table colour.** The arithmetic is upstream's and the packing is navv13's, both byte-exact,
  but whether a 50% mix looks "half the look" on the camera's pipeline is a human judgement nobody
  has made yet.
* **Strength on the fixed-image path.** navv20 resets that image to factory; navv21 does not change
  that path, and no strength is applied there (by design — it is the playback preview).
