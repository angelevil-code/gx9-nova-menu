@ blobv.S -- embed the visibility trampoline (out/stubv.bin) into the payload's read-only data.
@ The blob is produced by linking stubv.S at its final address (osd_stub.ld) and extracting .stubv,
@ so it is position-dependent on purpose: the replay tail's B.W and the literal slot are fixed.
    .section .rodata.stubv,"a",%progbits
    .balign 4
    .global stubv_blob
stubv_blob:
    .incbin "out/stubv.bin"
    .global stubv_blob_end
stubv_blob_end:

    .section .note.GNU-stack,"",%progbits
