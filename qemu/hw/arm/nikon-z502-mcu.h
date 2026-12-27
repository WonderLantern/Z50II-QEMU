/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Adapted from 71031123's z63-qemu patch 0058. Included by the shared
 * STM32 model after z63_stm32_reset(). Only used by the Z50II machine.
 */
#ifndef HW_ARM_NIKON_Z502_MCU_H
#define HW_ARM_NIKON_Z502_MCU_H

/* Model timing from 0058, not measured Z50II oscillator frequencies. */
#define Z502_MCU_HZ 50000000
#define Z502_TIM10_MIN_NS 1000000

static void z502_reset_m4(CPUState *cpu, run_on_cpu_data data)
{
    Z63Stm32 *m = data.host_ptr;

    /*
     * As in 0058, keep SPI/TIM/USART and the A53 side of the link alive.
     * The NVIC and SysTick are QOM children, not bus children of ARMv7M.
     */
    z63_stm32_reset(m);
    device_cold_reset(DEVICE(&m->armv7m.nvic));
    device_cold_reset(DEVICE(&m->armv7m.systick[M_REG_NS]));
    cpu_reset(cpu);
    error_report("Z502_MCU: SYSRESETREQ completed on CPU%d pc=0x%08x",
                 cpu->cpu_index, m->armv7m.cpu->env.regs[15]);
}

static void z502_sysresetreq(void *opaque, int n, int level)
{
    Z63Stm32 *m = opaque;

    /*
     * NVIC validates AIRCR.VECTKEY and permissions before pulsing this
     * output. Defer the reset until the M4 is out of the MMIO handler.
     */
    if (level) {
        async_run_on_cpu(CPU(m->armv7m.cpu), z502_reset_m4,
                         RUN_ON_CPU_HOST_PTR(m));
    }
}

#endif
