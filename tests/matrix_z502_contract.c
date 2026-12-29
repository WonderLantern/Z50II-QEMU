/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>

#include "../qemu/hw/arm/nikon-z502-matrix.h"

static void test_matrix(void)
{
    const uint32_t rows_output = 0x154;
    const uint32_t rows_high = 0x1e;
    static const char *const expected[][5] = {
        { "play", "i", "disp", "menu" },
        { NULL, NULL, "pf2-pf9" },
        { "up", "down", "left", "right" },
        { "video-lever", "delete", "zoom-in", "zoom-out" },
    };

    for (unsigned row = 1; row <= 4; row++) {
        for (unsigned col = 7; col <= 11; col++) {
            uint32_t held = 1u << ((row - 1) * 5 + col - 7);
            const char *name = expected[row - 1][col - 7];

            if (name) {
                uint32_t parsed;

                assert(z502_keys_parse(name, &parsed) && parsed == held);
            } else {
                assert(z502_matrix_names[row - 1][col - 7] == NULL);
            }
            for (unsigned scan = 1; scan <= 4; scan++) {
                uint32_t odr = rows_high & ~(1u << scan);

                for (unsigned port = 0; port < 11; port++) {
                    uint16_t low = port == 5 && scan == row ? 1u << col : 0;

                    assert(z502_gpio_contacts(held, port, rows_output, odr) == low);
                    assert(z502_gpio_contacts(0, port, rows_output, odr) == 0);
                }
            }
            for (unsigned rmode = 0; rmode < 4; rmode++) {
                for (unsigned cmode = 0; cmode < 4; cmode++) {
                    uint32_t moder = (rmode << (2 * row)) | (cmode << (2 * col));
                    uint32_t odr = rows_high & ~(1u << row);
                    uint16_t low = rmode == 1 && cmode == 0 ? 1u << col : 0;

                    assert(z502_gpio_contacts(held, 5, moder, odr) == low);
                    assert(z502_gpio_contacts(held, 5, moder, rows_high) == 0);
                }
            }
        }
    }
    puts("PASS: 20 matrix coordinates, row selection, GPIO modes and released contacts");
}

static void test_direct(void)
{
    static const struct {
        const char *name;
        unsigned port;
        uint16_t low;
    } cases[] = {
        { "half", 6, 1u << 1 },
        { "full", 6, (1u << 1) | (1u << 13) },
        { "af-on", 6, 1u << 2 },
        { "ae-af-lock", 6, 1u << 2 },
        { "ok", 6, 1u << 10 },
        { "movie", 1, 1u << 1 },
        { "fn", 1, 1u << 15 },
    };

    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        uint32_t held;

        assert(z502_keys_parse(cases[i].name, &held));
        for (unsigned port = 0; port < 11; port++) {
            uint16_t low = port == cases[i].port ? cases[i].low : 0;

            assert(z502_gpio_contacts(held, port, 0, 0) == low);
            for (unsigned mode = 1; mode < 4; mode++) {
                uint32_t moder = mode * UINT32_C(0x55555555);

                assert(z502_gpio_contacts(held, port, moder, 0) == 0);
            }
        }
    }
    assert(!strcmp(Z502_RELEASED_PINS,
                   "G0=1,G1=1,G2=1,G3=0,G4=0,C5=0,F6=1,A7=1,C8=1,"
                   "E9=1,C12=1,F13=1,B15=1,G10=1,G13=1,F5=1,F0=1,B1=1,D13=1,D5=1"));
    puts("PASS: active-low direct keys, full includes half, all 19 default levels");
}

static void test_lists(void)
{
    uint32_t held;
    uint32_t full;

    assert(z502_keys_parse("full", &full));
    assert(z502_keys_parse("half+full", &held) && held == full);
    assert(z502_keys_parse("menu+i+right+full+fn", &held));
    assert(z502_gpio_contacts(held, 5, 0x154, 0x1c) == ((1u << 8) | (1u << 10)));
    assert(z502_gpio_contacts(held, 5, 0x154, 0x16) == 1u << 10);
    assert(z502_gpio_contacts(held, 6, 0, 0) == ((1u << 1) | (1u << 13)));
    assert(z502_gpio_contacts(held, 1, 0, 0) == 1u << 15);
    const uint32_t previous = held;

    assert(!z502_keys_parse("menu+unknown", &held) && held == previous);
    assert(!z502_keys_parse("men", &held) && held == previous);
    assert(!z502_keys_parse("menu+", &held) && held == previous);
    assert(!z502_keys_parse("+menu", &held) && held == previous);
    assert(!z502_keys_parse("menu++full", &held) && held == previous);
    assert(z502_keys_parse("", &held) && held == 0);
    puts("PASS: simultaneous keys, atomic validation and release");
}

int main(void)
{
    test_matrix();
    test_direct();
    test_lists();
    return 0;
}
