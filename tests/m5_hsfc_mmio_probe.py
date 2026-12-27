#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only C1.03 HSFC MMIO & event-wait TCG probe for stock C15/C30.

Compiles a lightweight temporary TCG plugin (in the local run directory) that
records accesses to 0x1508/0x150c/0x150d/0x151x/0x152c/0x1530/0x154x/0x15e2,
key capture/ISR entries, and TOPPERS event waits/timeouts across half-press,
full-press, and post-release without modifying guest RAM or firmware.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import m3_lens_sd_lv as lv
import m5_stock_c15_live as c15
from sd_export import export

PLUGIN_C = r"""
#include <glib.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

#define MAX_VCPUS 16
#define MAX_SEQ_EVENTS 2400

enum { ARCH_UNKNOWN, ARCH_A53, ARCH_M4 };

typedef struct CallHook {
    uint64_t pc;
    const char *name;
    bool is_ret_check;
    bool is_ev_api;
} CallHook;

static const CallHook call_hooks[] = {
    { 0x40c201c8, "eng150c_ctrl",    false, false },
    { 0x40caf908, "eng150c_irq_map", false, false },
    { 0x40cafb10, "eng150c_start",   false, false },
    { 0x40cafc50, "eng150c_stop",    false, false },
    { 0x40cb0770, "eng150c_cmd",     false, false },
    { 0x40cb07e4, "eng150c_apply",   false, false },
    { 0x40c1fd64, "isr_106_150c",    false, false },
    { 0x40c30ee0, "isr_10b_tenc",    false, false },
    { 0x40c306f4, "isr_10c_tdec",    false, false },
    { 0x40cbffbc, "tdec_worker",     false, false },
    { 0x40cc0560, "tenc_worker",     false, false },
    { 0x40cc0864, "tenc_buf_set",    false, false },
    { 0x40e744e8, "frame_alloc",     false, false },
    { 0x40e745c8, "frame_handoff",   false, false },
    { 0x40e52c74, "tdec_start",      false, false },
    { 0x40e728a8, "tdec_cb",         false, false },
    { 0x406d42ac, "card_write",      false, false },
    { 0x40e6f164, "card_task",       false, false },
    { 0x40e6fc28, "a2_rel_entry",    false, false },
    { 0x40e6fd14, "a2_release",      false, false },
    { 0x40e80548, "cap_err_log",     false, false },
    { 0x40d309b4, "ev_set",          false, true  },
    { 0x40d30b7c, "ev_wait_and",     false, true  },
    { 0x40d30a8c, "ev_wait_or",      false, true  },
    { 0x40cb08f0, "ret_cb08ec",      true,  false },
    { 0x40cafdf8, "ret_cafdf4",      true,  false },
    { 0x40e74710, "ret_e7470c",      true,  false },
    { 0x40e74598, "ret_e74594",      true,  false },
};

typedef struct Vcpu {
    int arch;
    struct qemu_plugin_register *x[4];
    struct qemu_plugin_register *lr;
} Vcpu;

typedef struct AggEntry {
    char key[96];
    uint64_t count;
    uint64_t first_val;
    uint64_t last_val;
    uint64_t last_pc;
    uint64_t addr;
    uint32_t is_write;
    char phase[16];
} AggEntry;

static Vcpu vcpus[MAX_VCPUS];
static GMutex lock;
static FILE *out;
static GHashTable *agg_map;
static char phase_path[512];
static char cur_phase[16] = "boot";
static gint g_active;
static int64_t last_phase_check;
static int64_t t0;
static uint64_t seq_events;
static uint64_t mem_cb_total;
static uint64_t mem_cb_ha_null;
static uint64_t mem_cb_is_io;
static uint64_t mem_cb_dbg_logged;

static uint64_t read_reg(struct qemu_plugin_register *r)
{
    g_autoptr(GByteArray) buf = g_byte_array_new();
    uint64_t v = 0;
    if (!r) {
        return 0;
    }
    int n = qemu_plugin_read_register(r, buf);
    if (n > 0) {
        memcpy(&v, buf->data, MIN((size_t)n, sizeof(v)));
    }
    return v;
}

static void refresh_phase_locked(void)
{
    if (!phase_path[0]) {
        return;
    }
    int64_t now = g_get_monotonic_time();
    if (now - last_phase_check < 50000) {
        return;
    }
    last_phase_check = now;
    FILE *fp = fopen(phase_path, "r");
    if (!fp) {
        return;
    }
    char tmp[16] = "";
    if (fgets(tmp, sizeof(tmp), fp)) {
        tmp[strcspn(tmp, "\r\n ")] = '\0';
        if (tmp[0] && strcmp(tmp, cur_phase) != 0) {
            g_strlcpy(cur_phase, tmp, sizeof(cur_phase));
            bool act = strcmp(cur_phase, "half") == 0 ||
                       strcmp(cur_phase, "full") == 0 ||
                       strcmp(cur_phase, "post") == 0 ||
                       strcmp(cur_phase, "pre") == 0;
            g_atomic_int_set(&g_active, act ? 1 : 0);
            fprintf(out, "PHASE %" PRId64 " %s\n", now - t0, cur_phase);
        }
    }
    fclose(fp);
}

static bool active_phase(void)
{
    return strcmp(cur_phase, "half") == 0 ||
           strcmp(cur_phase, "full") == 0 ||
           strcmp(cur_phase, "post") == 0 ||
           strcmp(cur_phase, "pre") == 0;
}

static bool watched_mmio(uint64_t p)
{
    if ((p >= 0x15080000ULL && p < 0x15090000ULL) ||
        (p >= 0x150c0000ULL && p < 0x150e0000ULL) ||
        (p >= 0x15100000ULL && p < 0x15200000ULL) ||
        (p >= 0x152c0000ULL && p < 0x152e0000ULL) ||
        (p >= 0x15300000ULL && p < 0x15310000ULL) ||
        (p >= 0x15400000ULL && p < 0x15460000ULL) ||
        (p >= 0x15e20000ULL && p < 0x15e40000ULL)) {
        return true;
    }
    return false;
}

static bool watched_flag(uint64_t f)
{
    return f == 0x0a0302cb60ULL || f == 0x0a03caa8e8ULL ||
           f == 0x0a03caa924ULL || f == 0x0a03caa8f4ULL;
}

static uint64_t mem_val_u64(qemu_plugin_mem_value v)
{
    switch (v.type) {
    case QEMU_PLUGIN_MEM_VALUE_U8:   return v.data.u8;
    case QEMU_PLUGIN_MEM_VALUE_U16:  return v.data.u16;
    case QEMU_PLUGIN_MEM_VALUE_U32:  return v.data.u32;
    case QEMU_PLUGIN_MEM_VALUE_U64:  return v.data.u64;
    case QEMU_PLUGIN_MEM_VALUE_U128: return v.data.u128.low;
    default: return 0;
    }
}

static void mem_cb(unsigned int idx, qemu_plugin_meminfo_t info,
                   uint64_t vaddr, void *udata)
{
    if (!g_atomic_int_get(&g_active) || idx >= MAX_VCPUS || vcpus[idx].arch != ARCH_A53) {
        return;
    }
    uint64_t pc = (uint64_t)(uintptr_t)udata;
    struct qemu_plugin_hwaddr *ha = qemu_plugin_get_hwaddr(info, vaddr);
    bool is_io = ha ? qemu_plugin_hwaddr_is_io(ha) : false;
    uint64_t paddr = ha ? qemu_plugin_hwaddr_phys_addr(ha) : 0;
    uint64_t addr = 0;
    if (watched_mmio(paddr)) {
        addr = paddr;
    } else if (watched_mmio(vaddr)) {
        addr = vaddr;
    }
    if (!addr && !is_io && pc != 0x40c201e0ULL) {
        return;
    }
    bool is_w = qemu_plugin_mem_is_store(info);
    uint64_t val = mem_val_u64(qemu_plugin_mem_get_value(info));

    g_mutex_lock(&lock);
    refresh_phase_locked();
    if (!active_phase()) {
        g_mutex_unlock(&lock);
        return;
    }
    mem_cb_total++;
    if (!ha) {
        mem_cb_ha_null++;
    }
    if (is_io) {
        mem_cb_is_io++;
    }
    if (mem_cb_dbg_logged < 16 && (is_io || pc == 0x40c201e0ULL || addr)) {
        fprintf(out, "DBGMMIO %s cpu%u %c v=0x%" PRIx64 " p=0x%" PRIx64
                " io=%d val=0x%" PRIx64 " pc=0x%" PRIx64 "\n",
                cur_phase, idx, is_w ? 'W' : 'R', vaddr, paddr,
                is_io ? 1 : 0, val, pc);
        mem_cb_dbg_logged++;
    }
    if (!addr) {
        g_mutex_unlock(&lock);
        return;
    }
    char key[96];
    snprintf(key, sizeof(key), "%s|%c|%08" PRIx64 "|%08" PRIx64,
             cur_phase, is_w ? 'W' : 'R', addr, pc);
    AggEntry *e = g_hash_table_lookup(agg_map, key);
    bool changed = false;
    if (!e) {
        if (g_hash_table_size(agg_map) < 4096) {
            e = g_new0(AggEntry, 1);
            g_strlcpy(e->key, key, sizeof(e->key));
            g_strlcpy(e->phase, cur_phase, sizeof(e->phase));
            e->addr = addr;
            e->last_pc = pc;
            e->is_write = is_w ? 1 : 0;
            e->first_val = val;
            e->last_val = val;
            e->count = 1;
            g_hash_table_insert(agg_map, e->key, e);
            changed = true;
        }
    } else {
        changed = (e->last_val != val);
        e->last_val = val;
        e->count++;
    }
    if (is_w && (changed || (e && e->count <= 2)) && seq_events < MAX_SEQ_EVENTS) {
        fprintf(out, "MMIO %" PRId64 " %s cpu%u W 0x%" PRIx64 "=0x%" PRIx64
                " pc=0x%" PRIx64 "\n",
                g_get_monotonic_time() - t0, cur_phase, idx, addr, val, pc);
        seq_events++;
    }
    g_mutex_unlock(&lock);
}

static void call_cb(unsigned int idx, void *udata)
{
    const CallHook *h = udata;
    if (idx >= MAX_VCPUS || vcpus[idx].arch != ARCH_A53) {
        return;
    }
    uint64_t a0 = read_reg(vcpus[idx].x[0]);
    uint64_t a1 = read_reg(vcpus[idx].x[1]);
    uint64_t a2 = read_reg(vcpus[idx].x[2]);
    uint64_t a3 = read_reg(vcpus[idx].x[3]);
    uint64_t lr = read_reg(vcpus[idx].lr);

    if (h->is_ev_api && !watched_flag(a0)) {
        return;
    }
    g_mutex_lock(&lock);
    refresh_phase_locked();
    if (!active_phase()) {
        /* Still record critical starts/stops/frame handoffs even in boot/menu */
        if (strcmp(h->name, "eng150c_ctrl") != 0 &&
            strcmp(h->name, "frame_handoff") != 0 &&
            strcmp(h->name, "tdec_start") != 0 &&
            strcmp(h->name, "card_write") != 0 &&
            strcmp(h->name, "a2_release") != 0) {
            g_mutex_unlock(&lock);
            return;
        }
        if (strcmp(h->name, "eng150c_ctrl") == 0 && (a1 & 0xc000) == 0) {
            g_mutex_unlock(&lock);
            return;
        }
    }
    if (seq_events < MAX_SEQ_EVENTS || h->is_ret_check ||
        strcmp(h->name, "eng150c_ctrl") == 0 ||
        strcmp(h->name, "cap_err_log") == 0) {
        fprintf(out, "%s %" PRId64 " %s cpu%u %s pc=0x%" PRIx64
                " x0=0x%" PRIx64 " x1=0x%" PRIx64 " x2=0x%" PRIx64
                " x3=0x%" PRIx64 " lr=0x%" PRIx64 "\n",
                h->is_ret_check ? "RET" : "CALL",
                g_get_monotonic_time() - t0, cur_phase, idx, h->name, h->pc,
                a0, a1, a2, a3, lr);
        seq_events++;
    }
    g_mutex_unlock(&lock);
}

static void vcpu_init(qemu_plugin_id_t id, unsigned int idx)
{
    g_autoptr(GArray) regs = qemu_plugin_get_registers();
    if (idx >= MAX_VCPUS) {
        return;
    }
    Vcpu *v = &vcpus[idx];
    for (guint i = 0; i < regs->len; i++) {
        qemu_plugin_reg_descriptor *d =
            &g_array_index(regs, qemu_plugin_reg_descriptor, i);
        for (int k = 0; k < 4; k++) {
            char xn[4];
            snprintf(xn, sizeof(xn), "x%d", k);
            if (!strcmp(d->name, xn)) {
                v->x[k] = d->handle;
                v->arch = ARCH_A53;
            }
        }
        if (!strcmp(d->name, "x30")) {
            v->lr = d->handle;
        }
    }
}

static void tb_trans(qemu_plugin_id_t id, struct qemu_plugin_tb *tb)
{
    size_t n = qemu_plugin_tb_n_insns(tb);
    for (size_t i = 0; i < n; i++) {
        struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
        uint64_t pc = qemu_plugin_insn_vaddr(insn);
        for (size_t k = 0; k < G_N_ELEMENTS(call_hooks); k++) {
            if (call_hooks[k].pc == pc) {
                qemu_plugin_register_vcpu_insn_exec_cb(
                    insn, call_cb, QEMU_PLUGIN_CB_R_REGS,
                    (void *)&call_hooks[k]);
            }
        }
        if (pc >= 0x40c00000ULL && pc < 0x40e80000ULL) {
            qemu_plugin_register_vcpu_mem_cb(
                insn, mem_cb, QEMU_PLUGIN_CB_NO_REGS,
                QEMU_PLUGIN_MEM_RW, (void *)(uintptr_t)pc);
        }
    }
}

static void dump_agg(gpointer key, gpointer value, gpointer user_data)
{
    AggEntry *e = value;
    fprintf(out, "AGG %s %c 0x%" PRIx64 " pc=0x%" PRIx64
            " count=%" PRIu64 " first=0x%" PRIx64 " last=0x%" PRIx64 "\n",
            e->phase, e->is_write ? 'W' : 'R', e->addr, e->last_pc,
            e->count, e->first_val, e->last_val);
}

static void at_exit(qemu_plugin_id_t id, void *p)
{
    g_mutex_lock(&lock);
    g_hash_table_foreach(agg_map, dump_agg, NULL);
    fprintf(out, "END seq_events=%" PRIu64 " agg_entries=%u"
            " mem_total=%" PRIu64 " mem_ha_null=%" PRIu64
            " mem_is_io=%" PRIu64 "\n",
            seq_events, g_hash_table_size(agg_map),
            mem_cb_total, mem_cb_ha_null, mem_cb_is_io);
    if (out && out != stderr) {
        fclose(out);
    }
    g_hash_table_destroy(agg_map);
    g_mutex_unlock(&lock);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,
                                           const qemu_info_t *info,
                                           int argc, char **argv)
{
    const char *path = NULL;
    for (int i = 0; i < argc; i++) {
        if (g_str_has_prefix(argv[i], "out=")) {
            path = argv[i] + 4;
        } else if (g_str_has_prefix(argv[i], "phase=")) {
            g_strlcpy(phase_path, argv[i] + 6, sizeof(phase_path));
        }
    }
    out = path ? fopen(path, "w") : stderr;
    if (!out) {
        return -1;
    }
    setvbuf(out, NULL, _IOLBF, 0);
    agg_map = g_hash_table_new_full(g_str_hash, g_str_equal, NULL, g_free);
    t0 = g_get_monotonic_time();
    fprintf(out, "# hsfc_mmio_trace loaded\n");
    qemu_plugin_register_vcpu_init_cb(id, vcpu_init);
    qemu_plugin_register_vcpu_tb_trans_cb(id, tb_trans);
    qemu_plugin_register_atexit_cb(id, at_exit, NULL);
    return 0;
}
"""


