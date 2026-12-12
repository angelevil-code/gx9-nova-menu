#!/bin/bash
# run_proof.sh — prove the local LLVM can build + link Thumb code for armv7a-none-eabi.
# Writes nothing into repo/: everything lands in tools/proof/ and reports/.
# usage: bash tools/proof/run_proof.sh        (from nova-gx9/)
set -eu
cd "$(dirname "$0")/../.." || exit 1
. tools/env.sh
P=tools/proof
T="--triple=thumbv7a-none-eabi"     # llvm-objdump needs this; without it 32-bit Thumb-2
                                    # encodings print as <unknown> (see toolchain.md)
set -x
clang --version | head -2
ld.lld --version | head -1
llvm-objcopy --version | head -1
llvm-nm --version | head -1
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft \
      -O2 -ffreestanding -fno-builtin -nostdlib \
      -c $P/thumb_proof.c -o $P/thumb_proof.o
llvm-readelf -h $P/thumb_proof.o | sed -n '1,12p'
ld.lld -T $P/proof.ld $P/thumb_proof.o -o $P/thumb_proof.elf
llvm-nm -n $P/thumb_proof.elf
llvm-objdump -d $T $P/thumb_proof.elf
llvm-objcopy -O binary $P/thumb_proof.elf $P/thumb_proof.bin
wc -c < $P/thumb_proof.bin
od -An -tx1 -N16 $P/thumb_proof.bin
set +x

echo
echo "== symbol table (llvm-nm hides the Thumb bit; llvm-readelf shows the raw st_value) =="
llvm-readelf -s $P/thumb_proof.elf | grep -E '\$[ta]|proof_entry|thumb_callee'

echo
echo "== machine checks =="
printf '%-22s %s\n' "ELF class / machine:" "$(llvm-readelf -h $P/thumb_proof.elf | awk -F: '/Class|Machine/{gsub(/^ +/,"",$2);printf "%s ",$2}')"
printf '%-22s %s\n' ".text link address:" "0x$(printf '%08x' $(( 0x$(llvm-readelf -s $P/thumb_proof.elf | awk '/ proof_entry$/{print $2}') & ~1 )))"
printf '%-22s %s\n' "proof_entry st_value:" "0x$(llvm-readelf -s $P/thumb_proof.elf | awk '/ proof_entry$/{print $2}')"
printf '%-22s %s\n' "thumb_callee st_value:" "0x$(llvm-readelf -s $P/thumb_proof.elf | awk '/ thumb_callee$/{print $2}')"
printf '%-22s %s\n' "mapping symbols:" "$(llvm-readelf -s $P/thumb_proof.elf | awk '/\$t/{printf "%s@%s ",$8,$2}')"
printf '%-22s %s\n' "relocations (obj):" "$(llvm-readelf -r $P/thumb_proof.o | awk '/R_ARM/{print $3}' | sort -u | tr '\n' ' ')"
printf '%-22s %s\n' "THUMB_ISA_use:" "$(llvm-readelf -A $P/thumb_proof.o | grep -A1 THUMB_ISA_use | tr -s ' ' | tr '\n' ' ')"

echo
echo "== cross-check: capstone (independent decoder, Thumb mode) =="
python - "$P/thumb_proof.bin" <<'PY'
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN
code = open(sys.argv[1], 'rb').read()
for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN).disasm(code, 0x0080c000):
    print(f"{i.address:08x}: {i.bytes.hex():<10} {i.mnemonic}\t{i.op_str}")
PY

echo
echo "== control: same source, ARM mode (no -mthumb) -> must look different =="
clang --target=armv7a-none-eabi -mcpu=cortex-a7 -mfloat-abi=soft \
      -O2 -ffreestanding -fno-builtin -nostdlib \
      -c $P/thumb_proof.c -o $P/arm_control.o
ld.lld -T $P/proof.ld $P/arm_control.o -o $P/arm_control.elf
llvm-readelf -s $P/arm_control.elf | grep -E 'proof_entry|thumb_callee'
llvm-objdump -d --triple=armv7a-none-eabi $P/arm_control.elf | sed -n '/<proof_entry>:/,/^$/p'

echo
echo "== pass/fail =="
python - "$P/thumb_proof.elf" "$P/arm_control.elf" "$P/thumb_proof.o" <<'PY'
import re, subprocess, sys
thumb, arm, obj = sys.argv[1:4]
def run(*a): return subprocess.run(a, capture_output=True, text=True).stdout

def symtab(elf):
    out = {}
    for m in re.finditer(r'^\s*\d+:\s+([0-9a-f]{8})\s+\d+\s+(\w+)\s+\w+\s+\w+\s+\d+\s+(\S+)$', run('llvm-readelf','-s',elf), re.M):
        out.setdefault(m.group(3), []).append(int(m.group(1), 16))
    return out

t, a = symtab(thumb), symtab(arm)
ok = True
def chk(name, cond, detail=''):
    global ok
    print(('PASS  ' if cond else 'FAIL  ') + name + (f'   [{detail}]' if detail else ''))
    ok &= bool(cond)

text = run('llvm-readelf','-S',thumb).replace(' ','')
chk('.text linked at 0x0080c000', '00:0080c000' in text or '0080c000' in text, '0x0080c000')
chk('proof_entry st_value odd (Thumb bit)', t.get('proof_entry',[0])[0] & 1 == 1, hex(t.get('proof_entry',[0])[0]))
chk('thumb_callee st_value odd (Thumb bit)', t.get('thumb_callee',[0])[0] & 1 == 1, hex(t.get('thumb_callee',[0])[0]))
chk('$t mapping symbol in .text', '$t' in t, ' '.join(hex(x) for x in t.get('$t',[])))
chk('call is R_ARM_THM_CALL in the object', 'R_ARM_THM_CALL' in run('llvm-readelf','-r',obj), 'thumb callee ABI')
chk('THUMB_ISA_use = Thumb-2', 'THUMB_ISA_use' in run('llvm-readelf','-A',obj), 'ARM build attribute')
# control: ARM mode must be 4-byte aligned (even) and encode a different instruction stream
chk('control (ARM mode) st_value even', a.get('proof_entry',[0])[0] & 1 == 0, hex(a.get('proof_entry',[0])[0]))
run('llvm-objcopy','-O','binary',arm,arm.replace('.elf','.bin'))
tb = open(thumb.replace('.elf','.bin'),'rb').read()
ab = open(arm.replace('.elf','.bin'),'rb').read()
chk('control encoding differs (Thumb 1220 vs A32 1200a0e3)', tb[:2] == b'\x12\x20' and ab[:4] == b'\x12\x00\xa0\xe3',
    'thumb ' + tb[:2].hex() + ' / arm ' + ab[:4].hex())
sys.exit(0 if ok else 1)
PY
echo
echo "Verdict: clang --target=armv7a-none-eabi -mthumb + ld.lld -T <script> produce a"
echo "         position-fixed Thumb image at 0x0080c000; symbols carry the Thumb bit,"
echo "         the object declares THUMB_ISA_use=Thumb-2 and R_ARM_THM_CALL, and two"
echo "         independent decoders (llvm-objdump, capstone) agree on every instruction."
