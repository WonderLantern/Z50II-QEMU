/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_MATRIX_H
#define HW_ARM_NIKON_Z502_MATRIX_H

#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Open keys, body powered on (PC5 low), battery present (PD13 high). */
#define Z502_RELEASED_PINS "G0=1,G1=1,G2=1,G3=0,G4=0,C5=0,F6=1,A7=1,C8=1," \
                           "E9=1,C12=1,F13=1,B15=1,G10=1,G13=1,F5=1,F0=1,B1=1,D13=1,D5=1"

#define Z502_MATRIX_ROWS 4
#define Z502_MATRIX_COLS 5
#define Z502_MATRIX_BITS (Z502_MATRIX_ROWS * Z502_MATRIX_COLS)
#define Z502_MATRIX_KEY(row, col) (1u << ((row) * Z502_MATRIX_COLS + (col)))

/* Rows PF1..PF4, columns PF7..PF11. Unnamed cells have no host binding. */
#define Z502_MODE_LEVER_KEY Z502_MATRIX_KEY(3, 0) /* PF4 x PF7: state[40] -> report[0x53] */
static const char *const z502_matrix_names[Z502_MATRIX_ROWS][Z502_MATRIX_COLS] = {
    { "play", "i", "disp", "menu", NULL },
    { NULL, NULL, "pf2-pf9", NULL, NULL }, /* M7 candidate, function unconfirmed */
    { "up", "down", "left", "right", NULL },
    { "video-lever", "delete", "zoom-in", "zoom-out", NULL },
};

enum {
    Z502_HALF,
    Z502_FULL,
    Z502_AF_ON,
    Z502_OK,
    Z502_MOVIE,
    Z502_FN,
    Z502_DIRECT_COUNT,
};

#define Z502_DIRECT_KEY(key) (1u << (Z502_MATRIX_BITS + (key)))

static const struct {
    const char *name;
    unsigned port;
    unsigned pin;
} z502_direct_keys[Z502_DIRECT_COUNT] = {
    [Z502_HALF] = { "half", 6, 1 },
    [Z502_FULL] = { "full", 6, 13 },
    [Z502_AF_ON] = { "af-on", 6, 2 },
    [Z502_OK] = { "ok", 6, 10 },
    [Z502_MOVIE] = { "movie", 1, 1 },
    [Z502_FN] = { "fn", 1, 15 },
};

static inline bool z502_key_matches(const char *name, const char *token,
                                    size_t len)
{
    return name && strlen(name) == len && !memcmp(name, token, len);
}

/* Z50II mode dial on STM32 ADC1 channel 1. */
#define Z502_MODE_ADC_MAX 4095
#define Z502_MODE_UNCHANGED (-1)

static const struct {
    const char *name;
    int sample;
} z502_mode_dial[] = {
    { "P", 0x076 },
    { "S", 0x1ea },
    { "A", 0x3f2 },
    { "M", 0x5fb },
    { "U3", 0x7f2 },
    { "U2", 0x9e7 },
    { "U1", 0xbe8 },
    { "SCN", 0xdf3 },
    { "AUTO", 0xf7c },
};

static inline int z502_mode_adc_parse(const char *token, size_t len)
{
    char *end;
    unsigned long sample;
    int base;

    if (!len || token[0] < '0' || token[0] > '9') {
        return Z502_MODE_UNCHANGED;
    }
    base = len > 2 && token[0] == '0' &&
           (token[1] == 'x' || token[1] == 'X') ? 16 : 10;
    sample = strtoul(token, &end, base);
    if (end != token + len || sample > Z502_MODE_ADC_MAX) {
        return Z502_MODE_UNCHANGED;
    }
    return sample;
}

static inline int z502_mode_dial_parse(const char *token, size_t len)
{
    for (size_t i = 0; i < sizeof(z502_mode_dial) / sizeof(z502_mode_dial[0]);
         i++) {
        if (z502_key_matches(z502_mode_dial[i].name, token, len)) {
            return z502_mode_dial[i].sample;
        }
    }
    return z502_mode_adc_parse(token, len);
}

