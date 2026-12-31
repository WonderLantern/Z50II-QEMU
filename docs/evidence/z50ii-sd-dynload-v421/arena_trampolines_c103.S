/*
 * Nikon Z50II C1.03 - W2-C2 R3 Clean-Room NOR Trampolines (21 Sites)
 * Target base: CleanRoom ONLY (0/21 conflict with CleanRoom-v4.1.4 / v4.2.0 / v4.2.0-FXCore).
 * Linked into FXCore code cave at 0x408F0000 (separate from loader @ 0x408D4000 and WL @ 0x40900000).
 *
 * sd_dynload_state_t @ 0x0A16580000 (inside FXCORE_RAM_EXT_VA, zeroed by early_boot_remap):
 *   +0x0C (12): uint32_t state_flags  (atomic stlr/ldar: bit0=arena_active, bit1=dyn_af_enabled)
 *   +0x18 (24): uint64_t arena_s1_va
 *   +0x20 (32): uint64_t arena_s2_va
 *   +0x28 (40): uint64_t dyn_stub_va
 *
 * Strict invariants:
 *   - Zero FP/SIMD, zero LL/SC, zero x18/w18, zero ROM cache calls, zero ic iallu.
 *   - Atomic acquire read (ldar) of unified 32-bit state_flags paired with stlr publisher.
 *   - #2 (0x4038934C) and #3 (0x40384490) restore x16/x17/SP and preserve NZCV on BOTH
 *     inactive and active paths (PC-relative b to 0x40941D50 / 0x408F0800 within +-128 MiB).
 */

.text
.set STATE_LO16,  0x0000
.set STATE_MID16, 0x1658
.set STATE_HI16,  0x000A

.set OFF_STATE_FLAGS,    12
.set OFF_ARENA_S1_VA,    24
.set OFF_ARENA_S2_VA,    32
.set OFF_DYN_STUB_VA,    40

.macro LOAD_STATE xreg
    movz \xreg, #STATE_LO16
    movk \xreg, #STATE_MID16, lsl #16
    movk \xreg, #STATE_HI16, lsl #32
.endm

.macro LOAD_STATE_FLAGS_PTR xreg
    movz \xreg, #(STATE_LO16 + OFF_STATE_FLAGS)
    movk \xreg, #STATE_MID16, lsl #16
    movk \xreg, #STATE_HI16, lsl #32
.endm

.macro LOAD_ABS32 xreg, addr
    movz \xreg, #(\addr & 0xFFFF)
    movk \xreg, #((\addr >> 16) & 0xFFFF), lsl #16
.endm

/* Class C (10 sites): single-point mask immediate gate (bit0=arena_active, ldar + tbnz) */
.macro MASK_SP_TRAMP name, wreg, xreg, val_off, val_on, ret_sym
.balign 4
.global \name
.type \name, %function
\name:
    LOAD_STATE_FLAGS_PTR \xreg
    ldar \wreg, [\xreg]
    tbnz \wreg, #0, 1f
    movz \wreg, #\val_off
    b    \ret_sym
1:
    movz \wreg, #\val_on
    b    \ret_sym
.size \name, .-\name
.endm

/* Class C (2 sites): merged SP+DYN mask gate (single atomic ldar of bit0 & bit1) */
.macro MASK_SP_DYN_TRAMP name, wreg, xreg, val_off, val_sp, val_dyn, ret_sym
.balign 4
.global \name
.type \name, %function
\name:
    LOAD_STATE_FLAGS_PTR \xreg
    ldar \wreg, [\xreg]
    tbnz \wreg, #1, 2f
    tbnz \wreg, #0, 1f
    movz \wreg, #\val_off
    b    \ret_sym
1:
    movz \wreg, #\val_sp
    b    \ret_sym
2:
    movz \wreg, #\val_dyn
    b    \ret_sym
.size \name, .-\name
.endm

