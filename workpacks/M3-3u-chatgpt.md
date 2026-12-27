# Workpack M3-3u (ChatGPT #2) — 5-Minute Live Trace Diff: Why 1st `9/1/2 (0x00)` Replies `9/1/3` While 2nd `9/1/2 (0x00)` Does Not

> **Project**: Open-source QEMU 10.2.4 TCG plugin diagnostics (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/fam9-divergence-trace`, e.g. `../z502-c103-m3-3u`, based on latest `main`)

## 1. Objective (Pinpoint Exact Divergence Between 1st vs 2nd `9/1/2 (0x00)` in One Run)

`M3-3t` (`8680511`) revealed a crystal-clear puzzle:
- On cold boot, EXPEED sends **`9/1/2` (`02 00 00 00 00 00 ...`)** and the real Cortex-M4 MCU **immediately replies `9/1/3`**.
- When exiting MENU (or confirming SD Format `Yes → OK`), EXPEED sends the **identical `9/1/2` (`02 00 00 00 00 00 ...`)** — verified received at MCU `0x08031e74` — yet the MCU **never replies `9/1/3`** and never drives any motor, causing EXPEED to time out after 3.2s with `0x34`.

Run a single ~25s WSL capture (cold boot with DX colorbars → `menu` → `menu` → `menu` exit) using a temporary `.local/` TCG plugin that records:
1. **First 60 MCU function-call / branch targets (or basic-block PCs in `0x08030000..0x08040000`)** immediately after MCU `0x08031e74` receives:
   - **Event 1**: cold-boot `9/1/2 (0x00)` (which **DOES** send `9/1/3`)
   - **Event 2**: menu-exit `9/1/2 (0x00)` (which does **NOT** send `9/1/3`)
2. **Full 240-byte payload diff** between Event 1's `9/1/2` and Event 2's `9/1/2` (not just the first 16 bytes — confirm whether any byte at offset `16..239` differs!).
3. **Exact first diverging MCU PC** between Event 1 and Event 2 (plus the registers `R0..R3` and memory value tested at that branch!).

## 2. Deliverables & Constraints

1. `docs/evidence/M3-3u-fam9-diff.md` (≤ 65 lines):
   - Full 240B payload diff between Event 1 and Event 2 `9/1/2`
   - Side-by-side MCU execution trace showing the **exact first diverging PC** and its tested state/register value.
2. `.local/specs/M3-3u-fam9-diff-spec.md` (clean copy).
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/`, `tools/build.py`, `tests/m4_still_live_probe.py`, `project/roadmap.json`, or `dashboard/index.html`.
   - Do **NOT** commit `.local/` files.

## 3. Verification Commands

```powershell
python tools/check_project.py
```

Commit `docs/evidence/M3-3u-fam9-diff.md` on branch `m3/fam9-divergence-trace` and report commit hash, payload diff, and the exact first diverging MCU PC.
