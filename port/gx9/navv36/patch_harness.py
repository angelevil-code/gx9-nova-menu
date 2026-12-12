p = 'navv36_harness.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# ---- the kernel-object model the navv36 TCB check needs -------------------------------------
d = rep1(d, '''ACRE_TSK = 0x03FC2820           # gx9.h / repo/developer/src/fw.c:609''',
         '''ACRE_TSK = 0x03FC2820           # gx9.h / repo/developer/src/fw.c:609
# navv36: the kernel task table and the TCB layout the payload VERIFIES its own task against
# (firmware image out/gx9_dec/03_program.bin, base 0x03E80000: the pointer word at 0x03FC28E8 is
# 0x062107F4 on the camera, the TCB initialiser 0x03FC2A24 writes 'THRD' at +0, the entry at +0xD8
# and the priority at +0xDC).  Unicorn has no kernel, so this file answers for it -- and it can
# answer THREE ways: a real TCB (acre_ret>0 with plant_tcb=True), an id that the table does not know
# (plant_tcb=False -- the 2026-12-12 case) and a refusal (acre_ret<=0).
TASK_TBL_PTR = 0x03FC28E8       # the payload reads the table pointer from here
FAKE_TBL = 0x061F0000           # ^ this harness plants it here (mapped below)
FAKE_TCB = 0x061F2000
TCB_STRIDE = 0x144
TCB_MAGIC = 0x54485244          # 'THRD'
TCB_OFF_FN = 0xD8
TCB_OFF_PRI = 0xDC''', "kernel constants")

d = rep1(d, '''    def __init__(self, payload, cfg, acre_ret=7, lut_slots=True, ui_task=True, **kw):
        self.acre_ret = acre_ret''',
         '''    def __init__(self, payload, cfg, acre_ret=7, lut_slots=True, ui_task=True,
                 plant_tcb=True, **kw):
        self.acre_ret = acre_ret
        self.plant_tcb = plant_tcb''', "init signature")

# map + plant the table after the base machine is up
d = rep1(d, '''        uc = self.uc
        if lut_slots:''',
         '''        uc = self.uc
        for base in (FAKE_TBL, FAKE_TCB):
            try:
                uc.mem_map(base, 0x2000)
                uc.mem_write(base, bytes(0x2000))
            except Exception:                                  # noqa: BLE001 -- already mapped
                pass
        uc.mem_write(TASK_TBL_PTR, struct.pack("<I", FAKE_TBL))
        if lut_slots:''', "map table")

# the mock: record the T_CTSK, answer with acre_ret, and (optionally) build the TCB
d = rep1(d, '''            self.acre.append({"pk": pk, "words": words})
            uc.reg_write(UC_ARM_REG_R0, self.acre_ret & 0xFFFFFFFF)''',
         '''            self.acre.append({"pk": pk, "words": words})
            if self.acre_ret > 0 and self.plant_tcb and len(words) == 6:
                tid = self.acre_ret
                tcb = FAKE_TCB + (tid - 1) * TCB_STRIDE
                table = struct.unpack("<I", bytes(uc.mem_read(TASK_TBL_PTR, 4)))[0]
                uc.mem_write(table + (tid - 1) * 4, struct.pack("<I", tcb))
                uc.mem_write(tcb, struct.pack("<I", TCB_MAGIC))
                uc.mem_write(tcb + TCB_OFF_FN, struct.pack("<I", words[2]))     # task entry
                uc.mem_write(tcb + TCB_OFF_PRI, struct.pack("<I", words[3]))    # itskpri
            uc.reg_write(UC_ARM_REG_R0, self.acre_ret & 0xFFFFFFFF)''', "mock tcb")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok harness")
