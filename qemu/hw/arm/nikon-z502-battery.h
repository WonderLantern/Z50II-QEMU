/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_BATTERY_H
#define HW_ARM_NIKON_Z502_BATTERY_H

/*
 * C1.03 SPI4 family 4, route 2, kind 3 startup report (wire[8..119]).
 * Offsets are relative to the payload. The guest unpacks the first
 * portion field by field and copies the percentage bytes separately.
 * Preserve the native MCU's power-source state and other fields.
 */
static uint16_t z502_battery_full_word(unsigned offset, uint16_t raw)
{
    switch (offset) {
    case 0x0c: /* A levels for both banks (SOURCE +0x28/+0x2c) */
        return 0;
    case 0x14: /* A values for both banks (SOURCE +0x40/+0x44) */
        return 100 | (100 << 8);
    case 0x18: /* Voltage candidate (SOURCE +0x48), mV */
        return 8200;
    case 0x40: /* SOURCE +0x64 must be 2 for the percentage to be copied */
        return (raw & 0xff00) | 2;
    case 0x44: /* Percentages at payload +0x45/+0x4d */
    case 0x4c:
        return (raw & 0x00ff) | (100 << 8);
    default:
        return raw;
    }
}

#endif /* HW_ARM_NIKON_Z502_BATTERY_H */
