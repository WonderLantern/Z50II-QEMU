/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_SENSOR_GEOMETRY_H
#define HW_ARM_NIKON_Z502_SENSOR_GEOMETRY_H

/*
 * Active synthetic DX raster for Z50II. NZ9RAW1 uses CFA code 0 for RGGB and
 * stores each sample as a little-endian 16-bit word. Both axes are even so
 * frame boundaries preserve the 2x2 CFA phase.
 */
#define Z502_DX_WIDTH           5600U
#define Z502_DX_HEIGHT          3728U
#define Z502_DX_SAMPLE_BITS     14U
#define Z502_DX_CFA_RGGB        0U
#define Z502_DX_BLACK_LEVEL     0U
#define Z502_DX_WHITE_LEVEL     ((1U << Z502_DX_SAMPLE_BITS) - 1U)
#define Z502_DX_RAW_ROW_BYTES   (Z502_DX_WIDTH * 2U)
#define Z502_DX_RAW_FRAME_BYTES (Z502_DX_RAW_ROW_BYTES * Z502_DX_HEIGHT)

/*
 * Integration points in the pinned Zf source (e673d38)
 *
 * nikon-z63-z9lab.c statistics_load() reads dimensions and CFA from NZ9RAW1.
 * The DX fixture fits its sample limits. Select it through the Z50II source
 * configuration to keep the 6048x4032 Zf launcher default.
 *
 * nikon-z9-d980.h primary_d980_description() gets geometry and packed pitch
 * from the guest descriptor. For a 5600-pixel packed14 row its 32-byte
 * alignment rule gives 9824 bytes, while the fixture has 11200 bytes per row.
 * primary_d980_receive() packs from the source and signals after writing DMA.
 *
 * nikon-z63-sensorif.h describes control and status offsets. The reference
 * nikon-z63-z9lab.c RAW output completion follows the capture tick when
 * raw_pipeline_model and raw_pipeline_output_done are enabled. This profile
 * provides source geometry. Z50II sensor control, frame timing, IRQ delivery
 * and DISP/histogram behavior require separate guest validation.
 */

#endif /* HW_ARM_NIKON_Z502_SENSOR_GEOMETRY_H */
