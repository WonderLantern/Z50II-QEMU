/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_INPUTS_H
#define HW_ARM_NIKON_Z502_INPUTS_H

/* Size checks only. tools/verify_inputs.py owns the C1.03 fingerprints. */
static void z502_require_image(const char *name, const char *path, int64_t size)
{
    struct stat st;

    if (!path || !*path || stat(path, &st) || !S_ISREG(st.st_mode) ||
        st.st_size != size) {
        error_report("nikon-z502-c103 requires %s (%" PRId64 " bytes)",
                     name, size);
        exit(EXIT_FAILURE);
    }
}

static void z502_check_inputs(MachineState *machine)
{
    Object *obj = OBJECT(machine);
    g_autofree char *ex = object_property_get_str(obj, "mcu-image",
                                                 &error_abort);
    g_autofree char *loader = object_property_get_str(obj, "loader",
                                                     &error_abort);
    g_autofree char *user = object_property_get_str(obj, "snor-user",
                                                   &error_abort);

    z502_require_image("mcu-image", ex, 0x80000);
    z502_require_image("loader", loader, 0x160000);
    z502_require_image("snor-user", user, 0x2680000);
    z502_require_image("-bios", machine->firmware, 80017781);
}

#endif
