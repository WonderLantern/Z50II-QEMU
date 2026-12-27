/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>

#include "../qemu/hw/arm/nikon-z502-shutter-lens.h"

static void test_shutter_feedback(void)
{
    unsigned pos = Z502_SHUTTER_START;
    const unsigned forward[] = { 2, 0, 1, 3 };
    const unsigned reverse[] = { 1, 0, 2, 3 };

    assert(pos == 0);
    assert(z502_shutter_pins[pos] == 3); /* PC6 and PC7 both high */
    assert(z502_shutter_feedback[0].pin == 6);
    assert(z502_shutter_feedback[0].ti == 0);
    assert(z502_shutter_feedback[1].pin == 7);
    assert(z502_shutter_feedback[1].ti == 1);
    for (unsigned i = 0; i < 4; i++) {
        pos = z502_shutter_next(pos, 1);
        assert(z502_shutter_pins[pos] == forward[i]);
    }
    assert(pos == Z502_SHUTTER_START);
    for (unsigned i = 0; i < 4; i++) {
        pos = z502_shutter_next(pos, -1);
        assert(z502_shutter_pins[pos] == reverse[i]);
    }
    assert(pos == Z502_SHUTTER_START);
    assert(z502_shutter_next(pos, 0) == pos);
}

static void test_shutter_drive(void)
{
    const uint32_t pb11_output = 1u << 22, pc1_output = 1u << 2;
    const uint32_t cc2e = 1u << 4;
    const uint32_t pwm1 = 6u << 12, pwm2 = 7u << 12;
    bool powered = z502_shutter_power(pb11_output, 0, pc1_output, 0);
    bool pwm = z502_shutter_pwm(1, cc2e, pwm1, 100);

    assert(powered);
    assert(!z502_shutter_power(0, 0, pc1_output, 0));
    assert(!z502_shutter_power(pb11_output, 0, 0, 0));
    assert(!z502_shutter_power(pb11_output, 1u << 11, pc1_output, 0));
    assert(!z502_shutter_power(pb11_output, 0, pc1_output, 1u << 1));
    assert(pwm);
    assert(z502_shutter_pwm(1, cc2e, pwm2, 100));
    assert(!z502_shutter_pwm(0, cc2e, pwm1, 100));
    assert(!z502_shutter_pwm(1, 1, pwm1, 100));
    assert(!z502_shutter_pwm(1, cc2e, pwm1 | (1u << 8), 100));
    assert(!z502_shutter_pwm(1, cc2e, pwm1, 0));
    /* Live TIM1 CH2 compare interrupt register tuples. */
    assert(!z502_shutter_pwm(1, 0x10, 0, 0x15e));
    assert(!z502_shutter_pwm(1, 0x10, 0, 0xc8));
    assert(z502_shutter_direction(powered, pwm, false) == 1);
    assert(z502_shutter_direction(powered, false, pwm) == -1);
    assert(z502_shutter_direction(powered, pwm, pwm) == 0);
    assert(z502_shutter_direction(powered, false, false) == 0);
    assert(z502_shutter_direction(false, pwm, false) == 0);
    assert(z502_shutter_direction(false, false, pwm) == 0);
}

static void test_lens(void)
{
    const uint32_t pa9_output = 1u << 18;
    const uint32_t pb11_output = 1u << 22;
    const uint16_t pa9_high = 1u << 9;
    const uint16_t pb11_high = 1u << 11;

    assert(Z502_LENS_DETECT_PORT == 6);
    assert(Z502_LENS_DETECT_PIN == 0);
    assert(Z502_LENS_POWER_PORT_A == 0);
    assert(Z502_LENS_POWER_PORT_B == 1);
    assert(z502_lens_present(0));
    assert(z502_lens_present(1u << 5));
    assert(!z502_lens_present(1u));
    for (unsigned port = 0; port < 11; port++) {
        assert(z502_lens_power_port(port) == (port == 0 || port == 1));
    }
    assert(z502_lens_power_on(pa9_output, pa9_high, 0, 0));
    assert(z502_lens_power_on(0, 0, pb11_output, pb11_high));
    assert(z502_lens_power_on(pa9_output, pa9_high, pb11_output, pb11_high));
    assert(!z502_lens_power_on(pa9_output, 0, pb11_output, 0));
    assert(!z502_lens_power_on(0, pa9_high, 0, pb11_high));
    assert(!z502_lens_power_on(pa9_output, 1u << 8, 1u, 1u));
}

int main(void)
{
    test_shutter_feedback();
    test_shutter_drive();
    test_lens();
    return 0;
}