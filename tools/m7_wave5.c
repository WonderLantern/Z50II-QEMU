/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Exercise the pinned Wave5 host backend independently from the guest. */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <glib.h>
#include "nikon-wave5-codec.h"
#include "../qemu/hw/arm/nikon-z502-movie.h"

int main(int argc, char **argv)
{
    if (argc != 9) {
        return 2;
    }
    unsigned h = atoi(argv[1]), rows = atoi(argv[2]), w = 3840;
    if ((h != 2160 && h != 2560) || rows > h || rows % 2) {
        return 2;
    }
    FILE *file = fopen(argv[3], "wb");
    unsigned crop[4] = {0}, strides[] = {7680, 3840, 3840}, type;
    uint32_t lengths[4];
    WlHevcCodec *c = wl_video_open(1, w, h, 10, 30000, 1001, true, crop, 30);
    GByteArray *out = g_byte_array_new();
    if (!file || !c || !wl_hevc_headers(c, out, 0x1c, lengths)) {
        return 3;
    }
    uint8_t *planes[3];
    uint8_t *input = g_malloc(w*h*3);
    const uint64_t offsets[] = {0, w*h*2, w*h*5/2};
    for (unsigned p = 0; p < 3; p++) {
        unsigned div = p ? 2 : 1;
        uint16_t *ptr = (uint16_t *)(input + offsets[p]);
        planes[p] = (uint8_t *)ptr;
        for (unsigned y = 0; y < h/div; y++) {
            for (unsigned x = 0; x < w/div; x++) {
                /* 53121 is not a 10-bit code. Use a distinct flat legal code. */
                *ptr++ = y >= rows/div ? 830 : 64 + (y*13 + x/64 + p*97) % 800;
            }
        }
    }
    /* Register values are supplied by replay of the unmodified EG stores. */
    static uint32_t cfg[0x22000/4];
    const unsigned off[] = {0x9244, 0x21244, 0x21644, 0x21264, 0x21664};
    for (unsigned n = 0; n < 5; n++) {
        cfg[off[n]/4] = strtoul(argv[4+n], NULL, 0);
    }
    z502_movie_snapshot(cfg, input, h, strides, offsets, 0);
    for (unsigned frame = 0; frame < 30; frame++) {
        if (!wl_hevc_picture(c, planes, strides, frame, out, &type) ||
            fwrite(out->data, 1, out->len, file) != out->len) {
            return 4;
        }
        g_byte_array_set_size(out, 0);
    }
    wl_hevc_close(c);
    g_byte_array_unref(out);
    g_free(input);
    return fclose(file) != 0;
}