def compile_plugin(out_dir: Path) -> Path:
    src = out_dir / "hsfc_mmio_trace.c"
    so = out_dir / "hsfc_mmio_trace.so"
    src.write_text(PLUGIN_C, encoding="utf-8")
    inc = lv.ROOT.parent / "qemu-10.2.4/include/qemu"
    if not inc.exists():
        raise FileNotFoundError(f"Missing qemu-plugin.h include dir: {inc}")
    cflags = subprocess.check_output(["pkg-config", "--cflags", "glib-2.0"], text=True).split()
    libs = subprocess.check_output(["pkg-config", "--libs", "glib-2.0"], text=True).split()
    cmd = ["gcc", "-Wall", "-O2", "-shared", "-fPIC", f"-I{inc}", *cflags,
           str(src), "-o", str(so), *libs]
    subprocess.run(cmd, check=True)
    return so


def block_name(addr: int) -> str:
    if 0x15080000 <= addr < 0x15090000:
        return "1508_event"
    if 0x150c0000 <= addr < 0x150d0000:
        return "150c_core"
    if 0x150d0000 <= addr < 0x150e0000:
        return "150d"
    if 0x15100000 <= addr < 0x15200000:
        return f"15{addr >> 16 & 0xff:02x}"
    if 0x152c0000 <= addr < 0x152e0000:
        return f"15{addr >> 16 & 0xff:02x}_tenc"
    if 0x15300000 <= addr < 0x15310000:
        return "1530_tdec"
    if 0x15400000 <= addr < 0x15460000:
        return f"15{addr >> 16 & 0xff:02x}"
    if 0x15e20000 <= addr < 0x15e40000:
        return "15e2_jpeg"
    return f"{addr >> 16:04x}"


