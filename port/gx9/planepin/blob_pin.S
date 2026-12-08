@ blob_pin.S -- carry the two assembled trampolines inside the payload image.
@ Same pattern as NOVAHOLD's blob.S: the stubs are cut out of a linked object with
@ llvm-objcopy --only-section, so the bytes here are exactly the bytes written to
@ 0x03E9F0C8 / 0x03E9F0E4 at install time (install() then fills the +0x18 literal).

    .section .rodata.planepin,"a",%progbits
    .balign 4

    .global pp_stub_v_blob
pp_stub_v_blob:
    .incbin "out/stubv.bin"
    .global pp_stub_v_blob_end
pp_stub_v_blob_end:

    .global pp_stub_s_blob
pp_stub_s_blob:
    .incbin "out/stubs.bin"
    .global pp_stub_s_blob_end
pp_stub_s_blob_end:

    .section .note.GNU-stack,"",%progbits
