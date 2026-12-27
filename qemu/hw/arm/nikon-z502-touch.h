/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef HW_ARM_NIKON_Z502_TOUCH_H
#define HW_ARM_NIKON_Z502_TOUCH_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

/* Z50II wiring and FT5x06-style transactions from the M2-2c specification. */
#define Z502_TOUCH_BANK       0
#define Z502_TOUCH_ADDRESS    0x38
#define Z502_TOUCH_INT_PORT   3
#define Z502_TOUCH_INT_LINE   14
#define Z502_TOUCH_POWER_PORT 7
#define Z502_TOUCH_POWER_BIT  10
#define Z502_TOUCH_RESET_PORT 3
#define Z502_TOUCH_RESET_BIT  0
#define Z502_TOUCH_WIDTH      720
#define Z502_TOUCH_HEIGHT     480
#define Z502_TOUCH_FINGERS    9
#define Z502_TOUCH_RECORD     6
#define Z502_TOUCH_BLOCK      128
#define Z502_TOUCH_TX_MAX     (6 + Z502_TOUCH_BLOCK)

typedef struct Z502TouchPoint {
    uint16_t x, y;
    uint8_t id;
} Z502TouchPoint;

typedef struct Z502TouchFrame {
    unsigned count;
    Z502TouchPoint points[Z502_TOUCH_FINGERS];
} Z502TouchFrame;

typedef struct Z502TouchSession {
    Z502TouchFrame latest, report;
    uint8_t records[Z502_TOUCH_FINGERS][Z502_TOUCH_RECORD];
    bool pending;

    bool selected, receive;
    unsigned tx_len, rx_pos;
    uint8_t tx[Z502_TOUCH_TX_MAX], reg;

    uint16_t config_status;
    uint32_t config_size, config_written;
    uint8_t config_xor;
} Z502TouchSession;

typedef struct Z502Touch {
    Z502TouchSession session;
    void (*irq)(void *opaque, bool level);
    void *opaque;
    bool powered, reset_released;
    uint64_t version_reads, health_reads, count_reads, records_read;
} Z502Touch;

static bool z502_touch_ready(const Z502Touch *t)
{
    return t->powered && t->reset_released;
}

static void z502_touch_clear(Z502Touch *t)
{
    memset(&t->session, 0, sizeof(t->session));
    t->irq(t->opaque, true);
}

static void z502_touch_init(Z502Touch *t, void (*irq)(void *, bool),
                            void *opaque)
{
    t->irq = irq;
    t->opaque = opaque;
    z502_touch_clear(t);
}

static void z502_touch_gpio(Z502Touch *t, unsigned port, uint16_t mask,
                            uint16_t data)
{
    bool was_ready = z502_touch_ready(t);

    if (port == Z502_TOUCH_POWER_PORT && (mask & (1u << Z502_TOUCH_POWER_BIT))) {
        t->powered = !!(data & (1u << Z502_TOUCH_POWER_BIT));
    }
    if (port == Z502_TOUCH_RESET_PORT && (mask & (1u << Z502_TOUCH_RESET_BIT))) {
        t->reset_released = !!(data & (1u << Z502_TOUCH_RESET_BIT));
    }
    if (was_ready && !z502_touch_ready(t)) {
        z502_touch_clear(t);
    }
}

static bool z502_touch_same_frame(const Z502TouchFrame *a,
                                  const Z502TouchFrame *b)
{
    if (a->count != b->count) {
        return false;
    }
    for (unsigned i = 0; i < a->count; i++) {
        const Z502TouchPoint *p = &a->points[i], *q = &b->points[i];

        if (p->x != q->x || p->y != q->y || p->id != q->id) {
            return false;
        }
    }
    return true;
}

/* Hold the first unread frame stable across the 0x02 and 0x03 transfers.
 * Coalesce further motion, but keep an unread press ahead of its release. */
static void z502_touch_publish(Z502Touch *t)
{
    Z502TouchSession *s = &t->session;
    unsigned previous = 0;

    if (s->pending || z502_touch_same_frame(&s->latest, &s->report)) {
        return;
    }
    for (unsigned i = 0; i < s->report.count; i++) {
        previous |= 1u << s->report.points[i].id;
    }
    s->report = s->latest;
    for (unsigned i = 0; i < s->report.count; i++) {
        const Z502TouchPoint *p = &s->report.points[i];
        uint8_t *record = s->records[i];
        unsigned event = (previous & (1u << p->id)) ? 2 : 0;

        record[0] = (event << 6) | (p->x >> 8);
        record[1] = p->x;
        record[2] = (p->id << 4) | (p->y >> 8);
        record[3] = p->y;
        /* DECLARED: a fixed nonzero weight for synthetic QEMU contacts. */
        record[4] = 1;
        record[5] = 0;
    }
    s->pending = true;
    t->irq(t->opaque, false);
}

static void z502_touch_apply(Z502Touch *t, const Z502TouchFrame *frame)
{
    if (z502_touch_ready(t)) {
        t->session.latest = *frame;
        z502_touch_publish(t);
    }
}

static void z502_touch_ack_report(Z502Touch *t)
{
    if (t->session.pending) {
        t->session.pending = false;
        t->irq(t->opaque, true);
        z502_touch_publish(t);
    }
}

