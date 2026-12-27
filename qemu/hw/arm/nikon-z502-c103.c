// SPDX-License-Identifier: GPL-2.0-or-later
/* Nikon Z50II C1.03. Based on WonderLantern/zf-qemu's nikon-zf.c. */
#include "qemu/osdep.h"
#include "hw/boards.h"
#include "qapi/error.h"
#include "qemu/error-report.h"
#include "qom/object.h"
#include "nikon-z502-inputs.h"
#include "nikon-z502-matrix.h"

static void (*parent_init)(MachineState *machine);

static void z502_init(MachineState *machine)
{
    Object *obj = OBJECT(machine);

    if (machine->smp.cpus != 4 || machine->smp.max_cpus != 5) {
        error_report("nikon-z502-c103 requires -smp 4,maxcpus=5");
        exit(EXIT_FAILURE);
    }
    if (object_property_get_bool(obj, "mcu-peer", &error_abort) ||
        object_property_get_bool(obj, "image-in-dram", &error_abort) ||
        object_property_get_bool(obj, "gfx-skip-unmodelled", &error_abort)) {
        error_report("nikon-z502-c103 forbids mcu-peer, image-in-dram "
                     "and gfx-skip-unmodelled");
        exit(EXIT_FAILURE);
    }
    z502_check_inputs(machine);
    parent_init(machine);
}

static void z502_instance_init(Object *obj)
{
    object_property_set_bool(obj, "image-in-dram", false, &error_abort);
    object_property_set_bool(obj, "mcu-peer", false, &error_abort);
    /*
     * Capture-sync request is EXPEED a3:12 to MCU PG8 (EXTI8).
     * MCU PD5 returns completion on a3:7 when configured as an output.
     */
    object_property_set_str(obj, "mcu-wires",
                            "B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7",
                            &error_abort);
    object_property_set_str(obj, "mcu-spi-peer", "1:0+4:1", &error_abort);
    object_property_set_str(obj, "mcu-pins", Z502_RELEASED_PINS, &error_abort);
}

static void z502_class_init(ObjectClass *oc, const void *data)
{
    MachineClass *mc = MACHINE_CLASS(oc);

    mc->desc = "Nikon Z50II C1.03 EXPEED 7 (experimental)";
    mc->max_cpus = 5;
    parent_init = mc->init;
    mc->init = z502_init;
}

static const TypeInfo z502_type = {
    .name = MACHINE_TYPE_NAME("nikon-z502-c103"),
    .parent = MACHINE_TYPE_NAME("nikon-z63"),
    .instance_init = z502_instance_init,
    .class_init = z502_class_init,
};

static void z502_register_types(void)
{
    type_register_static(&z502_type);
}
type_init(z502_register_types)