def parse_trace(log_path: Path) -> dict:
    calls = Counter()
    calls_by_phase: dict[str, Counter] = {}
    mmio_blocks = Counter()
    mmio_writes = []
    agg_rows = []
    timeouts = []
    ev_events = Counter()
    eng150c_ctrls = []
    err_logs = []

    line_re = re.compile(
        r"^(CALL|RET)\s+\d+\s+(\S+)\s+cpu\d+\s+(\S+)\s+pc=(0x[0-9a-f]+)\s+"
        r"x0=(0x[0-9a-f]+)\s+x1=(0x[0-9a-f]+)\s+x2=(0x[0-9a-f]+)\s+"
        r"x3=(0x[0-9a-f]+)\s+lr=(0x[0-9a-f]+)$"
    )
    mmio_re = re.compile(
        r"^MMIO\s+\d+\s+(\S+)\s+cpu\d+\s+(W)\s+(0x[0-9a-f]+)=(0x[0-9a-f]+)\s+pc=(0x[0-9a-f]+)$"
    )
    agg_re = re.compile(
        r"^AGG\s+(\S+)\s+([RW])\s+(0x[0-9a-f]+)\s+pc=(0x[0-9a-f]+)\s+"
        r"count=(\d+)\s+first=(0x[0-9a-f]+)\s+last=(0x[0-9a-f]+)$"
    )

    for raw in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = line_re.match(raw)
        if m:
            kind, phase, name, pc, x0, x1, x2, x3, lr = m.groups()
            calls[name] += 1
            calls_by_phase.setdefault(phase, Counter())[name] += 1
            if name == "eng150c_ctrl":
                eng150c_ctrls.append({"phase": phase, "x1": x1, "x2": x2, "lr": lr})
            elif name in ("ev_set", "ev_wait_and", "ev_wait_or"):
                ev_events[f"{phase}:{name}:{x0}:{x1}"] += 1
            elif kind == "RET":
                if int(x0, 16) == 0:
                    timeouts.append({"phase": phase, "site": name, "pc": pc, "x0": x0})
            elif name == "cap_err_log":
                err_logs.append({"phase": phase, "x0": x0, "x1": x1, "x2": x2, "lr": lr})
            continue
        m = mmio_re.match(raw)
        if m:
            phase, rw, addr_s, val_s, pc = m.groups()
            addr = int(addr_s, 16)
            mmio_blocks[f"{phase}:{block_name(addr)}:W"] += 1
            if len(mmio_writes) < 200:
                mmio_writes.append({"phase": phase, "block": block_name(addr),
                                    "addr": addr_s, "val": val_s, "pc": pc})
            continue
        m = agg_re.match(raw)
        if m:
            phase, rw, addr_s, pc, cnt_s, first_s, last_s = m.groups()
            addr = int(addr_s, 16)
            agg_rows.append({
                "phase": phase, "rw": rw, "block": block_name(addr),
                "addr": addr_s, "pc": pc, "count": int(cnt_s),
                "first": first_s, "last": last_s,
            })

    target_blocks = {}
    for row in agg_rows:
        b = row["block"]
        entry = target_blocks.setdefault(b, {"reads": 0, "writes": 0, "unique_regs": set(), "pcs": set()})
        if row["rw"] == "R":
            entry["reads"] += row["count"]
        else:
            entry["writes"] += row["count"]
        entry["unique_regs"].add(row["addr"])
        entry["pcs"].add(row["pc"])

    blocks_summary = {
        k: {
            "reads": v["reads"],
            "writes": v["writes"],
            "unique_regs": len(v["unique_regs"]),
            "sample_pcs": sorted(v["pcs"])[:8],
        }
        for k, v in sorted(target_blocks.items())
    }

    return {
        "call_counts": dict(sorted(calls.items())),
        "calls_by_phase": {p: dict(sorted(c.items())) for p, c in sorted(calls_by_phase.items())},
        "eng150c_ctrl_hits": eng150c_ctrls,
        "event_ops": dict(sorted(ev_events.items())),
        "wait_timeouts": timeouts,
        "cap_err_logs": err_logs,
        "mmio_blocks": blocks_summary,
        "sample_writes": mmio_writes[:120],
        "agg_count": len(agg_rows),
    }


