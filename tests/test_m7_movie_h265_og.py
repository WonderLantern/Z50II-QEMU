"""Isolated firmware and Wave5 backend tests. No live recording acceptance."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
try:
    from m7_replay import FW, ZS, Replay, evaluate
except ModuleNotFoundError as exc:
    if exc.name != "unicorn":
        raise
    raise unittest.SkipTest("M7 firmware replay needs python-unicorn") from exc

OUT = ROOT / ".local/m7"


def atom(name, content):
    return struct.pack(">I4s", len(content)+8, name) + content


def add_nctg(path, packed):
    # Append only to a final moov so that mdat chunk offsets remain valid.
    data = path.read_bytes()
    pos = 0
    while pos < len(data):
        size, tag = struct.unpack_from(">I4s", data, pos)
        if size < 8 or pos+size > len(data):
            raise ValueError("bad MOV atom")
        if tag == b"moov":
            break
        pos += size
    if tag != b"moov" or pos+size != len(data):
        raise ValueError("expected final moov")
    entry = struct.pack(">IHHHH", 0x101, 3, 2, packed & 65535, packed >> 16)
    extra = atom(b"udta", atom(b"NCDT", atom(b"NCTG", entry)))
    path.write_bytes(data[:pos] + atom(b"moov", data[pos+8:] + extra))


def last_write(desc, addr):
    return int([v for _, a, v in desc["writes"] if int(a, 16) == addr][-1], 16)


@unittest.skipUnless(FW.is_file() and ZS.is_dir(), "private C1.03 inputs required")
class Contract(unittest.TestCase):
    def test_stock(self):
        for v in (0, 11):
            r = evaluate(v, 0)
            self.assertEqual(r["check_rc"], 0)
            self.assertEqual(r["alerts"], [])
            self.assertEqual([d["h"] for d in r["descriptors"]], [2160,2160,2176,2160,2160])
            self.assertEqual(r["nctg"], "0x8700f00")
            self.assertEqual(r["y_limit"], 2160)

    def test_reject(self):
        for h in (127, 8193):
            self.assertNotEqual(Replay(0, 0).encoder(h), 0)

    def test_window(self):
        for mask in (0xea, 0x20fa):
            r = evaluate(11, mask)
            reg, start = r["descriptors"][1:3]
            self.assertEqual(last_write(reg, 0x15649244), 0x0a000f00)
            self.assertEqual(last_write(start, 0x15661244), 0x08800f00)
            self.assertEqual(last_write(start, 0x15661264), 0x100002)
            self.assertEqual(r["nctg"], "0xa000f00")
            if mask == 0x20fa:
                self.assertEqual((r["y_limit"], r["uv_limit"]), (2176,1088))

    def test_stop(self):
        for version, h, active in [(10,2560,1), (11,2160,0)]:
            r = evaluate(version, 0xee)
            stop = r["descriptors"][3]
            self.assertEqual(r["stop_mode"], 2)
            self.assertEqual(last_write(stop, 0x15661244) >> 16, h)
            self.assertEqual(stop["active"], active)
            self.assertEqual(r["model"]["states"][-1], "wait_restore" if active else "preview")

    def test_order(self):
        for early, expected in [(True,3184), (False,3728)]:
            r = evaluate(11, 0x7fa, early)
            self.assertEqual(r["copies"], [expected]*3)
            self.assertEqual(r["model"]["input_deficit"], 544 if early else 0)
            self.assertEqual(r["model"]["states"][-1], "wait_input" if early else "preview")
            self.assertEqual(r["scaler"]["sens_h"], 3728)
            self.assertEqual(any("starvation" in msg for msg in r["alerts"]), early)

    def test_candidates(self):
        for mask, padding in [(0x20fe,16), (0x30fe,0), (0x30ee,0)]:
            r = evaluate(11, mask)
            start = r["descriptors"][2]
            self.assertEqual(last_write(start, 0x15661264), padding << 16 | 2)
            self.assertEqual(last_write(start, 0x15661244), 0x0a000f00)
            self.assertEqual(r["y_limit"], 2560)
            self.assertEqual(r["check_rc"], 0)
            self.assertEqual(r["descriptors"][3]["h"], 2160)

    @unittest.skipUnless((OUT / "diagnostic/WL.PATCH").exists(), "build candidate first")
    def test_full_height_order(self):
        early = evaluate(12, 0x17fe, True)
        late = evaluate(12, 0x17fe, False)
        self.assertEqual(early["model"]["input_deficit"], 544)
        self.assertEqual(early["model"]["states"][-1], "wait_input")
        self.assertEqual(late["geom"], [3728,3728,3712,8,3712,2560])
        self.assertEqual(late["blocks"]["copy"], late["blocks"]["open"])
        self.assertEqual(late["alerts"], [])

    @unittest.skipUnless((OUT / "diagnostic/WL.PATCH").exists(), "build candidate first")
    def test_diagnostic(self):
        for early in (True, False):
            r = evaluate(12, 0x30ee, early)
            self.assertEqual(r["alerts"], [])
            self.assertEqual(r["model"]["states"][-1], "preview")
            self.assertEqual(r["geom"], [3184,3184,3132,26,3132,2560])
            self.assertEqual(r["descriptors"][-1]["active"], 0)
            self.assertEqual(r["descriptors"][-1]["h"], 2160)
            self.assertEqual(r["y_limit"], 2560)
            self.assertEqual(r["nctg"], "0xa000f00")
            self.assertEqual(r["pools"]["50"]["count"], 4)
            self.assertEqual(r["pools"]["49"]["count"], 11)
            for slot in r["pools"].values():
                self.assertLessEqual(slot["used"], slot["budget"])
                self.assertTrue(slot["restored"])

    @unittest.skipUnless((ROOT / ".local/m7-wave5").exists() and (OUT / "diagnostic/WL.PATCH").exists(), "build m7-wave5 first")
    def test_backend(self):
        import numpy as np
        for version, mask in [(0,0), (11,0x20fa), (12,0x30ee)]:
            r = evaluate(version, mask)
            h, filled = r["coded"], r["y_limit"]
            folder = OUT / f"synthetic-{mask:04x}/DCIM/100NZ502"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "DSC_0001.MOV"
            stream = path.with_suffix(".hevc")
            cmd = ["./.local/m7-wave5", str(h), str(filled), stream.relative_to(ROOT).as_posix()]
            reg, start = r["descriptors"][1:3]
            cmd.append(hex(last_write(reg, 0x15649244)))
            cmd.extend(hex(last_write(start, addr)) for addr in
                       (0x15661244, 0x15661644, 0x15661264, 0x15661664))
            run = subprocess.run((["wsl", "-e"] if os.name == "nt" else []) + cmd,
                                 cwd=ROOT, check=True, capture_output=True)
            (folder / "wave5.log").write_bytes(run.stderr)
            if filled < h:
                self.assertIn(b"missing_y=384 missing_uv=192", run.stderr)
                self.assertIn(b"repeated_yuv=383,191,191", run.stderr)
            else:
                self.assertIn(b"repeated_yuv=0,0,0", run.stderr)
                self.assertNotIn(b"window short", run.stderr)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-r", "30000/1001", "-i", stream,
                            "-c", "copy", "-tag:v", "hvc1", path], check=True)
            add_nctg(path, int(r["nctg"], 16))
            self.assertTrue(path.read_bytes().endswith(struct.pack(">4sIHHHH", b"NCTG", 257,3,2,3840,h)))
            info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                                       "-of", "json", path]))["streams"][0]
            self.assertEqual([info[k] for k in ("width","height","codec_name","profile","nb_frames","r_frame_rate")],
                             [3840,h,"hevc","Main 10","30","30000/1001"])
            ff = ["ffmpeg","-v","error","-xerror","-i",path]
            hashes = subprocess.check_output(ff+["-f","framemd5","-"], text=True)
            frames = [line.split(",")[-1].strip() for line in hashes.splitlines() if not line.startswith("#")]
            self.assertEqual(len(frames), 30)
            self.assertEqual(len(set(frames)), 1, "static stripes must decode identically in every frame")
            frame = subprocess.check_output(ff+["-frames:v","1","-pix_fmt","yuv420p10le","-f","rawvideo","-"])
            arr = np.frombuffer(frame, dtype="<u2")
            pos = 0
            for p, div in enumerate((1,2,2)):
                count = (h//div)*(3840//div)
                plane = arr[pos:pos+count].reshape(h//div, -1)
                pos += count
                rows = filled//div
                expected = 64 + (np.arange(rows) * 13 + p*97) % 800
                np.testing.assert_array_equal(plane[:rows, 0], expected)
                self.assertTrue(np.all(plane[rows:] == 830))
                self.assertTrue(np.all(plane[:rows,0] != plane[:rows,-1]))


if __name__ == "__main__":
    unittest.main()