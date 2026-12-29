#!/usr/bin/env python3
"""Native EX + EG movie input probe. No inference of recording from button events."""
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import m3_lens_sd_lv as lv


def movie_key(mon, held, key):
    mon.keys(f"{held}+{key}" if held else key)
    try:
        time.sleep(0.8 if key == "menu" else 0.35)
    finally:
        mon.keys(held)
    time.sleep(0.9)


def stock_movie_settings(mon, held, out):
    """Select Main 10 and 2160p30 using the stock Chinese NAND seed's UI."""
    def screen(name, box, expected):
        lv.watch(mon, out / f"menu-{name}.ppm", lambda _, pixels:
                 hashlib.sha256(lv.crop(pixels, *box)).hexdigest() == expected, 15)

    def keys(*sequence):
        for key in sequence:
            movie_key(mon, held, key)

    def tap(x, y):
        mon.request("qom-set", path="/machine", property="touch", value=f"{x}:{y}")
        try:
            time.sleep(0.3)
        finally:
            mon.request("qom-set", path="/machine", property="touch", value="up")

    keys("menu")
    screen("setup", (78, 366, 630, 56),
           "24784ec72350123e1494727629ec16d42ccb901a27a88fb6982a08fe7ac9a485")
    keys("left", "up", "up", "up", "right", "down", "down", "down", "right")
    screen("file-type", (76, 56, 640, 174),
           "5c164471fb16ad8dc915e4508008601de8a18aa8f928f0fd44a59ff7bbdf963f")
    tap(360, 88)
    screen("main10-highlight", (76, 56, 640, 174),
           "0301c3f69bc73ba1378c541f41d4759ad2424700736f92ae4b861a2df4b1a6b1")
    tap(650, 451)
    screen("main10", (590, 240, 94, 47),
           "87f79b8b70dbc72f200cb3c6cdc8e4a6cb8ba889d4548ffbfe55d41707d8e6b0")
    keys("down", "right")
    screen("frame-rate", (76, 58, 624, 233),
           "c576385e6b0d1efade8135e76fae493b05fbb9a153832e4124675148a8b1d857")
    tap(360, 260)
    keys("menu")
    screen("selected", (590, 183, 94, 115),
           "0c47e26c4eab43b6780e75334771d7c34e993f29b07ca8b84f487bd27fc13cba")
    keys("half")
    screen("video-hud", (594, 88, 120, 85),
           "cb902a338573d51f8101ff7e325ad8cdb301151c1dc113975a4c7f487cf0c055")


