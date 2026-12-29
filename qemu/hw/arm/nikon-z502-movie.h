/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_MOVIE_H
#define HW_ARM_NIKON_Z502_MOVIE_H

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "hw/irq.h"

/* C1.03 40c77fc4..40c77fe0 registers 40c77fe4 on INTID 0x136.
 * The native ISR owns +0x24 W1C. The combined ISP reports a frame
 * boundary only after it has committed the configured Y and UV output. */
enum { Z502_VPIPE_INTID = 0x136, Z502_VPIPE_FRAME = 1 };

/* The channel table at 4164bf68 maps channel 13 to 15083384.
 * The 40c2b888 ISR acknowledges this channel at 15080048. */
#define Z502_MOVIE_OUTPUT_BOUNDARY (UINT32_C(1) << 13)

/* Synchronous statistics DMA may leave raw bit 5 (0x20) latched in +0x214
 * while +0x20c masks it off from the ISR. Forced stop treats masked
 * statistics status as quiescent without clearing it or fabricating an ACK. */
static inline bool z502_statistics_quiescent(uint32_t pending, uint32_t mask,
                                             bool movie_lut_model)
{
    return !(pending & (movie_lut_model ? mask : UINT32_MAX));
}

/* C1.03 0x40c27894..0x40c278b4 packs 0x15420104 as ((cfg[0] & 0x7f) << 8) | 2.
 * Z50II 1080p liveview sets cfg[0]=0x02 (0x202); 4K recording sets 0x0a
 * (0xa02). Gated behind z502-movie-lut-model so default/still/C15/FX stay
 * identical to upstream admission rules. */
static inline bool z502_video_supplier_ready(uint32_t value,
                                             bool movie_lut_model)
{
    return value == 0x2 || value == 0x200 || value == 0x202 ||
           (movie_lut_model && value == 0xa02);
}

/* The primary ISR at 40c1fd64 reads +0x204. Bit 6 reaches the
 * 4220005 frame-end callback via 40caed88 and 410800b0. Its receipt
 * fences source reconfiguration independently of C0 output buffers. */
static inline void z502_movie_input_end(qemu_irq vpipe_irq, uint32_t active,
                                       uint32_t stopping, uint32_t mask,
                                       uint32_t *pending, uint64_t *events)
{
    const uint32_t frame_end = 1U << 6;

    if (vpipe_irq && (active & 2) && !(stopping & 2) &&
        (mask & frame_end) && !(*pending & frame_end)) {
        *pending |= frame_end;
        (*events)++;
    }
}

static inline void z502_vpipe_irq_update(qemu_irq irq, uint32_t pending,
                                        uint32_t mask)
{
    if (irq) {
        qemu_set_irq(irq, (pending & mask) != 0);
    }
}

static inline void z502_vpipe_frame(qemu_irq irq, uint32_t *pending,
                                   uint32_t mask, uint64_t *events)
{
    if (irq && !(*pending & Z502_VPIPE_FRAME)) {
        *pending |= Z502_VPIPE_FRAME;
        (*events)++;
        z502_vpipe_irq_update(irq, *pending, mask);
    }
}

/* Called on unpacked planar Main10 only. A flat or repeated tail can also
 * occur naturally, so keep content evidence separate from register bounds. */
static inline unsigned z502_equal_tail(const uint8_t *plane, unsigned rows,
                                       unsigned stride)
{
    unsigned n = 0;
    while (n + 1 < rows) {
        const uint8_t *p = plane + (size_t)(rows - n - 1) * stride;
        if (memcmp(p, p - stride, stride)) {
            break;
        }
        n++;
    }
    return n;
}

static inline void z502_movie_snapshot(const uint32_t *cfg, const uint8_t *pixels,
                                       unsigned height, const unsigned strides[3],
                                       const uint64_t offsets[3], uint64_t picture)
{
    unsigned reg = cfg[0x9244 / 4] >> 16;
    unsigned y = cfg[0x21244 / 4] >> 16;
    unsigned uv = cfg[0x21644 / 4] >> 16;
    unsigned tail[3];

    for (unsigned p = 0; p < 3; p++) {
        tail[p] = z502_equal_tail(pixels + offsets[p], p ? height / 2 : height,
                                   strides[p]);
    }
    fprintf(stderr, "M7 Wave5 picture=%llu coded=%u reg=%u bld_y=%u bld_uv=%u "
            "15661264=%08x 15661664=%08x repeated_yuv=%u,%u,%u\n",
            (unsigned long long)picture, height, reg, y, uv,
            cfg[0x21264 / 4], cfg[0x21664 / 4], tail[0], tail[1], tail[2]);
    if (!reg || !y || !uv) {
        fprintf(stderr, "M7 unobserved descriptor, DMA fill unknown\n");
        return;
    }
    if (y < height || uv < height / 2) {
        fprintf(stderr, "M7 window short pc=40c72b44/40c72e14 "
                "missing_y=%u missing_uv=%u\n", y < height ? height - y : 0,
                uv < height / 2 ? height / 2 - uv : 0);
    }
    if (y > ((height + 63U) & ~63U) || uv * 2 != y || reg != height) {
        fprintf(stderr, "M7 incompatible YUV windows pc=40c71fec/40c72b44\n");
    }
}

#endif
