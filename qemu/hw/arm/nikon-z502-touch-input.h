/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_TOUCH_INPUT_H
#define HW_ARM_NIKON_Z502_TOUCH_INPUT_H

#include "hw/arm/nikon-z502-touch.h"
#include "ui/input.h"

typedef struct Z502TouchInput {
    Z502Touch panel;
    Z502TouchPoint slots[Z502_TOUCH_FINGERS];
    bool down[Z502_TOUCH_FINGERS];
} Z502TouchInput;

/* This board, like the Z 6III, owns one machine-level input handler. */
static Z502TouchInput *z502_touch_input_owner;

static void z502_touch_input_event(DeviceState *dev, QemuConsole *src,
                                   InputEvent *evt)
{
    Z502TouchInput *input = z502_touch_input_owner;
    InputMultiTouchEvent *mtt = evt->u.mtt.data;
    int64_t slot = mtt->slot;
    int value;
    Z502TouchPoint *point;

    if (slot < 0 || slot >= Z502_TOUCH_FINGERS ||
        !z502_touch_ready(&input->panel)) {
        return;
    }
    point = &input->slots[slot];
    switch (mtt->type) {
    case INPUT_MULTI_TOUCH_TYPE_BEGIN:
    case INPUT_MULTI_TOUCH_TYPE_UPDATE:
        input->down[slot] = true;
        break;
    case INPUT_MULTI_TOUCH_TYPE_END:
    case INPUT_MULTI_TOUCH_TYPE_CANCEL:
        input->down[slot] = false;
        break;
    case INPUT_MULTI_TOUCH_TYPE_DATA:
        value = CLAMP(mtt->value, INPUT_EVENT_ABS_MIN, INPUT_EVENT_ABS_MAX);
        if (mtt->axis == INPUT_AXIS_X) {
            point->x = qemu_input_scale_axis(value, INPUT_EVENT_ABS_MIN,
                INPUT_EVENT_ABS_MAX, 0, Z502_TOUCH_WIDTH);
        } else if (mtt->axis == INPUT_AXIS_Y) {
            point->y = qemu_input_scale_axis(value, INPUT_EVENT_ABS_MIN,
                INPUT_EVENT_ABS_MAX, 0, Z502_TOUCH_HEIGHT);
        }
        break;
    default:
        break;
    }
}

static void z502_touch_input_sync(DeviceState *dev)
{
    Z502TouchInput *input = z502_touch_input_owner;
    Z502TouchFrame frame = { 0 };

    for (unsigned i = 0; i < Z502_TOUCH_FINGERS; i++) {
        if (input->down[i]) {
            frame.points[frame.count++] = input->slots[i];
        }
    }
    z502_touch_apply(&input->panel, &frame);
}

static const QemuInputHandler z502_touch_input_handler = {
    .name = "Nikon Z50II touch panel",
    .mask = INPUT_EVENT_MASK_MTT,
    .event = z502_touch_input_event,
    .sync = z502_touch_input_sync,
};

static void z502_touch_input_irq(void *opaque, bool level)
{
    z63_extint_set(opaque, Z502_TOUCH_INT_LINE, level);
}

static void z502_touch_input_init(Z502TouchInput *input, Z63ExtInt *extint)
{
    for (unsigned i = 0; i < Z502_TOUCH_FINGERS; i++) {
        input->slots[i].id = i;
    }
    z502_touch_init(&input->panel, z502_touch_input_irq, extint);
    z502_touch_input_owner = input;
    qemu_input_handler_activate(
        qemu_input_handler_register(NULL, &z502_touch_input_handler));
}

static void z502_touch_input_gpio(Z502TouchInput *input, unsigned port,
                                  uint16_t mask, uint16_t data)
{
    bool was_ready = z502_touch_ready(&input->panel);

    z502_touch_gpio(&input->panel, port, mask, data);
    if (was_ready && !z502_touch_ready(&input->panel)) {
        memset(input->down, 0, sizeof(input->down));
        for (unsigned i = 0; i < Z502_TOUCH_FINGERS; i++) {
            input->slots[i].x = input->slots[i].y = 0;
        }
    }
}

static bool z502_touch_input_set(Z502TouchInput *input, const char *text,
                                 Error **errp)
{
    Z502TouchFrame frame = { 0 };
    g_auto(GStrv) contacts = NULL;

    if (text && *text && strcmp(text, "up")) {
        contacts = g_strsplit(text, "+", -1);
        for (unsigned i = 0; contacts[i]; i++) {
            uint64_t x, y;
            const char *start = contacts[i];
            char *end;

            if (i == Z502_TOUCH_FINGERS || !g_ascii_isdigit(*start)) {
                goto invalid;
            }
            x = g_ascii_strtoull(start, &end, 10);
            if (x > Z502_TOUCH_WIDTH || *end != ':' ||
                !g_ascii_isdigit(end[1])) {
                goto invalid;
            }
            y = g_ascii_strtoull(end + 1, &end, 10);
            if (y > Z502_TOUCH_HEIGHT || *end) {
                goto invalid;
            }
            frame.points[frame.count++] = (Z502TouchPoint) { x, y, i };
        }
    }
    memset(input->down, 0, sizeof(input->down));
    z502_touch_apply(&input->panel, &frame);
    return true;

invalid:
    error_setg(errp, "touch: expected up or up to %u x:y contacts joined by + "
               "(0..%u, 0..%u)", Z502_TOUCH_FINGERS,
               Z502_TOUCH_WIDTH, Z502_TOUCH_HEIGHT);
    return false;
}

#endif /* HW_ARM_NIKON_Z502_TOUCH_INPUT_H */
