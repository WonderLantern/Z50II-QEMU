/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_MOVIE_LUT_H
#define HW_ARM_NIKON_Z502_MOVIE_LUT_H

static bool z502_movie_lut_get(Object *obj, Error **errp)
{
    return NIKON_Z9_LAB(obj)->z502_movie_lut_model;
}

static void z502_movie_lut_set(Object *obj, bool enabled, Error **errp)
{
    NikonZ9State *s = NIKON_Z9_LAB(obj);

    if (s->engine150c_irq) {
        error_setg(errp, "z502-movie-lut-model is a machine startup option");
        return;
    }
    s->z502_movie_lut_model = enabled;
}

/* C1.03 40cae93c..40caeac0 builds two command lists and
 * 40cb0658/40cb06e4 write the parallel lists of register values. */
static void z502_lut_irq_update(NikonZ9State *s, unsigned channel)
{
    uint32_t *r = s->stream154c_config[channel];
    qemu_set_irq(s->z502_lut_irq[channel], r[0x108 / 4] ||
                r[0x214 / 4] || r[0x314 / 4]);
}

static bool z502_lut_program(NikonZ9State *s, unsigned channel)
{
    enum { WORDS = 129 };
    static const uint32_t bases[2][2] = {
        {0x150d7000, 0x150d7400}, {0x150d9000, 0x150d9300},
    };
    uint32_t *r = s->stream154c_config[channel];
    unsigned bank = r[0x21c / 4] & 1;
    unsigned source = (0x240 + bank * 0x20) / 4;
    unsigned payload = (0x340 + bank * 0x20) / 4;
    uint64_t command_address = r[source] | (uint64_t)r[source + 1] << 32;
    uint64_t value_address = r[payload] | (uint64_t)r[payload + 1] << 32;
    uint8_t commands[WORDS * 4], values[WORDS * 4];
    uint32_t *registers[WORDS];
    if (r[0x108 / 4] || r[0x214 / 4] || r[0x314 / 4] ||
        (r[0x31c / 4] & 1) != bank ||
        r[0x288 / 4] != sizeof(commands) || r[0x388 / 4] != sizeof(values) ||
        !dma_ram_range(s, command_address, sizeof(commands)) ||
        !dma_ram_range(s, value_address, sizeof(values)) ||
        address_space_read(&address_space_memory, command_address,
                           MEMTXATTRS_UNSPECIFIED, commands, sizeof(commands)) != MEMTX_OK ||
        address_space_read(&address_space_memory, value_address,
                           MEMTXATTRS_UNSPECIFIED, values, sizeof(values)) != MEMTX_OK) {
        return false;
    }
    for (unsigned i = 0; i < WORDS; i++) {
        uint32_t target = ldl_le_p(commands + i * 4);
        uint32_t mask;
        if (target != bases[channel][bank] + i * 4) {
            return false;
        }
        registers[i] = engine_150c_upper_word(s, target, 4, &mask);
        if (!registers[i] || (ldl_le_p(values + i * 4) & ~mask)) {
            return false;
        }
    }
    for (unsigned i = 0; i < WORDS; i++) {
        *registers[i] = ldl_le_p(values + i * 4);
    }
    r[0x220 / 4] = bank;
    r[0x320 / 4] = bank;
    r[0x108 / 4] |= 1;
    r[0x214 / 4] |= 1;
    r[0x314 / 4] |= 1;
    s->z502_lut_jobs[channel]++;
    z502_lut_irq_update(s, channel);
    return true;
}

#endif