def profile_inputs(profile, run, bios, card):
    """Materialize only private scratch copies, including the release's loader."""
    import sys
    src = lv.ROOT.parent / "z50ii_af_upgrade/sessions/c103-v4.1.1-fxcore-og-zs2-20261228"
    sys.path.insert(0, str(src))
    import test_v411_fxcore_og_zs2_qemu as fx
    pkg = fx.PKG_PATH.read_bytes()
    if hashlib.sha256(pkg).hexdigest() != "0be655372a8e6d7d5df262267ac596633f3f9de26efcf56e13f8cb60499c7595":
        raise ValueError("unexpected package")
    target = run / "derived.bi"
    target.write_bytes(fx.replay(pkg, Path(bios).read_bytes()))
    version, mask = profile.split("-")
    patch = (lv.ROOT / ".local/m7/diagnostic/WL.PATCH" if version == "v12" else
             src / f"out/WL_ZS2_{version.upper()}.PATCH")
    cfg = run / "OG.CFG"
    cfg.write_text(f"enable={int(mask != '0000')}\ntarget_mode=15\nmask=0x{mask}\n")
    spec = f"{card}@@{fx.FAT_OFF}"
    subprocess.run(["mmd","-i",spec,"::/Z502"], check=True)
    for path, name in [(patch,"WL.PATCH"), (cfg,"OG.CFG")]:
        subprocess.run(["mcopy","-i",spec,path,"::/Z502/"+name], check=True)
    return str(target), fx


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--contact", action="store_true")
    parser.add_argument("--sweep", action="store_true", help="probe native EX contacts only")
    parser.add_argument("--cold", action="store_true", help="hold PF2-PF9 at MCU reset")
    parser.add_argument("--stock-menu", action="store_true",
                        help="select 2160p30 Main 10 through the stock NAND seed's UI")
    parser.add_argument("--profile", choices=["stock","v11-0000","v11-00ea","v11-20fa",
                                             "v10-00ee","v11-00ee","v11-07fa","v12-30ee"], default="stock")
    args = parser.parse_args()
    if args.stock_menu and (args.profile != "stock" or not args.contact or args.cold or args.sweep):
        parser.error("--stock-menu requires --contact with the stock profile")
    binary = lv.ROOT / ".local/m7-build/qemu-system-aarch64"
    fw = lv.ROOT.parent / "firmware/Z50_2_0103"
    bios = str(fw / "eg2295_0103d0.bi")
    inputs = lv.ROOT / ".local/inputs"
    machine = (f"nikon-z502-c103,mcu-image={fw}/ex2295_010300.bi,"
               f"loader={inputs}/loader_0x40000000-0x40160000.bin,snor-user={inputs}/snor_user.bin")
    out = lv.ROOT / ".local" / ("m7-contact" if args.contact else "m7-pb1")
    if args.sweep:
        out = lv.ROOT / ".local/m7-sweep"
    if args.cold:
        out = lv.ROOT / ".local/m7-cold"
    out = out / args.profile
    out.mkdir(exist_ok=True, parents=True)
    report_path = out / "report.json"
    report_path.write_text(json.dumps({"recording_verified": False, "incomplete": True}))
    with tempfile.TemporaryDirectory(prefix="z502-m7-") as tmp:
        run = Path(tmp)
        nand, card = run / "nand.img", run / "card.img"
        for dst, src in [(nand, "nand.img"), (card, "card_empty_4g.img")]:
            subprocess.run(["cp", "--sparse=always", lv.ROOT / ".local/seeds" / src, dst], check=True)
        fx = None
        if args.profile != "stock":
            bios, fx = profile_inputs(args.profile, run, bios, card)
        bayer = lv.make_dx_fixture(run)
        # Preserve the compiled board defaults, including the still-0059 overlay.
        image = binary.read_bytes()
        start = image.index(b"bootstrap-fixtures=on;image-bank-model=on;")
        defaults = image[start:image.index(bytes(1), start)].decode("ascii")
        if not defaults.endswith("z63-jpeg-decode=on"):
            raise ValueError("unknown z9lab defaults")
        models = ("engine150c-bit6 raw-pipeline-input-pair primary-d980-live-single "
                  "primary-preview-reset primary-reset-idle-stop primary-reset-queued-start "
                  "engine151-active-program "
                  "video-primary-sensor engine1543-retained-start engine1543-video-control engine151-video-stream engine152c-stream-receiver "
                  "video-receiver-before-supplier video-peripheral-control video-raw-transport "
                  "capture-stream-rearm capture-frame-pool video-main-output video-preview-ram "
                  "wave5-vpu yuvcmp-config yuvcmp-channels video-yuv-output-events video-forced-stop "
                  "video-backend-drain backend-program-epoch video-decoder-staged-reset "
                  "raw-pipeline-151c-completion video-source-end video-primary-boundaries "
                  "video-primary-input-boundary video-header-stop-completion video-processing-config "
                  "video-nr-reset video-initial-reset").split()
        props = defaults + "".join(f";{m}-model=on" for m in models)
        machine += (",z9-capture-props=" + props +
                    ";z502-movie-lut-model=on;wave5-irq=120;wave5-host-codec-diagnostic=on")
        machine += ",mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7"
        original = lv.command

        def command(*args):
            cmd = original(*args)
            cmd[0] = binary
            return cmd + ["-plugin", str(lv.ROOT / ".local/m7-trace.so")]

        os.environ["Z502_M7_TRACE"] = "1"
        lv.command = command
        try:
            with lv.camera(machine, bios, nand, bayer, card, run / "cam") as mon:
                if not mon.request("qom-get", path="/machine/z9lab", property="wave5-vpu-model"):
                    raise RuntimeError("Wave5 disabled")
                if not mon.request("qom-get", path="/machine/z9lab", property="z502-movie-lut-model"):
                    raise RuntimeError("154C movie LUT disabled")
                if args.cold:
                    lv.check_dx_source(mon, bayer)
                    mon.keys("video-lever")
                    mon.request("cont")
                    time.sleep(15)
                else:
                    lv.boot(mon, run, bayer, 100)
                    print("HUD")
                if args.sweep:
                    for pin in ("F0", "F5", "A7", "C8", "E9", "C12", "F13", "F6"):
                        print(pin, flush=True)
                        for level in (0, 1):
                            pins = lv.MOUNTED_PINS.replace(pin+"=1", pin+"="+str(level))
                            mon.request("qom-set", path="/machine", property="mcu-pins", value=pins)
                            time.sleep(3.5)
                            lv.scanout(mon, out / f"{pin}-{level}.ppm")
                    return
                held = "video-lever" if args.contact else ""
                time.sleep(3)
                if args.cold:
                    held = "video-lever"
                mon.keys(held)
                if args.stock_menu:
                    time.sleep(3)
                    stock_movie_settings(mon, held, out)
                for stage in ("before", "press", "release"):
                    if stage != "before":
                        mon.keys(held + "+pf2-pf9" if held else "pf2-pf9")
                        time.sleep(0.35)
                        mon.keys(held)
                    wait_s = 12 if stage == "before" else (25 if stage == "press" else 15)
                    for _ in range(0, wait_s, 5):
                        time.sleep(min(5, wait_s))
                        st_now = json.loads(mon.request("qom-get", path="/machine/z9lab", property="wave5-vpu-state"))
                        print(f"  [{stage}] wave5:", {k: st_now.get(k) for k in ("booted", "commands", "writes", "output_bytes")}, flush=True)
                    lv.scanout(mon, out / (stage + ".ppm"))
                    state = mon.request("qom-get", path="/machine/z9lab", property="wave5-vpu-state")
                    data = json.loads(state)
                    if fx:
                        hdr = fx.read_flight_hdr(mon)
                        lr = fx.read_loader_ram(mon)
                        (out / (stage + "-loader.json")).write_text(json.dumps([lr,hdr], indent=2))
                        version, mask = args.profile.split("-")
                        if (lr.get("loaded") != 1 or hdr.get("version") != int(version[1:]) or
                                hdr.get("enable") != int(mask != "0000") or
                                int(hdr.get("og_mask","0"),16) != int(mask,16)):
                            raise RuntimeError(f"unexpected patch state {lr} {hdr}")
                    for prop in ("engine150c-state", "video-forced-stop-state", "video-header-stop-state", "engine1543-control-state", "video-source-end-state",
                                 "video-primary-boundaries-state", "video-main-output-state", "video-yuv-output-state",
                                 "engine151-active-program-state", "yuvcmp-config-state",
                                 "raw-pipeline-state", "engine1542-state", "video-raw-transport-state",
                                 "video-backend-drain-state", "serial5-audio-config-state", "serial5-pcm-state",
                                 "engine152-state", "event1508-channel-state", "event1508-group-state",
                                 "stream154c-state"):
                        value = mon.request("qom-get", path="/machine/z9lab", property=prop)
                        (out / (stage + "-" + prop + ".json")).write_text(value)
                    (out / (stage + ".json")).write_text(state)
                    print(stage, {k: data.get(k) for k in ("enabled", "commands", "writes", "output_bytes")})
            files = []
            with card.open("rb") as stream:
                vol = lv.Fat32(stream)
                for rel, entry in vol.captures():
                    if rel.name.upper().startswith("DSC_") and rel.suffix.upper() == ".MOV":
                        dest = out / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with dest.open("wb") as fp:
                            for chunk in vol.payload(entry):
                                fp.write(chunk)
                        files.append(str(rel))
            faults, idle_strobes = lv.board_log_counts(run / "cam/qemu.log")
            report = {"origin": "native EX+EG QEMU", "files": files,
                      "binary_sha256": hashlib.sha256(image).hexdigest(),
                      "stock_menu_verified": args.stock_menu, "faults": faults,
                      "idle_group_strobes": idle_strobes,
                      "commands": data["commands"], "output_bytes": data["output_bytes"],
                      "recording_verified": False}
            report_path.write_text(json.dumps(report, indent=2))
            if any(faults.values()):
                raise SystemExit(f"BLOCKED: QEMU log faults {faults}")
            if not files or not data["commands"] or not data["output_bytes"]:
                raise SystemExit("BLOCKED: no confirmed Wave5 movie on guest SD")
        finally:
            lv.command = original
            log = run / "cam/qemu.log"
            if log.exists():
                (out / "qemu.log").write_bytes(log.read_bytes())


if __name__ == "__main__":
    main()
