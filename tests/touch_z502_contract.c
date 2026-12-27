/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>

#include "../qemu/hw/arm/nikon-z502-touch.h"

typedef struct TestIrq {
    bool level;
    unsigned falling;
} TestIrq;

static void set_irq(void *opaque, bool level)
{
    TestIrq *irq = opaque;

    irq->falling += irq->level && !level;
    irq->level = level;
}

static void append_command(Z502Touch *t, const uint8_t *tx, unsigned size)
{
    assert(z502_touch_start(t, false));
    for (unsigned i = 0; i < size; i++) {
        assert(z502_touch_write(t, tx[i]));
    }
}

static void write_command(Z502Touch *t, const uint8_t *tx, unsigned size)
{
    append_command(t, tx, size);
    z502_touch_stop(t);
}

static void read_command(Z502Touch *t, const uint8_t *tx, unsigned size,
                         uint8_t *rx, unsigned count)
{
    append_command(t, tx, size);
    assert(z502_touch_start(t, true));
    for (unsigned i = 0; i < count; i++) {
        assert(z502_touch_read(t, &rx[i]));
    }
    z502_touch_stop(t);
}

static uint8_t read_register(Z502Touch *t, uint8_t reg)
{
    uint8_t response;

    read_command(t, &reg, 1, &response, 1);
    return response;
}

static void test_gpio(void)
{
    TestIrq irq = { 0 };
    Z502Touch t = { 0 };
    const Z502TouchFrame one = { .count = 1, .points = { { 360, 240, 0 } } };
    unsigned pwr = 1u << Z502_TOUCH_POWER_BIT;
    unsigned rst = 1u << Z502_TOUCH_RESET_BIT;
    uint8_t data;

    z502_touch_init(&t, set_irq, &irq);
    assert(irq.level && !z502_touch_start(&t, false));
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, 0, pwr);
    assert(!t.powered);
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, pwr, pwr);
    assert(!z502_touch_start(&t, true));
    z502_touch_apply(&t, &one);
    assert(irq.level);

    z502_touch_gpio(&t, Z502_TOUCH_RESET_PORT, rst, rst);
    assert(read_register(&t, 0xa6) == 0x04);
    assert(read_register(&t, 0x8a) == 0xaa);
    assert(read_register(&t, 0x02) == 0);
    assert(read_register(&t, 0xa3) == 0);

    z502_touch_apply(&t, &one);
    assert(!irq.level && irq.falling == 1);
    append_command(&t, (uint8_t[]) { 0x03 }, 1);
    assert(z502_touch_start(&t, true));
    z502_touch_gpio(&t, Z502_TOUCH_RESET_PORT, rst, 0);
    assert(irq.level && !z502_touch_read(&t, &data));
    z502_touch_gpio(&t, Z502_TOUCH_RESET_PORT, rst, rst);
    assert(read_register(&t, 0x02) == 0);

    z502_touch_apply(&t, &one);
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, pwr, 0);
    assert(irq.level && !z502_touch_start(&t, false));
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, pwr, pwr);
    assert(read_register(&t, 0x02) == 0);
    puts("PASS: power, reset, version and health");
}

