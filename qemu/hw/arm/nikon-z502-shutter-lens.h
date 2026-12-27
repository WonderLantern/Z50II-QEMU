/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_SHUTTER_LENS_H
#define HW_ARM_NIKON_Z502_SHUTTER_LENS_H

#include <stdbool.h>
#include <stdint.h>

enum {
    Z502_SHUTTER_START = 0,
    Z502_SHUTTER_TRACE_LIMIT = 8,
    Z502_LENS_SIO = 3, /* 0x0e700300, see M3-3g */
    Z502_LENS_DETECT_PORT = 6,
    Z502_LENS_DETECT_PIN = 0,
    Z502_LENS_POWER_PORT_A = 0,
    Z502_LENS_POWER_PIN_A = 9,
    Z502_LENS_POWER_PORT_B = 1,
    Z502_LENS_POWER_PIN_B = 11,
};

/* Physical levels: bit 0 = PC6, bit 1 = PC7. State 0 drives both high. */
static const uint8_t z502_shutter_pins[] = { 3, 2, 0, 1 };

/* PC6/PC7 are TIM3 CH1/CH2. The timer input indices start at zero. */
static const struct {
    uint8_t pin;
    uint8_t ti;
} z502_shutter_feedback[] = { { 6, 0 }, { 7, 1 } };

static inline bool z502_gpio_output(uint32_t moder, unsigned pin)
{
    return ((moder >> (2 * pin)) & 3) == 1;
}

static inline bool z502_shutter_power(uint32_t b_mode, uint16_t b_odr,
                                      uint32_t c_mode, uint16_t c_odr)
{
    /* Prior static mapping: PB11 and PC1 both actively driven low. */
    return z502_gpio_output(b_mode, 11) && !(b_odr & (1u << 11)) &&
           z502_gpio_output(c_mode, 1) && !(c_odr & (1u << 1));
}

static inline bool z502_shutter_pwm(uint32_t cr1, uint32_t ccer,
                                    uint32_t ccmr1, uint32_t ccr2)
{
    unsigned mode = (ccmr1 >> 12) & 7u;

    /* CEN, CC2E, CC2S=0 (output), and OC2M selects PWM mode 1 or 2. */
    return (cr1 & 1u) && (ccer & (1u << 4)) &&
           !(ccmr1 & (3u << 8)) && (mode == 6 || mode == 7) && ccr2 != 0;
}

static inline int z502_shutter_direction(bool powered, bool forward,
                                         bool reverse)
{
    if (!powered || forward == reverse) {
        return 0;
    }
    return forward ? 1 : -1;
}

static inline unsigned z502_shutter_next(unsigned position, int direction)
{
    return (position + direction) & 3u;
}

static inline bool z502_lens_present(uint16_t g_idr)
{
    return !(g_idr & (1u << Z502_LENS_DETECT_PIN));
}

static inline bool z502_lens_power_port(unsigned port)
{
    return port == Z502_LENS_POWER_PORT_A || port == Z502_LENS_POWER_PORT_B;
}

static inline bool z502_lens_power_on(uint32_t a_mode, uint16_t a_odr,
                                      uint32_t b_mode, uint16_t b_odr)
{
    return (z502_gpio_output(a_mode, Z502_LENS_POWER_PIN_A) &&
            (a_odr & (1u << Z502_LENS_POWER_PIN_A))) ||
           (z502_gpio_output(b_mode, Z502_LENS_POWER_PIN_B) &&
            (b_odr & (1u << Z502_LENS_POWER_PIN_B)));
}

#endif /* HW_ARM_NIKON_Z502_SHUTTER_LENS_H */
