/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Nikon Z50II C1.03 single-slot SD wiring and verified register anchors.
 *
 * Static verification against eg2295_0103d0.bi:
 *   - 0x40290c68..0x40290c7c: registers INTID 132 (0x84), ISR 0x402922e8.
 *   - 0x40290c88..0x40290c9c: registers INTID 135 (0x87), ISR 0x40292538
 *     (SDH40/UHS-II controller stub; Z50II has no second card slot).
 *   - 0x40290ccc: SDHCI base 0x17820000; wrapper regs +0x200/+0x210/+0x230.
 *   - 0x4029232c..0x40292334: ISR reads 0x17820030 and 0x17820038.
 *   - 0x402bd88c: EXS 0x17a00000 W1C IRQ status band 0x17a01000..0x17a01024.
 *   - 0x402bd90c/0x402bd940: EXS 0x44-entry uint16 table at 0x0a02808508;
 *     card-detect uses Z63_EXS_SD_DETECT (+0x000c, bit 0 active-low).
 */
#ifndef HW_ARM_NIKON_Z502_SD_H
#define HW_ARM_NIKON_Z502_SD_H

#define Z502_SD_MAIN_BASE 0x17820000
#define Z502_SD_MAIN_IRQ  132
#define Z502_SD_SLOTS     1

static inline bool z502_sd_host_allowed(Object *obj)
{
    return object_dynamic_cast(obj, MACHINE_TYPE_NAME("nikon-zf")) ||
           object_dynamic_cast(obj, MACHINE_TYPE_NAME("nikon-z502-c103"));
}

static inline char *z502_sd_capability_json(void)
{
    return g_strdup("{\"host\":\"SDH30\",\"base\":\"0x17820000\","
                    "\"intid\":132,\"slots\":1,\"second_slot\":false,"
                    "\"uhs_max\":\"UHS-II\",\"compatible\":\"UHS-I-and-lower\"}");
}

#endif
