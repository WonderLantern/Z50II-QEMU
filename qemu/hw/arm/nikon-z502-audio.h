/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_AUDIO_H
#define HW_ARM_NIKON_Z502_AUDIO_H

/*
 * Z50II C1.03 EMIO-E2 (0x0e200000) PCM RX -> Milbeaut HDMAC bridge.
 *
 * When z502-movie-lut-model is enabled, the guest enables RX (+0x08 bit 12)
 * on an EMIO-E2 channel and arms an HDMAC fixed-source 32-bit RX channel
 * reading 0x0e200138 + ch * 0x100 (original 40c1831c/3cc, template 4164bc50:
 * B=0x2ae00000). Deliver silent stereo PCM words into the NoC-translated
 * DRAM buffer at the 48 kHz word rate, then complete via z63_hdmac_progress()
 * (clears EB, sets SS=5, raises real GIC HDMAC SPI).
 *
 * Default off (gated behind z502-movie-lut-model) so still/C15/FX stay
 * unchanged. Zero guest_writes; all register updates honor HDMAC W1C rules.
 */

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "qemu/timer.h"

#define Z502_AUDIO_CHANS    5
#define Z502_AUDIO_RX_EN    (1u << 12)
#define Z502_AUDIO_RATE_HZ  48000ULL
#define Z502_AUDIO_HDMAC_B  0x2ae00000u

typedef struct Z502Audio {
    Z63Hdmac *hdmac;
    uint32_t *e2_words;
    QEMUTimer *timer;
    unsigned phase[Z502_AUDIO_CHANS];
    int last_chan[Z502_AUDIO_CHANS];
    uint64_t blocks[Z502_AUDIO_CHANS];
    uint64_t bytes[Z502_AUDIO_CHANS];
} Z502Audio;

static bool z502_audio_active(void)
{
    return z63_z9lab && z63_z9lab_movie_lut_enabled(z63_z9lab);
}

static int z502_audio_find_rx(Z502Audio *a, unsigned ch, hwaddr *pa,
                              unsigned *words)
{
    Z63Hdmac *h = a->hdmac;
    uint32_t fifo = 0x0e200138u + ch * 0x100u;
    uint32_t want_req = 25u + ch * 4u + a->phase[ch];
    int best = -1;
    int best_prio = 0;

    if (ch >= Z502_AUDIO_CHANS || !h || !a->e2_words ||
        !(a->e2_words[(0x108u + ch * 0x100u) / 4] & Z502_AUDIO_RX_EN)) {
        return -1;
    }
    for (unsigned c = 0; c < Z63_HDMAC_CHANS; c++) {
        uint32_t *r = z63_hdmac_ch(h, c);
        unsigned req, units;
        hwaddr dst = 0;
        int prio;

        if (!(r[0] & Z63_HDMAC_A_EB) || r[4] != fifo ||
            (r[1] & ~0x001f0000u) != Z502_AUDIO_HDMAC_B ||
            (r[2] & ~0x404u) || r[3] ||
            !(h->words[(c / 8) * 0x10000 / 4] & 0x80000000u)) {
            continue;
        }
        units = (r[0] & 0xffffu) + 1u;
        if ((units & 1u) ||
            !z63_hdmac_bus(h, r[6], (uint64_t)units * 4u, true, &dst)) {
            continue;
        }
        req = (r[0] >> 24) & 0x3fu;
        if (req == want_req) {
            prio = 3;
        } else if ((int)c != a->last_chan[ch]) {
            prio = 2;
        } else {
            prio = 1;
        }
        if (prio > best_prio) {
            best = (int)c;
            best_prio = prio;
            *pa = dst;
            *words = units;
        }
    }
    return best;
}

static bool z502_audio_zero_dram(hwaddr pa, uint64_t len)
{
    static const uint8_t zeros[4096];
    uint64_t off = 0;

    while (off < len) {
        uint64_t chunk = MIN(len - off, (uint64_t)sizeof(zeros));
        if (address_space_write(&address_space_memory, pa + off,
                                MEMTXATTRS_UNSPECIFIED, zeros, chunk) !=
            MEMTX_OK) {
            return false;
        }
        off += chunk;
    }
    return true;
}

static int64_t z502_audio_next_ns(Z502Audio *a)
{
    uint64_t best = 0;

    for (unsigned ch = 0; ch < Z502_AUDIO_CHANS; ch++) {
        hwaddr pa = 0;
        unsigned words = 0;

        if (z502_audio_find_rx(a, ch, &pa, &words) >= 0) {
            uint64_t ns = (uint64_t)words * 1000000000ULL / Z502_AUDIO_RATE_HZ;
            if (ns < 1000000ULL) {
                ns = 1000000ULL;
            } else if (ns > 2000000000ULL) {
                ns = 2000000000ULL;
            }
            if (!best || ns < best) {
                best = ns;
            }
        }
    }
    return (int64_t)best;
}

static void z502_audio_timer_cb(void *opaque)
{
    Z502Audio *a = opaque;
    int64_t next_ns;

    if (!z502_audio_active()) {
        return;
    }
    for (unsigned ch = 0; ch < Z502_AUDIO_CHANS; ch++) {
        hwaddr pa = 0;
        unsigned words = 0;
        int c = z502_audio_find_rx(a, ch, &pa, &words);
        uint64_t len;

        if (c < 0) {
            continue;
        }
        len = (uint64_t)words * 4u;
        if (!z502_audio_zero_dram(pa, len)) {
            continue;
        }
        a->phase[ch] ^= 1u;
        a->last_chan[ch] = c;
        a->blocks[ch]++;
        a->bytes[ch] += len;
        if (a->blocks[ch] <= 4) {
            fprintf(stderr, "Z502_AUDIO: ch=%u hdmac=%d pa=0x%" PRIx64
                    " words=%u blocks=%" PRIu64 " bytes=%" PRIu64 "\n",
                    ch, c, (uint64_t)pa, words, a->blocks[ch], a->bytes[ch]);
        }
        z63_hdmac_progress(a->hdmac, (unsigned)c, 0);
    }
    next_ns = z502_audio_next_ns(a);
    if (next_ns > 0) {
        timer_mod(a->timer, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + next_ns);
    }
}

static void z502_audio_kick(void *opaque)
{
    Z502Audio *a = opaque;
    int64_t next_ns;

    if (!a || !a->timer || !z502_audio_active()) {
        return;
    }
    for (unsigned ch = 0; ch < Z502_AUDIO_CHANS; ch++) {
        if (!(a->e2_words[(0x108u + ch * 0x100u) / 4] & Z502_AUDIO_RX_EN)) {
            a->phase[ch] = 0;
            a->last_chan[ch] = -1;
        }
    }
    if (timer_pending(a->timer)) {
        return;
    }
    next_ns = z502_audio_next_ns(a);
    if (next_ns > 0) {
        timer_mod(a->timer, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + next_ns);
    }
}

static void z502_audio_init(Z502Audio *a, Z63Hdmac *hdmac, uint32_t *e2_words)
{
    memset(a, 0, sizeof(*a));
    a->hdmac = hdmac;
    a->e2_words = e2_words;
    for (unsigned ch = 0; ch < Z502_AUDIO_CHANS; ch++) {
        a->last_chan[ch] = -1;
    }
    a->timer = timer_new_ns(QEMU_CLOCK_VIRTUAL, z502_audio_timer_cb, a);
}

#endif /* HW_ARM_NIKON_Z502_AUDIO_H */