/* Class C (3 sites): dynamic-only mask gate (bit1=dyn_af_enabled, ldar + tbnz) */
.macro MASK_DYN_TRAMP name, wreg, xreg, val_off, val_dyn, ret_sym
.balign 4
.global \name
.type \name, %function
\name:
    LOAD_STATE_FLAGS_PTR \xreg
    ldar \wreg, [\xreg]
    tbnz \wreg, #1, 1f
    movz \wreg, #\val_off
    b    \ret_sym
1:
    movz \wreg, #\val_dyn
    b    \ret_sym
.size \name, .-\name
.endm

/* =========================================================================
 * Class A: Control-flow Entry Hooks (3 sites)
 * ========================================================================= */

/* #1: 0x40E0074C  orig: bl 0x40E256E8  (MUST set x30 = 0x40E00750 on both paths!) */
.balign 4
.global tramp_01_s1_producer
.type tramp_01_s1_producer, %function
tramp_01_s1_producer:
    LOAD_STATE x16
    add  x17, x16, #OFF_STATE_FLAGS
    ldar w17, [x17]
    tbz  w17, #0, 1f
    ldr  x16, [x16, #OFF_ARENA_S1_VA]
    cbz  x16, 1f
    LOAD_ABS32 x30, 0x40E00750
    br   x16
1:
    LOAD_ABS32 x30, 0x40E00750
    LOAD_ABS32 x16, 0x40E256E8
    br   x16
.size tramp_01_s1_producer, .-tramp_01_s1_producer

/* #2: 0x4038934C  orig: cmp w8, #0x13
 * Mid-function: preserves x16/x17/SP/NZCV on BOTH active (b arena_s2_fixed) and inactive paths! */
.balign 4
.global tramp_02_s2_dualbox_e
.type tramp_02_s2_dualbox_e, %function
tramp_02_s2_dualbox_e:
    stp  x16, x17, [sp, #-16]!
    LOAD_STATE x16
    add  x17, x16, #OFF_STATE_FLAGS
    ldar w17, [x17]
    tbz  w17, #0, 1f
    ldr  x17, [x16, #OFF_ARENA_S2_VA]
    cbz  x17, 1f
    ldp  x16, x17, [sp], #16
    b    arena_s2_fixed
1:
    ldp  x16, x17, [sp], #16
    cmp  w8, #0x13
    b    rom_ret_02
.size tramp_02_s2_dualbox_e, .-tramp_02_s2_dualbox_e

/* #3: 0x40384490  orig: ldr w8, [x20, #4]
 * Mid-function: preserves x16/x17/SP/NZCV on BOTH active (b dyn_stub_entry) and inactive paths! */
.balign 4
.global tramp_03_dyn_display_hook
.type tramp_03_dyn_display_hook, %function
tramp_03_dyn_display_hook:
    stp  x16, x17, [sp, #-16]!
    LOAD_STATE x16
    add  x17, x16, #OFF_STATE_FLAGS
    ldar w17, [x17]
    tbz  w17, #1, 1f
    ldr  x17, [x16, #OFF_DYN_STUB_VA]
    cbz  x17, 1f
    ldp  x16, x17, [sp], #16
    b    dyn_stub_entry
1:
    ldp  x16, x17, [sp], #16
    ldr  w8, [x20, #4]
    b    rom_ret_03
.size tramp_03_dyn_display_hook, .-tramp_03_dyn_display_hook

/* =========================================================================
 * Class B: Conditional & Naturalize Gates (2 sites)
 * ========================================================================= */

/* #4: 0x40E2B114  orig: mov w8, #1  (w8 overwritten; ldar+tbnz preserves NZCV) */
.balign 4
.global tramp_04_naturalize
.type tramp_04_naturalize, %function
tramp_04_naturalize:
    LOAD_STATE_FLAGS_PTR x8
    ldar w8, [x8]
    tbnz w8, #0, 1f
    movz w8, #1
    b    rom_ret_04_off
1:
    b    rom_ret_04_on
.size tramp_04_naturalize, .-tramp_04_naturalize

/* #5: 0x40EF7D8C  orig: b.hi 0x40EF7DB0  (MUST preserve NZCV on inactive path!) */
.balign 4
.global tramp_05_cond_branch
.type tramp_05_cond_branch, %function
tramp_05_cond_branch:
    stp  x16, x17, [sp, #-16]!
    LOAD_STATE_FLAGS_PTR x16
    ldar w17, [x16]
    tbnz w17, #0, 1f
    ldp  x16, x17, [sp], #16
    b.hi 2f
    b    rom_ret_05_fall
2:
    b    rom_ret_05_taken
1:
    ldp  x16, x17, [sp], #16
    b    rom_ret_05_taken
.size tramp_05_cond_branch, .-tramp_05_cond_branch

/* =========================================================================
 * Class C: Mask & Flag Immediate Gates (16 unique NOR sites)
 * ========================================================================= */

MASK_SP_TRAMP     tramp_06_logical_imm, w9,  x9,  0x3FF8, 0x3FFE, rom_ret_06
MASK_SP_TRAMP     tramp_07_mask_1,      w10, x10, 0x3878, 0x387E, rom_ret_07
MASK_SP_TRAMP     tramp_08_mask_2,      w13, x13, 0x3878, 0x387E, rom_ret_08
MASK_SP_TRAMP     tramp_09_mask_3,      w10, x10, 0x3018, 0x301E, rom_ret_09
MASK_SP_TRAMP     tramp_10_mask_4,      w10, x10, 0x3018, 0x301E, rom_ret_10
MASK_SP_DYN_TRAMP tramp_11_mask_5_d5,   w11, x11, 0x3058, 0x305A, 0x305E, rom_ret_11
MASK_SP_DYN_TRAMP tramp_12_mask_6_d4,   w9,  x9,  0x3058, 0x305A, 0x305E, rom_ret_12
MASK_SP_TRAMP     tramp_13_mask_7,      w10, x10, 0x3878, 0x387E, rom_ret_13
MASK_SP_TRAMP     tramp_14_mask_8,      w10, x10, 0x3858, 0x385E, rom_ret_14
MASK_SP_TRAMP     tramp_15_mask_9,      w11, x11, 0x3838, 0x383E, rom_ret_15
MASK_SP_TRAMP     tramp_16_mask_10,     w10, x10, 0x3018, 0x301E, rom_ret_16
MASK_SP_TRAMP     tramp_17_mask_11,     w9,  x9,  0x3878, 0x387E, rom_ret_17
MASK_DYN_TRAMP    tramp_18_d1,          w1,  x1,  0x387A, 0x387E, rom_ret_18
MASK_DYN_TRAMP    tramp_19_d2,          w9,  x9,  0x385A, 0x385E, rom_ret_19
MASK_DYN_TRAMP    tramp_20_d3,          w9,  x9,  0x301A, 0x301E, rom_ret_20

/* #21: 0x40EF7D58  orig: and w10, w3, #2  (w10 dead output; w3 preserved) */
.balign 4
.global tramp_21_d6
.type tramp_21_d6, %function
tramp_21_d6:
    LOAD_STATE_FLAGS_PTR x10
    ldar w10, [x10]
    tbnz w10, #1, 1f
    and  w10, w3, #2
    b    rom_ret_21
1:
    and  w10, w3, #6
    b    rom_ret_21
.size tramp_21_d6, .-tramp_21_d6

/* =========================================================================
 * Clean-Room dyn_stub_va entry (published to state->dyn_stub_va = 0x408F0800)
 * Minimal safe baseline implementation: executes original instruction & returns.
 * ========================================================================= */
.section .text.dyn_stub, "ax"
.balign 4
.global dyn_stub_entry
.type dyn_stub_entry, %function
dyn_stub_entry:
    ldr  w8, [x20, #4]
    b    rom_ret_03
.size dyn_stub_entry, .-dyn_stub_entry
