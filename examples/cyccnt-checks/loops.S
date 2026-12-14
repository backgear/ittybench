/* Matching flash/SRAM instruction bytes; no callee-saved registers are touched. */
.syntax unified
.thumb
.macro kernels prefix, section
.section \section,"ax",%progbits
.p2align 2
.global \prefix\()_empty
.type \prefix\()_empty,%function
.thumb_func
\prefix\()_empty:
    movs r0, #0
    bx lr
.size \prefix\()_empty, .-\prefix\()_empty

.p2align 2
.global \prefix\()_alu
.type \prefix\()_alu,%function
.thumb_func
\prefix\()_alu:
    movs r0, #0
    .rept 128
    adds r0, #1
    .endr
    bx lr
.size \prefix\()_alu, .-\prefix\()_alu

.p2align 2
.global \prefix\()_branch
.type \prefix\()_branch,%function
.thumb_func
\prefix\()_branch:
    movs r0, #0
    movs r1, #32
1:
    adds r0, #1
    b.n 2f
    nop
2:
    subs r1, #1
    bne.n 1b
    bx lr
.size \prefix\()_branch, .-\prefix\()_branch

.p2align 2
.global \prefix\()_store
.type \prefix\()_store,%function
.thumb_func
\prefix\()_store:
    ldr r2, =check_scratch
    movs r1, #90
    .rept 128
    str r1, [r2]
    .endr
    dsb sy
    ldr r0, [r2]
    bx lr
.size \prefix\()_store, .-\prefix\()_store
.ltorg
.endm

kernels check_flash, .text.check_flash
kernels check_ram, .RamFunc.check_ram
