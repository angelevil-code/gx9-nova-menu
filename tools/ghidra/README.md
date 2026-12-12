# tools/ghidra — NOVA-GX9 headless decompilation environment

Self-contained Ghidra + JDK used to decompile the two firmware program images
into per-function C and a JSON function index. Nothing here touches `repo/`,
`kit/`, `port/` or the decrypted images; everything this writes lands in
`out/ghidra/`.

## What is installed

| 件 | 版本 | 路径 |
|---|---|---|
| JDK | Microsoft OpenJDK **21.0.13.1** LTS | `jdk/` |
| Ghidra | **12.1.4** PUBLIC (build 2026-Sep-21) | `ghidra_12.1.4_PUBLIC/` |
| 导出脚本 | `NovaSeedEntries.java`、`NovaExportDecomp.java` | `scripts/` |

Ghidra 11.x could not be downloaded (see `reports/ghidra.md` §1); the 12.1.4 tree
used here is the official PUBLIC distribution already present on this machine.
`ghidra_12.1.4_PUBLIC/support/launch.properties` was edited so
`JAVA_HOME_OVERRIDE` points at `tools/ghidra/jdk` (it originally pointed into the
app that shipped the copy), which makes the folder relocatable.

## Use

```sh
. tools/ghidra/env.sh

# GX80 V1.3, base 0x20000, ARM boot stub + Thumb entry
tools/ghidra/import.sh gx80 out/gx80_dec/03_program.bin \
    0x20000 0x20000 0x20088 T:0x20090

# GX9 V1.5, base 0x04000000
tools/ghidra/import.sh gx9 out/gx9_dec/03_program.bin \
    0x04000000 0x04000000 0x0400008c T:0x04000094
```

`import.sh <image> <bin> <base> [entry...]`:

* imports the raw `.bin` with `BinaryLoader` at `<base>`, processor `ARM:LE:32:v7`;
* `-preScript NovaSeedEntries.java` seeds the vector/reset address, the ARM stub
  and the Thumb entry (`T:` prefix forces Thumb decode for that address);
* runs the normal ARM/Thumb auto-analysis (`-analysisTimeoutPerFile 7200`);
* `-postScript NovaExportDecomp.java` writes the export.

Everything is written to `out/ghidra/<image>/`:

| 文件 | 内容 |
|---|---|
| `<addr>.c` | one decompiled C file per function |
| `functions.json` | index: addr, name, size, callers, callees, externals, strings, decompiled/warnings/external/thunk |
| `functions.tsv` | same index, tab separated (grep/awk friendly) |
| `edges.tsv` | call graph `caller_addr ⇥ callee_addr` |
| `summary.json` | counts + decompile seconds |
| `ghidra.log`, `script.log` | full headless log |

Ghidra project files go to `out/ghidra/_proj/<image>/` (one project per image so
two imports can run concurrently). Delete it to force a clean re-analysis.

## Knobs

| 变量 | 默认 | 说明 |
|---|---|---|
| `NOVA_GHIDRA_MAXMEM` | `6G` | JVM heap (`GHIDRA_HEADLESS_MAXMEM`) |
| `NOVA_MAXCPU` | `8` | `-max-cpu` |
| `NOVA_DECOMP_TIMEOUT` | `45` | per-function decompiler timeout, seconds |
| `NOVA_PROC` | `ARM:LE:32:v7` | Ghidra language id |
| `NOVA_JAVA_HOME` / `NOVA_GHIDRA_HOME` | auto | override install paths |

## Caveats

* A raw flat image has no symbol/relocation info: literal pools are not marked as
  data, so some decompiled functions show `DAT_xxxxxxxx` / `UNRECOVERED_JUMPTABLE`.
  That is a property of the input, not of the toolchain.
* Auto-generated names (`FUN_…`, `DAT_…`) are provisional.
* Function boundaries in data-heavy regions can be wrong; use `functions.json`
  `size`/`callers` to judge.
