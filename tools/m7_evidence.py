"""Aggregate TCG events and independent QMP evidence. Missing data fails closed."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
PROFILES = ("stock", "v11-0000", "v11-00ea", "v11-20fa", "v10-00ee", "v11-00ee",
            "v11-07fa", "v12-30ee")


def summary(folder):
    report = json.loads((folder / "report.json").read_text())
    pcs = Counter()
    sizes = Counter()
    rec = Counter()
    for line in (folder / "qemu.log").open(errors="replace"):
        hit = re.match(r"M7 cpu=\d+ pc=([a-f0-9]+) ", line)
        if not hit:
            continue
        pcs[hit[1]] += 1
        if " size@" in line:
            blob = bytes.fromhex(line.rsplit("=", 1)[-1])
            if len(blob) != 108:
                raise ValueError("short scaler trace")
            w, h = struct.unpack_from("<HH", blob)
            sizes[f"{w}x{h}"] += 1
        match = re.search(r" rec6@\w+=([a-f0-9]{16}) ", line)
        if match:
            _, h, _, w = struct.unpack("<4H", bytes.fromhex(match[1]))
            rec[f"{w}x{h}"] += 1
    report.update(pc_hits=pcs, sizes=sizes, rec6=rec)
    for stage in ("before", "press", "release"):
        wave = json.loads((folder / f"{stage}.json").read_text())
        if not wave["enabled"] or wave["irq_number"] != 120:
            raise ValueError("expected Wave5 on C1.03 INTID 120")
        report[stage] = {k:wave[k] for k in ("commands","writes","output_bytes","irq_number","rejects")}
        if folder.name != "stock":
            lr, state = json.loads((folder / f"{stage}-loader.json").read_text())
            report[stage].update(crc=lr["patch_crc32"], version=state["version"], mask=state["og_mask"])
    report["reached_encoder"] = bool(pcs["40c414b8"] and
                                     report["press"]["writes"] > report["before"]["writes"] and
                                     report["press"]["commands"] > report["before"]["commands"])
    # Media validation is separate from proving LiveView recovery or playback.
    report["recording_verified"] = False
    if (report["reached_encoder"] and report["output_bytes"] and pcs["40e46678"]
            and not any(report["faults"].values())
            and (folder.name != "stock" or report["stock_menu_verified"])):
        for path in report["files"]:
            movie = (folder / path).resolve()
            if not movie.is_relative_to(folder.resolve()) or movie.suffix.upper() != ".MOV":
                raise ValueError("invalid export path")
            info = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                             "-show_format", "-of", "json", movie])
            media = json.loads(info)
            streams = media["streams"]
            video = next((s for s in streams if s["codec_type"] == "video"), None)
            if video is None:
                continue
            expected = 2160 if folder.name in ("stock","v11-0000") else 2560
            if (video["width"] != 3840 or video["height"] != expected or
                    video["profile"] != "Main 10" or video["codec_name"] != "hevc" or
                    video["pix_fmt"] != "yuv420p10le" or
                    video["r_frame_rate"] != "30000/1001" or int(video.get("nb_frames", 0)) < 30):
                continue
            stream_map = "0:v:0"
            if folder.name == "stock":
                audio = next((s for s in streams if s["codec_type"] == "audio"), None)
                if (int(media["format"]["nb_streams"]) != 2 or len(streams) != 2 or
                        video.get("codec_tag_string") != "hvc1" or
                        video.get("avg_frame_rate") != "30000/1001" or
                        int(video.get("nb_frames", 0)) < 150 or
                        float(video.get("duration", 0)) < 5 or
                        audio is None or audio.get("sample_rate") != "48000" or
                        audio.get("channels") != 2 or float(audio.get("duration", 0)) <= 0):
                    continue
                stream_map = "0"
                report["audio_stream"] = audio
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", movie,
                            "-map", stream_map, "-f", "null", "-"], check=True)
            report["nb_streams"] = int(media["format"]["nb_streams"])
            report["video_stream"] = video
            report["recording_verified"] = True
            break
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", action="append", choices=PROFILES,
                        help="require a diagnostic profile in place of the default stock gate")
    args = parser.parse_args()
    binary = LOCAL / "m7-build/qemu-system-aarch64"
    data = {"binary": hashlib.sha256(binary.read_bytes()).hexdigest(), "profiles": {}}
    for name in args.profile or ("stock",):
        try:
            r = summary(LOCAL / "m7-contact" / name)
            if r.get("binary_sha256") != data["binary"]:
                r.update(recording_verified=False, error="report is for another QEMU binary")
            print(name, r["sizes"], r["commands"], r["files"])
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            r = {"recording_verified":False, "error":str(exc)}
            print(name, "incomplete", exc)
        data["profiles"][name] = r
    dest = LOCAL / "m7/live.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, indent=2))
    if not all(p["recording_verified"] for p in data["profiles"].values()):
        raise SystemExit("M7 native movie acceptance incomplete")


if __name__ == "__main__":
    main()