/* Configuration writes are volatile. The only image data the protocol
 * needs back is the XOR, so there is no backing store or host file I/O. */
static void z502_touch_config_write(Z502TouchSession *s)
{
    const uint8_t *tx = s->tx;
    unsigned len = s->tx_len;

    switch (s->reg) {
    case 0x61:
        if (len == 1) {
            s->config_status = 0xf0aa;
            s->config_size = s->config_written = 0;
            s->config_xor = 0;
        }
        break;
    case 0xb0:
        if (len == 4) {
            s->config_size = (tx[1] << 16) | (tx[2] << 8) | tx[3];
        }
        break;
    case 0xbf:
        if (len >= 6 && len <= sizeof(s->tx)) {
            unsigned offset = (tx[1] << 16) | (tx[2] << 8) | tx[3];
            unsigned size = (tx[4] << 8) | tx[5];

            if (size == len - 6 && offset == s->config_written &&
                offset + size <= s->config_size) {
                for (unsigned i = 6; i < len; i++) {
                    s->config_xor ^= tx[i];
                }
                s->config_written += size;
                s->config_status = 0x1000 | ((offset / Z502_TOUCH_BLOCK) & 0xff);
            }
        }
        break;
    case 0x65:
        if (len == 6 && s->config_written == s->config_size &&
            tx[1] == 0 && tx[2] == 0 && tx[3] == 0 &&
            ((tx[4] << 8) | tx[5]) == (uint16_t)s->config_size) {
            s->config_status = 0xf055;
        }
        break;
    default:
        break;
    }
}

static void z502_touch_finish_write(Z502Touch *t)
{
    Z502TouchSession *s = &t->session;

    if (s->tx_len == 0) {
        return;
    }
    s->reg = s->tx[0];
    if (s->reg == 0x07 && s->tx_len == 1) {
        z502_touch_clear(t);
    } else {
        z502_touch_config_write(s);
        /* Keep the command bytes for EB/90 validation at the next read. */
    }
}

static void z502_touch_finish_transfer(Z502Touch *t)
{
    Z502TouchSession *s = &t->session;

    if (!s->selected) {
        return;
    }
    if (!s->receive) {
        z502_touch_finish_write(t);
    } else if ((s->reg == 0x02 && s->rx_pos && s->report.count == 0) ||
               (s->reg == 0x03 && s->report.count &&
                s->rx_pos >= s->report.count * Z502_TOUCH_RECORD)) {
        z502_touch_ack_report(t);
    }
}

static bool z502_touch_start(Z502Touch *t, bool receive)
{
    Z502TouchSession *s = &t->session;

    if (!z502_touch_ready(t)) {
        return false;
    }
    z502_touch_finish_transfer(t);
    s->selected = true;
    s->receive = receive;
    s->rx_pos = 0;
    if (!receive) {
        s->tx_len = 0;
    }
    return true;
}

static bool z502_touch_write(Z502Touch *t, uint8_t byte)
{
    Z502TouchSession *s = &t->session;

    if (!s->selected || s->receive) {
        return false;
    }
    if (s->tx_len < sizeof(s->tx)) {
        s->tx[s->tx_len++] = byte;
    } else {
        s->tx_len = sizeof(s->tx) + 1;
    }
    return true;
}

static bool z502_touch_read(Z502Touch *t, uint8_t *byte)
{
    static const uint8_t config_handshake[] = { 0xeb, 0xaa, 0x08 };
    Z502TouchSession *s = &t->session;
    unsigned pos;

    if (!s->selected || !s->receive) {
        return false;
    }
    pos = s->rx_pos++;
    *byte = 0;
    switch (s->reg) {
    case 0xa6:
        if (pos == 0) {
            *byte = 0x04;
            t->version_reads++;
        }
        break;
    case 0x8a:
        if (pos == 0) {
            *byte = 0xaa;
            t->health_reads++;
        }
        break;
    case 0x02:
        if (pos == 0) {
            *byte = s->report.count;
            t->count_reads++;
        }
        break;
    case 0x03:
        if (pos < s->report.count * Z502_TOUCH_RECORD) {
            *byte = s->records[pos / Z502_TOUCH_RECORD][pos % Z502_TOUCH_RECORD];
            if ((pos + 1) % Z502_TOUCH_RECORD == 0) {
                t->records_read++;
            }
        }
        break;
    case 0xeb:
        if (s->tx_len == 3 && s->tx[1] == 0xaa && s->tx[2] == 0x09 &&
            pos < sizeof(config_handshake)) {
            *byte = config_handshake[pos];
        }
        break;
    case 0x90:
        if (s->tx_len == 4 && !s->tx[1] && !s->tx[2] && !s->tx[3]) {
            *byte = pos == 0 ? 0x54 : pos == 1 ? 0x2c : 0;
        }
        break;
    case 0x6a:
        if (pos < 2) {
            *byte = s->config_status >> (8 * (1 - pos));
        }
        break;
    case 0x66:
        if (pos == 0) {
            *byte = s->config_xor;
        }
        break;
    default:
        break;
    }
    return true;
}

static void z502_touch_stop(Z502Touch *t)
{
    z502_touch_finish_transfer(t);
    t->session.selected = false;
}

#endif /* HW_ARM_NIKON_Z502_TOUCH_H */