static void test_frames(void)
{
    TestIrq irq = { 0 };
    Z502Touch t = { 0 };
    Z502TouchFrame frame = { .count = Z502_TOUCH_FINGERS };
    Z502TouchFrame release = { 0 };
    uint8_t data[Z502_TOUCH_FINGERS * Z502_TOUCH_RECORD + 1];
    uint8_t reg = 0x03;

    z502_touch_init(&t, set_irq, &irq);
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, UINT16_MAX, UINT16_MAX);
    z502_touch_gpio(&t, Z502_TOUCH_RESET_PORT, UINT16_MAX, UINT16_MAX);
    for (unsigned i = 0; i < frame.count; i++) {
        frame.points[i] = (Z502TouchPoint) {
            .x = i * 90, .y = i * 60, .id = i,
        };
    }
    assert(frame.points[8].x == Z502_TOUCH_WIDTH && frame.points[8].y == Z502_TOUCH_HEIGHT);
    z502_touch_apply(&t, &frame);
    assert(!irq.level && irq.falling == 1);
    assert(read_register(&t, 0x02) == 9);
    z502_touch_apply(&t, &release);
    assert(!irq.level && irq.falling == 1);

    read_command(&t, &reg, 1, data, sizeof(data));
    for (unsigned i = 0; i < frame.count; i++) {
        const uint8_t *p = data + i * Z502_TOUCH_RECORD;

        assert((p[0] >> 6) == 0);
        assert((((p[0] & 15u) << 8) | p[1]) == frame.points[i].x);
        assert((((p[2] & 15u) << 8) | p[3]) == frame.points[i].y);
        assert(p[2] >> 4 == frame.points[i].id && p[4] == 1 && p[5] == 0);
    }
    assert(data[sizeof(data) - 1] == 0);
    assert(!irq.level && irq.falling == 2);
    assert(read_register(&t, 0x02) == 0 && irq.level);
    assert(t.records_read == 9);

    frame.count = 1;
    frame.points[0] = (Z502TouchPoint) { 360, 240, 8 };
    z502_touch_apply(&t, &frame);
    read_command(&t, &reg, 1, data, Z502_TOUCH_RECORD);
    assert(irq.level);
    frame.points[0].x++;
    z502_touch_apply(&t, &frame);
    read_command(&t, &reg, 1, data, Z502_TOUCH_RECORD);
    assert((data[0] >> 6) == 2 && (data[2] >> 4) == 8);
    z502_touch_apply(&t, &frame);
    assert(irq.level && irq.falling == 4);
    puts("PASS: nine FT5x06 contacts, stable IDs, motion and queued release");
}

static void test_configuration(void)
{
    TestIrq irq = { 0 };
    Z502Touch t = { 0 };
    uint8_t data[3];
    uint8_t block[Z502_TOUCH_TX_MAX] = { 0xbf, 0, 0, 0, 0, 128 };
    const uint8_t hello[] = { 0xeb, 0xaa, 0x09 };
    const uint8_t status[] = { 0x6a };

    z502_touch_init(&t, set_irq, &irq);
    z502_touch_gpio(&t, Z502_TOUCH_POWER_PORT, UINT16_MAX, UINT16_MAX);
    z502_touch_gpio(&t, Z502_TOUCH_RESET_PORT, UINT16_MAX, UINT16_MAX);
    read_command(&t, hello, sizeof(hello), data, 3);
    assert(memcmp(data, (uint8_t[]) { 0xeb, 0xaa, 0x08 }, 3) == 0);
    write_command(&t, (uint8_t[]) { 0xfc, 0xaa }, 2);
    write_command(&t, (uint8_t[]) { 0xfc, 0x55 }, 2);
    read_command(&t, hello, sizeof(hello), data, 3);
    assert(memcmp(data, (uint8_t[]) { 0xeb, 0xaa, 0x08 }, 3) == 0);
    write_command(&t, (uint8_t[]) { 0x55, 0xaa }, 2);
    write_command(&t, (uint8_t[]) { 0x90, 0, 0, 0 }, 4);
    assert(z502_touch_start(&t, true));
    assert(z502_touch_read(&t, &data[0]) && data[0] == 0x54);
    assert(z502_touch_read(&t, &data[1]) && data[1] == 0x2c);
    z502_touch_stop(&t);
    write_command(&t, (uint8_t[]) { 0x61 }, 1);
    read_command(&t, status, 1, data, 2);
    assert(data[0] == 0xf0 && data[1] == 0xaa);
    write_command(&t, (uint8_t[]) { 0xb0, 0, 0, 129 }, 4);
    block[6] = 0x56;
    write_command(&t, block, sizeof(block));
    read_command(&t, status, 1, data, 2);
    assert(data[0] == 0x10 && data[1] == 0);
    write_command(&t, (uint8_t[]) { 0xbf, 0, 0, 128, 0, 1, 0x83 }, 7);
    read_command(&t, status, 1, data, 2);
    assert(data[0] == 0x10 && data[1] == 1);
    write_command(&t, (uint8_t[]) { 0x64 }, 1);
    write_command(&t, (uint8_t[]) { 0x65, 0, 0, 0, 0, 129 }, 6);
    read_command(&t, status, 1, data, 2);
    assert(data[0] == 0xf0 && data[1] == 0x55);
    assert(read_register(&t, 0x66) == (0x56 ^ 0x83));
    write_command(&t, (uint8_t[]) { 0x07 }, 1);
    assert(read_register(&t, 0x66) == 0 && read_register(&t, 0xa6) == 4);
    puts("PASS: 15-step volatile configuration with two blocks and XOR");
}

int main(void)
{
    test_gpio();
    test_frames();
    test_configuration();
    return 0;
}
