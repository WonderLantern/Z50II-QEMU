/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Read-only C1.03 TCG trace, no guest state edits. */
#include <glib.h>
#include <stdio.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
static struct qemu_plugin_register *regs[4][31];

static void init(qemu_plugin_id_t id, unsigned cpu)
{
    if (cpu >= 4) {
        return;
    }
    GArray *list = qemu_plugin_get_registers();
    for (unsigned i = 0; i < list->len; i++) {
        qemu_plugin_reg_descriptor d = g_array_index(list, qemu_plugin_reg_descriptor, i);
        unsigned n;
        if (sscanf(d.name, "x%u", &n) == 1 && n < 31) {
            regs[cpu][n] = d.handle;
        }
    }
    g_array_free(list, TRUE);
}

static uint64_t reg(unsigned cpu, unsigned n)
{
    GByteArray *b = g_byte_array_new();
    uint64_t v = 0;
    if (regs[cpu][n] && qemu_plugin_read_register(regs[cpu][n], b) == 8) {
        memcpy(&v, b->data, 8);
    }
    g_byte_array_unref(b);
    return GUINT64_FROM_LE(v);
}

static void dump(GString *s, const char *key, uint64_t addr, size_t size)
{
    GByteArray *b = g_byte_array_new();
    g_string_append_printf(s, " %s@%lx=", key, (unsigned long)addr);
    if (addr && qemu_plugin_read_memory_vaddr(addr, b, size)) {
        for (unsigned i = 0; i < b->len; i++) {
            g_string_append_printf(s, "%02x", b->data[i]);
        }
    } else {
        g_string_append(s, "unreadable");
    }
    g_byte_array_unref(b);
}

static void observe(unsigned cpu, void *arg)
{
    if (cpu >= 4) {
        return;
    }
    uintptr_t pc = (uintptr_t)arg;
    GString *s = g_string_new(NULL);
    g_string_append_printf(s, "M7 cpu=%u pc=%lx lr=%lx", cpu, pc, reg(cpu, 30));
    if (pc == 0x40c71cc8) {
        dump(s, "ctx", reg(cpu, 0), 4);
        dump(s, "desc", reg(cpu, 1), 0x5c);
    } else if (pc == 0x40c414b8) {
        dump(s, "enc", reg(cpu, 0), 0x28);
    } else if (pc == 0x410366bc) {
        dump(s, "size", reg(cpu, 19), 0x6c);
    } else {
        g_string_append_printf(s, " x0=%lx x1=%lx x2=%lx", reg(cpu, 0), reg(cpu, 1), reg(cpu, 2));
    }
    if (pc != 0x410366bc) {
        dump(s, "rec6", 0xa02980f40, 8);
        dump(s, "rec6_tail", 0xa029810dc, 0x78);
        dump(s, "copy", 0xa04946c28, 0x94);
    }
    fprintf(stderr, "%s\n", s->str);
    g_string_free(s, TRUE);
}

static void store(unsigned cpu, qemu_plugin_meminfo_t info, uint64_t addr, void *arg)
{
    if (addr >= 0x15640000 && addr < 0x15662000 && qemu_plugin_mem_size_shift(info) == 2) {
        fprintf(stderr, "M7 cpu=%u pc=%lx addr=%lx value=%08x\n", cpu, (uintptr_t)arg,
                addr, qemu_plugin_mem_get_value(info).data.u32);
    }
}

static void translate(qemu_plugin_id_t id, struct qemu_plugin_tb *tb)
{
    for (size_t i = 0; i < qemu_plugin_tb_n_insns(tb); i++) {
        struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
        uintptr_t pc = qemu_plugin_insn_vaddr(insn);
        /* The stock frame task waits for three receipts at 40e54db8. */
        if (pc == 0x40e552e8 || pc == 0x40e55948 || pc == 0x40e55710 ||
            pc == 0x40e54dd4 || pc == 0x40c30338 ||
            pc == 0x40c71cc8 || pc == 0x40c414b8 || pc == 0x410366bc ||
            pc == 0x40e46678 || pc == 0x40cc552c || pc == 0x40c26e08 || pc == 0x40c26e18 || pc == 0x410816b8) {
            qemu_plugin_register_vcpu_insn_exec_cb(insn, observe, QEMU_PLUGIN_CB_R_REGS, (void *)pc);
        }
        if (pc >= 0x40c71cc8 && pc < 0x40c74af8) {
            qemu_plugin_register_vcpu_mem_cb(insn, store, QEMU_PLUGIN_CB_NO_REGS,
                                             QEMU_PLUGIN_MEM_W, (void *)pc);
        }
    }
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info,
                                          int argc, char **argv)
{
    qemu_plugin_register_vcpu_init_cb(id, init);
    qemu_plugin_register_vcpu_tb_trans_cb(id, translate);
    return 0;
}
