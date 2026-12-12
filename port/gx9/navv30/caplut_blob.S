@ caplut_blob.S -- navv30: embed the three assembled CAPLUT stubs in the payload's read-only data.
@
@ The blobs themselves are produced by `llvm-objcopy -O binary --only-section=.caplut[a|b|c]` from
@ caplut_stub.o, so they are pure data here.  caplut.c copies the right one into
@ 0x03E9F120/0x03E9F160/0x03E9F1A0 and fills its literal words in after the copy (see caplut.h).

    .section .rodata.caplut,"a",%progbits
    .balign 4

    .global caplut_blob_a
caplut_blob_a:
    .incbin "out/capluta.bin"
    .global caplut_blob_a_end
caplut_blob_a_end:

    .balign 4
    .global caplut_blob_b
caplut_blob_b:
    .incbin "out/caplutb.bin"
    .global caplut_blob_b_end
caplut_blob_b_end:

    .balign 4
    .global caplut_blob_c
caplut_blob_c:
    .incbin "out/caplutc.bin"
    .global caplut_blob_c_end
caplut_blob_c_end:

    .section .note.GNU-stack,"",%progbits