def set_phase(phase_file: Path, name: str) -> None:
    phase_file.write_text(name + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sd-seed", type=Path, required=True)
    parser.add_argument("--nand-seed", type=Path, required=True)
    parser.add_argument("--qemu", type=Path, default=None)
    parser.add_argument("--mode", choices=("C15", "C30"), default="C15")
    parser.add_argument("--post-secs", type=float, default=12.0)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    parent = lv.ROOT / ".local/runs/m5-hsfc-probe"
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=f"{args.mode}-probe-", dir=parent))
    card, nand = run / "card.img", run / "nand.img"
    phase_file = run / "phase.txt"
    trace_log = run / "hsfc_trace.log"
    set_phase(phase_file, "boot")

    qemu_bin = args.qemu if args.qemu else lv.QEMU
    qemu_img = qemu_bin.with_name("qemu-img")
    if not qemu_img.exists():
        qemu_img = lv.QEMU.with_name("qemu-img")
    subprocess.run([qemu_img, "convert", "-f", "raw", "-O", "raw", "-S", "4k",
                    args.sd_seed, card], check=True)
    lv.inspect_card(card)
    shutil.copyfile(args.nand_seed, nand)
    plugin_so = compile_plugin(run)

    machine, bios = lv.verified_images()
    machine += ",mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7"
    bayer = lv.make_dx_fixture(run)

    orig_command = lv.command
    def patched_command(*cargs, **ckwargs):
        cmd = orig_command(*cargs, **ckwargs)
        if args.qemu:
            cmd[0] = str(qemu_bin)
        cmd.extend(["-plugin", f"{plugin_so},out={trace_log},phase={phase_file}"])
        return cmd

    lv.command = patched_command
    snapshots = {}
    try:
        with lv.camera(machine, bios, nand, bayer, card, run / "cam") as m:
            lv.boot(m, run, bayer, 90)
            c15.configure(m, run, args.mode)
            snapshots["ready"] = c15.snapshot(m, run, "ready")

            set_phase(phase_file, "pre")
            time.sleep(0.3)
            set_phase(phase_file, "half")
            m.keys("half")
            lv.watch(m, run / "green.ppm", lambda _, p: c15.indicator(p) == c15.GREEN, 12)
            start = c15.state(m, c15.CHANNEL)
            deadline = time.monotonic() + 15
            while True:
                now = c15.state(m, c15.CHANNEL)
                if (now["ticks"] - start["ticks"]) * start["period_ns"] >= 1_000_000_000:
                    break
                lv.require(time.monotonic() < deadline, "sensor clock stalled during half-press")
                c15.sample(m, run / "holding.ppm")
                time.sleep(0.15)
            snapshots["half"] = c15.snapshot(m, run, "half")

            set_phase(phase_file, "full")
            m.keys("half+full")
            end = time.monotonic() + 1.5
            while time.monotonic() < end:
                c15.sample(m, run / "full.ppm")
                time.sleep(0.18)
            m.keys("")
            snapshots["released"] = c15.snapshot(m, run, "released")

            set_phase(phase_file, "post")
            end = time.monotonic() + args.post_secs
            while time.monotonic() < end:
                c15.sample(m, run / "post.ppm")
                time.sleep(0.5)
            snapshots["final"] = c15.snapshot(m, run, "final")
    finally:
        lv.command = orig_command

    manifest = export(card)
    summary = {
        "mode": args.mode,
        "run_dir": str(run.name),
        "hsfc_mode": snapshots.get("half", {}).get("hsfc_mode"),
        "engine150c_active": {k: hex(v["engine150c-state"]["active"]) for k, v in snapshots.items()},
        "d980_frames": {k: v[c15.D980]["frames"] for k, v in snapshots.items()},
        "stream152c_requests": {k: v["engine152c-stream-receiver-state"]["requests"] for k, v in snapshots.items()},
        "jpeg_jobs": {k: v[c15.JPEG]["jobs"] for k, v in snapshots.items()},
        "card_media": {"jpg": manifest["jpg_count"], "nef": manifest["nef_count"]},
        "trace": parse_trace(trace_log) if trace_log.exists() else {},
    }
    out_json = args.json_out if args.json_out else (run / "summary.json")
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "mode": summary["mode"],
        "hsfc_mode": summary["hsfc_mode"],
        "engine150c_active": summary["engine150c_active"],
        "d980_frames": summary["d980_frames"],
        "stream152c_requests": summary["stream152c_requests"],
        "jpeg_jobs": summary["jpeg_jobs"],
        "card_media": summary["card_media"],
        "call_counts": summary["trace"].get("call_counts", {}),
        "wait_timeouts": summary["trace"].get("wait_timeouts", []),
        "mmio_blocks": {k: (v["reads"], v["writes"], v["unique_regs"])
                        for k, v in summary["trace"].get("mmio_blocks", {}).items()},
        "json_out": str(out_json),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