static inline uint32_t z502_key_mask(const char *token, size_t len)
{
    for (unsigned row = 0; row < Z502_MATRIX_ROWS; row++) {
        for (unsigned col = 0; col < Z502_MATRIX_COLS; col++) {
            if (z502_key_matches(z502_matrix_names[row][col], token, len)) {
                return Z502_MATRIX_KEY(row, col);
            }
        }
    }
    if (z502_key_matches("ae-af-lock", token, len)) {
        return Z502_DIRECT_KEY(Z502_AF_ON);
    }
    for (unsigned i = 0; i < Z502_DIRECT_COUNT; i++) {
        if (z502_key_matches(z502_direct_keys[i].name, token, len)) {
            return i == Z502_FULL ?
                Z502_DIRECT_KEY(Z502_FULL) | Z502_DIRECT_KEY(Z502_HALF) :
                Z502_DIRECT_KEY(i);
        }
    }
    return 0;
}

/* '+' joins held keys and an optional mode. Commit only a valid list. */
static inline bool z502_controls_parse(const char *list, uint32_t *held,
                                       int *mode_adc)
{
    uint32_t keys = 0;
    int sample = Z502_MODE_UNCHANGED;

    if (*list) {
        for (;;) {
            const char *end = strchr(list, '+');
            size_t len = end ? (size_t)(end - list) : strlen(list);

            if (mode_adc && len >= 5 && !memcmp(list, "mode=", 5)) {
                if (sample != Z502_MODE_UNCHANGED) {
                    return false;
                }
                sample = z502_mode_dial_parse(list + 5, len - 5);
                if (sample == Z502_MODE_UNCHANGED) {
                    return false;
                }
            } else {
                uint32_t key = z502_key_mask(list, len);

                if (!key) {
                    return false;
                }
                keys |= key;
            }
            if (!end) {
                break;
            }
            list = end + 1;
        }
    }
    *held = keys;
    if (mode_adc) {
        *mode_adc = sample;
    }
    return true;
}

static inline bool z502_keys_parse(const char *list, uint32_t *held)
{
    return z502_controls_parse(list, held, NULL);
}

/* Each closed switch is an ideal contact to its selected output-low row.
 * Open columns use normal pin resolution. Diodes and ghosting are unmodelled.
 */
static inline bool z502_matrix_contact_low(unsigned row, unsigned col,
                                           uint32_t moder, uint32_t odr)
{
    return row >= 1 && row <= 4 && col >= 7 && col <= 11 &&
           ((moder >> (2 * col)) & 3) == 0 &&
           ((moder >> (2 * row)) & 3) == 1 && !(odr & (1u << row));
}

static inline uint16_t z502_direct_contacts(uint32_t held, unsigned port)
{
    uint16_t low = 0;

    for (unsigned i = 0; i < Z502_DIRECT_COUNT; i++) {
        if ((held & Z502_DIRECT_KEY(i)) && z502_direct_keys[i].port == port) {
            low |= 1u << z502_direct_keys[i].pin;
        }
    }
    return low;
}

static inline uint16_t z502_gpio_contacts(uint32_t held, unsigned port,
                                          uint32_t moder, uint32_t odr)
{
    uint16_t low = 0;

    if (port == 5) {
        for (unsigned row = 0; row < Z502_MATRIX_ROWS; row++) {
            for (unsigned col = 0; col < Z502_MATRIX_COLS; col++) {
                if ((held & Z502_MATRIX_KEY(row, col)) &&
                    z502_matrix_contact_low(row + 1, col + 7, moder, odr)) {
                    low |= 1u << (col + 7);
                }
            }
        }
    }
    uint16_t direct = z502_direct_contacts(held, port);
    for (unsigned pin = 0; direct && pin < 16; pin++, direct >>= 1) {
        if ((direct & 1) && ((moder >> (2 * pin)) & 3) == 0) {
            low |= 1u << pin;
        }
    }
    return low;
}

#endif
