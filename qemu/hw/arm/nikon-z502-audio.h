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
  * DRAM buffer at two 32-bit words per 48 kHz stereo sample, then complete
 * via z63_hdmac_progress()
 * (clears EB, sets SS=5, raises real GIC HDMAC SPI).
 *
 * Default off (gated behind z502-movie-lut-model) so still/C15/FX stay
 * unchanged. Zero guest_writes; HDMAC retains ownership of completion status.
 */

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "qemu/timer.h"

#define Z502_AUDIO_CHANS    5
#define Z502_AUDIO_RX_EN    (1u << 12)
#define Z502_AUDIO_WORD_HZ  96000ULL
#define Z502_AUDIO_POLL_NS  (5 * SCALE_MS)
#define Z502_AUDIO_HDMAC_B  0x2ae00000u

typedef struct Z502AudioDsp {
    Z63DspIpc ipc;
    Z63Noc *noc;
    uint32_t input_bus, output_bus;
    bool mapped, configured;
} Z502AudioDsp;

typedef struct Z502Audio {
    Z502AudioDsp dsp;
    Z63Hdmac *hdmac;
    uint32_t *e2_words;
    QEMUTimer *timer;
    unsigned phase[Z502_AUDIO_CHANS];
    int last_chan[Z502_AUDIO_CHANS];
    uint64_t blocks[Z502_AUDIO_CHANS];
    uint64_t bytes[Z502_AUDIO_CHANS];
    uint64_t media_words;
    uint64_t media_next[Z502_AUDIO_CHANS];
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
            uint64_t ns = (uint64_t)words * 1000000000ULL / Z502_AUDIO_WORD_HZ;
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
    uint64_t samples = 0;
    bool media_clock;
    int64_t next_ns;

    if (!z502_audio_active()) {
        return;
    }
    media_clock = z63_z9lab_movie_audio_samples(z63_z9lab, Z502_AUDIO_WORD_HZ,
                                                &samples);
    if (!media_clock || samples < a->media_words) {
        memset(a->media_next, 0, sizeof(a->media_next));
    }
    a->media_words = samples;
    for (unsigned ch = 0; ch < Z502_AUDIO_CHANS; ch++) {
        hwaddr pa = 0;
        unsigned words = 0;
        int c = z502_audio_find_rx(a, ch, &pa, &words);
        uint64_t len;

        if (c < 0) {
            continue;
        }
        /* The first timer was armed by Serial5 before Wave5 took the clock.
         * Let that in-flight block complete, then pace the following blocks. */
        if (media_clock && samples < a->media_next[ch]) {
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
        if (media_clock) {
            a->media_next[ch] = samples + words;
        }
        if (a->blocks[ch] <= 4 || (media_clock && samples <= 6 * words)) {
            fprintf(stderr, "Z502_AUDIO: ch=%u hdmac=%d pa=0x%" PRIx64
                    " words=%u blocks=%" PRIu64 " bytes=%" PRIu64
                    " media_words=%" PRIu64 " req=%u\n",
                    ch, c, (uint64_t)pa, words, a->blocks[ch], a->bytes[ch],
                    samples, (z63_hdmac_ch(a->hdmac, c)[0] >> 24) & 0x3f);
        }
        z63_hdmac_progress(a->hdmac, (unsigned)c, 0);
    }
    next_ns = z502_audio_next_ns(a);
    if (next_ns > 0) {
        if (media_clock) {
            next_ns = MIN(next_ns, Z502_AUDIO_POLL_NS);
        }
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
            a->media_next[ch] = 0;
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

/*
 * The TL4 uses a DDR mailbox for boot and its IPCU for PCM jobs. C1.03
 * starts it at 0x40c2e430 and reads the mailbox at 0x40cc1524. Only the
 * silent PCM path is implemented. The ARM still owns its muxer and SD.
 */
#define Z502_AUDIO_DSP_GROUP  10
#define Z502_AUDIO_DSP_LANE   2
#define Z502_AUDIO_DSP_BUFFER 0x2f000u
#define Z502_AUDIO_DSP_READY  (Z63_DRAM_BASE + 0x80000)

static bool z502_audio_dsp_buffer(Z502AudioDsp *a, uint32_t bus, uint32_t bytes,
                                  bool write, hwaddr *pa)
{
    hwaddr xlat, len = bytes;
    MemoryRegion *ram;

    if (!bytes || bytes > Z502_AUDIO_DSP_BUFFER ||
        !z63_noc_translate(a->noc, Z502_AUDIO_DSP_GROUP, write, bus, bytes, pa)) {
        return false;
    }
    ram = address_space_translate(&address_space_memory, *pa, &xlat, &len, write,
                                  MEMTXATTRS_UNSPECIFIED);
    return memory_region_is_ram(ram) && len >= bytes;
}

static bool z502_audio_dsp_silent(hwaddr pa, uint32_t len)
{
    uint8_t buf[4096];

    while (len) {
        uint32_t chunk = MIN(len, sizeof(buf));

        if (address_space_read(&address_space_memory, pa, MEMTXATTRS_UNSPECIFIED,
                               buf, chunk) != MEMTX_OK ||
            !buffer_is_zero(buf, chunk)) {
            return false;
        }
        pa += chunk;
        len -= chunk;
    }
    return true;
}

static void z502_audio_dsp_command(Z63DspIpc *ipc, const uint32_t *w)
{
    Z502AudioDsp *a = container_of(ipc, Z502AudioDsp, ipc);
    uint32_t reply[Z63_IPCU_WORDS] = { w[0], w[1] };
    hwaddr in, out;
    bool ok = false;

    if (z63_dspipc_busy(ipc)) {
        return;
    }
    if (ipc->booted && w[0] == Z502_AUDIO_DSP_LANE) {
        switch (w[1]) {
        case 1: /* Register the two NoC buffers from the ARM's setup packet. */
            ok = w[2] >= 1 && w[2] <= 4 &&
                 z502_audio_dsp_buffer(a, w[3], Z502_AUDIO_DSP_BUFFER, false, &in) &&
                 z502_audio_dsp_buffer(a, w[4], Z502_AUDIO_DSP_BUFFER, true, &out);
            if (ok) {
                a->input_bus = w[3];
                a->output_bus = w[4];
            }
            a->configured = ok;
            break;
        case 2: /* Close this lane. */
            a->configured = false;
            ok = true;
            break;
        case 3: /* Consume the requested silent input and produce PCM. */
            ok = a->configured &&
                 z502_audio_dsp_buffer(a, a->input_bus, w[2], false, &in) &&
                 z502_audio_dsp_buffer(a, a->output_bus, w[3], true, &out) &&
                 z502_audio_dsp_silent(in, w[2]) && z502_audio_zero_dram(out, w[3]);
            break;
        }
    }
    reply[3] = !ok; /* Setup result, read by 0x40ca0dbc. */
    reply[4] = !ok; /* Processing result, read by 0x40ca1058. */
    if (w[0] == Z502_AUDIO_DSP_LANE && ipc->replied++ < 12) {
        fprintf(stderr, "Z502_AUDIO_DSP: lane=%u op=%u args=%#x/%#x/%#x ok=%d\n",
                w[0], w[1], w[2], w[3], w[4], ok);
    }
    z63_dspipc_post(ipc, reply, ARRAY_SIZE(reply));
}

static void z502_audio_dsp_core_write(void *opaque, hwaddr off, uint32_t value)
{
    Z502AudioDsp *a = opaque;
    Z63DspIpc *ipc = &a->ipc;
    uint8_t ready[4];

    if (!z502_audio_active()) {
        return;
    }
    if (off == 0x24 && value == 1) {
        ipc->booted = false;
        a->configured = false;
    }
    if (off != 0x2c || !(value & 0x10) || ipc->booted ||
        ipc->core->words[0x24 / 4] != 1 || ipc->core->words[0x28 / 4] & 1 ||
        ipc->core->words[0x40 / 4]) {
        return;
    }
    if (!a->mapped) {
        memory_region_add_subregion_overlap(get_system_memory(), ipc->base,
                                            &ipc->mr, 1);
        a->mapped = true;
    }
    stl_le_p(ready, 0x53535353);
    ipc->booted = address_space_write(&address_space_memory,
                                      Z502_AUDIO_DSP_READY,
                                      MEMTXATTRS_UNSPECIFIED, ready,
                                      sizeof(ready)) == MEMTX_OK;
}

static void z502_audio_dsp_noc_provision(Z63Noc *noc)
{
    if (!z502_audio_active()) {
        return;
    }

    /*
     * C1.03 looks up eight read and eight write apertures (IDs 118..133).
     * Each adjacent pair of bus apertures takes four register slots in
     * this bank. Tile the main DRAM view, then let the RTOS add its bias.
     */
    for (unsigned slot = 0; slot < 32; slot++) {
        uint32_t *w = z63_noc_slot(noc, Z502_AUDIO_DSP_GROUP, 1, slot);

        w[4] = (slot / 4) * 0x08000000u;
        w[5] = 0;
    }
}

static void z502_audio_dsp_init(Z502AudioDsp *a, Object *owner,
                                DeviceState *gic, Z63RegWindow *core, Z63Noc *noc)
{
    Z63DspIpc *ipc = &a->ipc;

    a->noc = noc;
    ipc->core = core;
    ipc->name = "Z502-TL4-IPCU";
    ipc->base = core->base + Z63_IPCU_OFFSET;
    ipc->process = z502_audio_dsp_command;
    ipc->irq[0] = qdev_get_gpio_in(gic, Z63_GIC_SPI(Z63_SPI_TL4_IPCU_0));
    ipc->irq[1] = qdev_get_gpio_in(gic, Z63_GIC_SPI(Z63_SPI_TL4_IPCU_1));
    memory_region_init_io(&ipc->mr, owner, &z63_dspipc_ops, ipc, ipc->name,
                          Z63_IPCU_SIZE);
    core->write_hook = z502_audio_dsp_core_write;
    core->write_hook_opaque = a;
}

#endif /* HW_ARM_NIKON_Z502_AUDIO_H */
