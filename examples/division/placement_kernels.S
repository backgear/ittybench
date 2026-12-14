/* Emit identical instruction bytes in flash and SRAM. Arguments: n, d, repeats. */
.syntax unified
.thumb
.macro kernel prefix, section, kind
.section \section,"ax",%progbits
.p2align 2
.global \prefix\()_\kind
.type \prefix\()_\kind,%function
.thumb_func
\prefix\()_\kind:
    movs r3, #0
1:
    cmp r2, #0
    bne.n 2f
    mov r0, r3
    bx lr
2:
.ifc \kind,divide
    udiv r3, r0, r1
.endif
.ifc \kind,alu16
    .rept 32
    adds r3, #1
    .endr
.endif
.ifc \kind,alu32
    .rept 32
    add.w r3, r3, #1
    .endr
.endif
.ifc \kind,branch
    .rept 16
    b.n 9f
    nop
9:
    adds r3, #1
    .endr
.endif
.ifc \kind,literal
    .rept 32
    ldr r3, 3f
    .endr
.endif
    subs r2, #1
    b.n 1b
.size \prefix\()_\kind, .-\prefix\()_\kind
.ifc \kind,literal
.p2align 2
3:
    .word 0x13579bdf
.endif
.endm

.macro kernels prefix, section
kernel \prefix, \section, divide
kernel \prefix, \section, alu16
kernel \prefix, \section, alu32
kernel \prefix, \section, branch
kernel \prefix, \section, literal
.endm

kernels place_flash, .text.place_flash
kernels place_ram, .RamFunc.place_ram
