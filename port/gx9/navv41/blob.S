@ blob.S -- embed the two assembled near-stub blobs into the payload's read-only data.
@ The blobs themselves are produced by `llvm-objcopy -O binary --only-section=.stubw|.stubm`
@ from stub.o (no relocations, see the build log), so they are pure data here.

    .section .rodata.stub,"a",%progbits
    .balign 4
    .global stub_h_blob
stub_h_blob:
    .incbin "out/stubh.bin"
    .global stub_h_blob_end
stub_h_blob_end:

    .section .note.GNU-stack,"",%progbits
