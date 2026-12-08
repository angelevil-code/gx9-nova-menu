# planepin — T147: plane source pin + visibility applier (GX9, module)

Read `reports/t147-visibility-applier.md` first; it carries the byte evidence for every
constant in `planepin.h`. This README is only the operational page.

## What this is

A **module**, not a card payload: whatever links it (NOVAHOLD today) owns the entry, the
card I/O and the `arm()`/`install()` calls. It patches two firmware function entries in
RAM, both only when the original 4 bytes, the continuation, the caller's branch and the
borrowed stub slot all check out:

| hook | site | displaced | continue at | what it does |
|---|---|---|---|---|
| visibility | `0x0407F9AA` | `push {r4,lr}` + `sub sp,#0x138` | `0x0407F9AE` | forces the three overlay-layer modes `v[4..6]` to 0 and, if the firmware produced `v[7]==0`, restores the UI-plane mode from the firmware's own per-output table |
| plane source | `0x0405F850` | `push.w {r4-r11,lr}` | `0x0405F854` | rewrites the caller's descriptor field `[8]` to the frozen front buffer, so the setter writes *that* address into the plane-table record |

Nothing is touched until `planepin_arm(front, flags)` accepts `front` as one of the two
measured scan-out buffers; before that both hooks are pure pass-through (`fail-open`).
Every refusal path writes **not one byte**.

## Build / test

```bash
sh port/gx9/planepin/build_planepin.sh             # ~2 s; 2,256 B image, two 28 B stubs
python port/gx9/planepin/test_planepin_unicorn.py  # 101 assertions, ~0.6 s
```

Both gates are deterministic: two consecutive builds produce the same
`out/planepin.bin` sha256 (`58f12caeb9a5cc17…`), `out/stubv.bin` (`9d767f442be66c0d…`)
and `out/stubs.bin` (`83e65e814e646ad5…`).

## Stub placement (the integration constraint)

```
0x03E9F098 + 48   NOVAHOLD swap stub          (ends 0x03E9F0C8)
0x03E9F0C8 + 28   .stubv — this module        (ends 0x03E9F0E4)
0x03E9F0E4 + 28   .stubs — this module        (ends 0x03E9F100)
                  = 104 B = the whole padding, no overlap
```

NOVAHOLD's `install()` requires those 104 B to read all `0xFF` (`novahold.c:572-574`) and
its self-heal only recognises **its own** 48 B. So:

1. install NOVAHOLD first, then this module;
2. on release, `planepin_disarm(); planepin_uninstall();` **before** NOVAHOLD unbooks —
   `uninstall()` restores both entries and fills the 56 B back to `0xFF`;
3. `install()` self-heals its own leftovers (`PP_CLEANED`) but nothing can clean them for a
   flight that never runs this module, which is why NOVAHOLD's 104 B check should be
   widened to "`0xFF` **or** one of the three known stub shapes" (report §7, plan B).

The stubs are assembled **at their final addresses** (absolute `b.w`), so a blob built for
`0x03E9F0C8` is refused anywhere else — `install()` re-derives both continuations from the
blob and checks the replay bytes against the displaced firmware instructions.

## Files

| file | role |
|---|---|
| `planepin.h` | constants + their byte evidence, state word indices, refusal codes |
| `planepin.c` | hook bodies, `arm`/`disarm`/`latch`, `install`/`uninstall`, B.W codec |
| `stub_pin.S` | the two 28 B near trampolines (replay + `b.w` + one literal at `+0x18`) |
| `stub_pin.ld` | pins `.stubv` / `.stubs` at `0x03E9F0C8` / `0x03E9F0E4` |
| `blob_pin.S` | embeds the assembled stubs into the module image |
| `planepin.ld` | module link at `0x00A13000`, no `.got` |
| `build_planepin.sh` | build + artefact self-checks |
| `test_planepin_unicorn.py` | 101 assertions over the real module + real firmware bytes |

## What this does NOT do

It does not stop a third party from **writing pixels into** the frozen buffer. It only
keeps the scan-out address (pin) and the overlay layers (applier) from fighting us.
Identifying the writer needs the read-only instrumented flight described in report §5.1.
