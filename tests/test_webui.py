# SPDX-License-Identifier: GPL-2.0-or-later
"""Host-only tests for the Z50II WebUI and its monitor transport."""

from hashlib import sha256
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import socketserver
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from zipfile import ZipFile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_audit_media import fat_image, jpeg, nef
from z502_webui.qmp_client import QmpClient, QmpError
from z502_webui.server import (
    MODE_DIAL_ADC, MockQmp, capture_stats, check_download_path, classify_manifest,
    create_server, file_kind, frame_png,
)


KEYS = (
    "half", "full", "menu", "i", "disp", "play", "delete", "zoom-in", "zoom-out",
    "up", "down", "left", "right", "ok", "af-on", "fn", "movie",
)


class RecordingQmp(MockQmp):
    def __init__(self):
        super().__init__()
        self.calls = []

    def execute(self, command, arguments=None):
        self.calls.append((command, arguments))
        return super().execute(command, arguments)


class WebUITests(unittest.TestCase):
    def setUp(self):
        self.qmp = RecordingQmp()
        self.server = create_server(port=0, dry_run=True, qmp=self.qmp)
        self.serve(self.server)

    def serve(self, server):
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, *, method=None, headers=None, server=None):
        server = server or self.server
        headers = dict(headers or {})
        if method is None:
            method = "GET" if body is None else "POST"
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
            body = json.dumps(body).encode()
        connection = HTTPConnection(*server.server_address, timeout=4)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def get_json(self, path, body=None, server=None):
        status, headers, data = self.request(path, body, server=server)
        self.assertEqual(status, 200, data)
        self.assertEqual(headers.get_content_type(), "application/json")
        return json.loads(data)

    def assert_qom(self, *properties):
        self.assertEqual(self.qmp.calls, [
            ("qom-set", {"path": "/machine", "property": key, "value": value})
            for key, value in properties
        ])

    def test_index_lists_all_camera_controls(self):
        status, headers, data = self.request("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/html")
        html = data.decode()
        self.assertIn("Nikon Z50II", html)
        for key in KEYS:
            self.assertIn(f'data-key="{key}"', html)
        for mode in ("P", "S", "A", "M", "U1", "U2", "U3", "SCN", "AUTO"):
            self.assertIn(f'data-mode="{mode}"', html)
        for control in ("touch", 'data-eye="near"', 'data-eye="far"'):
            self.assertIn(control, html)

    def test_all_matrix_and_direct_keys(self):
        for key in KEYS:
            with self.subTest(key=key):
                self.qmp.calls.clear()
                self.assertEqual(self.get_json("/api/key", {"key": key, "action": "press"}), {"held": [key]})
                self.assertEqual(self.get_json("/api/key", {"key": key, "action": "release"}), {"held": []})
                self.assert_qom(("mcu-keys", key), ("mcu-keys", ""))

    def test_shutter_chord_alias_and_tap_preserve_held_keys(self):
        for key, action in (("half", "press"), ("full", "press"), ("ae-af-lock", "tap"),
                            ("full", "release"), ("half", "release")):
            self.get_json("/api/key", {"key": key, "action": action})
        self.assert_qom(("mcu-keys", "half"), ("mcu-keys", "half+full"),
                        ("mcu-keys", "half+full+af-on"), ("mcu-keys", "half+full"),
                        ("mcu-keys", "half"), ("mcu-keys", ""))

    def test_touch_press_release_and_edge_tap(self):
        self.get_json("/api/touch", {"x": 360, "y": 240, "action": "press"})
        self.get_json("/api/touch", {"action": "release"})
        self.assertEqual(self.get_json("/api/touch", {"x": 720, "y": 480}), {"action": "tap"})
        self.assert_qom(("touch", "360:240"), ("touch", "up"), ("touch", "720:480"), ("touch", "up"))

    def test_eye_near_and_far_are_boolean_properties(self):
        for position in ("near", "far"):
            self.assertEqual(self.get_json("/api/eye", {"position": position}), {"position": position})
        self.assert_qom(("eye-near", True), ("eye-near", False))

    def test_mode_dial_by_name_and_adc_updates_status(self):
        self.assertEqual(MODE_DIAL_ADC, {
            "P": 118, "S": 490, "A": 1010, "M": 1531,
            "U3": 2034, "U2": 2535, "U1": 3048, "SCN": 3571, "AUTO": 3964,
        })
        initial = self.get_json("/api/status")
        self.assertEqual(initial["mode"], "dry-run")
        self.assertIsNone(initial["dial_mode"])
        self.assertIsNone(initial["mode_adc"])

        self.qmp.calls.clear()
        self.assertEqual(self.get_json("/api/mode", {"mode": "m"}), {"ok": True, "mode": "M", "adc": 1531})
        self.assert_qom(("mcu-mode-adc", "1531"))
        status = self.get_json("/api/status")
        self.assertEqual(status["dial_mode"], "M")
        self.assertEqual(status["mode_adc"], 1531)

        self.qmp.calls.clear()
        self.assertEqual(self.get_json("/api/mode", {"mode": "AUTO"}), {"ok": True, "mode": "AUTO", "adc": 3964})
        self.assert_qom(("mcu-mode-adc", "3964"))
        status = self.get_json("/api/status")
        self.assertEqual(status["dial_mode"], "AUTO")
        self.assertEqual(status["mode_adc"], 3964)

        self.qmp.calls.clear()
        self.assertEqual(self.get_json("/api/mode", {"adc": 1010}), {"ok": True, "mode": "A", "adc": 1010})
        self.assertEqual(self.get_json("/api/mode", {"adc": 0}), {"ok": True, "mode": None, "adc": 0})
        self.assertEqual(self.get_json("/api/mode", {"adc": 4095}), {"ok": True, "mode": None, "adc": 4095})
        self.assert_qom(("mcu-mode-adc", "1010"), ("mcu-mode-adc", "0"), ("mcu-mode-adc", "4095"))
        with self.assertRaises(QmpError):
            self.qmp.execute("qom-set", {"path": "/machine", "property": "mcu-mode-adc", "value": 1531})
        status = self.get_json("/api/status")
        self.assertIsNone(status["dial_mode"])
        self.assertEqual(status["mode_adc"], 4095)

    def test_status_and_simulated_frame(self):
        status = self.get_json("/api/status")
        self.assertEqual(status["mode"], "dry-run")
        self.assertTrue(status["sd_available"])
        self.assertEqual(status["qemu"], {"status": "running", "running": True})
        code, headers, frame = self.request("/api/frame")
        self.assertEqual(code, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertEqual(frame[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", frame[16:24]), (720, 480))
        self.assertEqual(self.qmp.calls[0], ("query-status", None))
        commands = [call[0] for call in self.qmp.calls]
        self.assertIn("screendump", commands)
        command, arguments = self.qmp.calls[commands.index("screendump")]
        self.assertEqual(command, "screendump")
        self.assertEqual(arguments["format"], "ppm")
        self.assertTrue(Path(arguments["filename"]).is_absolute())
        self.assertFalse(Path(arguments["filename"]).exists())

    def test_capture_stats_in_status_and_increment_on_shutter(self):
        stats = self.get_json("/api/status")["capture_stats"]
        self.assertEqual(set(stats), {"d980_frames", "he_jobs", "he_acks", "jpeg_jobs"})
        self.assertEqual(stats, {"d980_frames": 0, "he_jobs": 0, "he_acks": 0, "jpeg_jobs": 0})
        self.assertIn("dial_mode", self.get_json("/api/status"))
        # The dry-run shutter simulation bumps the same counters after "full".
        self.get_json("/api/key", {"key": "full", "action": "press"})
        stats = self.get_json("/api/status")["capture_stats"]
        self.assertEqual(stats["d980_frames"], 1)
        self.assertEqual(stats["he_jobs"], 1)
        self.assertEqual(stats["he_acks"], 1)
        self.assertEqual(stats["jpeg_jobs"], 1)
        self.get_json("/api/key", {"key": "full", "action": "release"})
        # Releasing does not re-count.
        self.assertEqual(self.get_json("/api/status")["capture_stats"], stats)

    def test_capture_stats_reads_three_qmp_state_properties(self):
        class StatsQmp:
            def __init__(self):
                self.calls = []

            def execute(self, command, arguments=None):
                self.calls.append((command, arguments))
                if command == "query-status":
                    return {"status": "running", "running": True}
                if command == "qom-get":
                    name = arguments["property"]
                    return {
                        "primary-d980-single-frame-state": {"frames": 3, "epoch": 3},
                        "engine152c-he-still-state": {"jobs": 3, "acks": 3},
                        "engine15e2-jpeg-state": {"jobs": 66},
                    }[name]
                raise QmpError("unexpected")

        qmp = StatsQmp()
        server = create_server(port=0, qmp=qmp)
        self.serve(server)
        stats = self.get_json("/api/status", server=server)["capture_stats"]
        self.assertEqual(stats, {"d980_frames": 3, "he_jobs": 3, "he_acks": 3, "jpeg_jobs": 66})
        qom_gets = [(cmd, args["property"]) for cmd, args in qmp.calls if cmd == "qom-get"]
        self.assertEqual(qom_gets, [
            ("qom-get", "primary-d980-single-frame-state"),
            ("qom-get", "engine152c-he-still-state"),
            ("qom-get", "engine15e2-jpeg-state"),
        ])
        for cmd, args in qmp.calls:
            if cmd == "qom-get":
                self.assertEqual(args["path"], "/machine/z9lab")
        self.assertTrue(all(cmd in ("query-status", "qom-get") for cmd, _ in qmp.calls))

    def test_capture_stats_tolerates_offline_qmp(self):
        class OfflineQmp:
            def execute(self, *_):
                raise QmpError("monitor offline")

        captured = capture_stats(OfflineQmp())
        self.assertEqual(captured, {"d980_frames": 0, "he_jobs": 0, "he_acks": 0, "jpeg_jobs": 0})

    def test_file_kind_and_pairing_classification(self):
        self.assertEqual(file_kind("DCIM/100NZ502/DSC_0001.JPG"), "jpg")
        self.assertEqual(file_kind("DCIM/100NZ502/dsc_0001.nef"), "nef")
        self.assertEqual(file_kind("DCIM/100NZ502/notes.txt"), "other")
        manifest = {"files": [
            {"path": "DCIM/100NZ502/DSC_7826.JPG", "size": 518032, "sha256": "a"},
            {"path": "DCIM/100NZ502/DSC_7826.NEF", "size": 8299008, "sha256": "b"},
            {"path": "DCIM/100NZ502/DSC_7827.JPG", "size": 518032, "sha256": "c"},
            {"path": "DCIM/100NZ502/notes.txt", "size": 12, "sha256": "d"},
        ]}
        classified = classify_manifest(manifest)
        rows = {row["path"]: row for row in classified["files"]}
        self.assertEqual(rows["DCIM/100NZ502/DSC_7826.JPG"]["kind"], "jpg")
        self.assertTrue(rows["DCIM/100NZ502/DSC_7826.JPG"]["paired"])
        self.assertTrue(rows["DCIM/100NZ502/DSC_7826.NEF"]["paired"])
        self.assertEqual(rows["DCIM/100NZ502/DSC_7827.JPG"]["kind"], "jpg")
        self.assertFalse(rows["DCIM/100NZ502/DSC_7827.JPG"]["paired"])
        self.assertEqual(rows["DCIM/100NZ502/notes.txt"]["kind"], "other")
        self.assertFalse(rows["DCIM/100NZ502/notes.txt"]["paired"])
        self.assertEqual(classified["jpg_count"], 2)
        self.assertEqual(classified["nef_count"], 1)
        self.assertEqual(classified["other_count"], 1)
        self.assertEqual(classified["paired_count"], 1)
        self.assertEqual(classified["total_bytes"], 518032 + 8299008 + 518032 + 12)

    def test_sd_list_reports_kind_size_and_pairing(self):
        with TemporaryDirectory() as directory:
            card = Path(directory, "card.img")
            card.write_bytes(fat_image({
                b"DSC_0001JPG": jpeg(16, 16),
                b"DSC_0002NEF": nef(16, 16),
            }))
            server = create_server(port=0, sd_image=card, qmp=self.qmp)
            self.serve(server)
            manifest = self.get_json("/api/sd/list", server=server)
            kinds = {row["path"].rsplit(".", 1)[-1].lower(): row["kind"] for row in manifest["files"]}
            self.assertEqual(kinds, {"jpg": "jpg", "nef": "nef"})
            for row in manifest["files"]:
                self.assertIn("size", row)
                self.assertIsInstance(row["size"], int)
                self.assertTrue(row["paired"])  # DSC_0001.JPG + DSC_0001.NEF are a pair
            self.assertEqual(manifest["jpg_count"], 1)
            self.assertEqual(manifest["nef_count"], 1)
            self.assertEqual(manifest["paired_count"], 1)

    def test_sd_list_single_jpg_without_nef_is_unpaired(self):
        with TemporaryDirectory() as directory:
            card = Path(directory, "card.img")
            card.write_bytes(fat_image({b"DSC_0001JPG": jpeg(16, 16)}))
            server = create_server(port=0, sd_image=card, qmp=self.qmp)
            self.serve(server)
            manifest = self.get_json("/api/sd/list", server=server)
            self.assertEqual(len(manifest["files"]), 1)
            self.assertEqual(manifest["files"][0]["kind"], "jpg")
            self.assertFalse(manifest["files"][0]["paired"])
            self.assertEqual(manifest["paired_count"], 0)

    def test_single_file_download_and_traversal_rejection(self):
        status, headers, data = self.request("/api/sd/file/DCIM/100NZ502/DSC_0001.JPG")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/jpeg")
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("DSC_0001.JPG", headers["Content-Disposition"])
        self.assertEqual(len(data), 173)
        for bad in ("../config.json", "DCIM/../../config.json", "DCIM/../secret", "config.json",
                    "/etc/passwd", "DCIM/100NZ502/../../x", "C:DEIM", "DCIM/unknown.JPG"):
            with self.subTest(path=bad):
                code, _, payload = self.request("/api/sd/file/" + bad)
                self.assertIn(code, (400, 404), payload[:120])
                self.assertIn("error", json.loads(payload))
        with self.assertRaises(ValueError):
            check_download_path("..\\config.json")
        self.assertEqual(check_download_path("DCIM/100NZ502/DSC_0001.JPG"),
                         "DCIM/100NZ502/DSC_0001.JPG")

    def test_download_unknown_sd_file_is_rejected(self):
        status, _, payload = self.request("/api/sd/file/DCIM/100NZ502/DSC_9999.JPG")
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(payload))

    def test_index_has_capture_counters_and_sd_list_columns(self):
        html = self.request("/")[2].decode()
        for marker in ("count-d980", "count-he", "count-jpeg", "count-he-acks",
                       "capture-counts", "badge", "paired", "/api/sd/file/"):
            self.assertIn(marker, html)

    def test_index_has_lifecycle_and_download_controls(self):
        html = self.request("/")[2].decode()
        for marker in (
            'id="vm-pause"',
            'id="vm-resume"',
            'id="vm-restart"',
            'id="vm-status"',
            'id="download-frame"',
            "/api/frame/download",
            "/api/vm/",
        ):
            self.assertIn(marker, html)

    def test_vm_pause_resume_and_status(self):
        status = self.get_json("/api/status")
        self.assertEqual(status["qemu"], {"status": "running", "running": True})
        self.assertFalse(status["can_restart_process"])

        paused = self.get_json("/api/vm/pause", {})
        self.assertEqual(paused, {
            "ok": True,
            "action": "pause",
            "qemu": {"status": "paused", "running": False},
        })
        self.assertEqual(self.get_json("/api/status")["qemu"],
                         {"status": "paused", "running": False})
        self.assertIn(("stop", None), self.qmp.calls)

        # Lifecycle endpoints also accept empty POST bodies.
        code, headers, payload = self.request("/api/vm/resume", method="POST")
        self.assertEqual(code, 200, payload)
        self.assertEqual(headers.get_content_type(), "application/json")
        resumed = json.loads(payload)
        self.assertEqual(resumed, {
            "ok": True,
            "action": "resume",
            "qemu": {"status": "running", "running": True},
        })
        self.assertEqual(self.get_json("/api/status")["qemu"],
                         {"status": "running", "running": True})
        self.assertIn(("cont", None), self.qmp.calls)

    def test_vm_restart_qmp_resets_state_and_releases_inputs(self):
        self.get_json("/api/key", {"key": "half", "action": "press"})
        self.get_json("/api/key", {"key": "full", "action": "press"})
        self.get_json("/api/key", {"key": "full", "action": "release"})
        self.assertEqual(self.get_json("/api/status")["capture_stats"]["d980_frames"], 1)

        self.qmp.calls.clear()
        reply = self.get_json("/api/vm/restart", {})
        self.assertEqual(reply, {
            "ok": True,
            "action": "restart",
            "mode": "qmp",
            "qemu": {"status": "running", "running": True},
        })
        self.assertEqual(self.qmp.calls[0],
                         ("qom-set", {"path": "/machine", "property": "mcu-keys", "value": ""}))
        self.assertEqual(self.qmp.calls[1], ("system_reset", None))
        self.assertEqual(self.qmp.resets, 1)
        self.assertEqual(self.server.camera.held, set())
        self.assertEqual(self.get_json("/api/status")["capture_stats"],
                         {"d980_frames": 0, "he_jobs": 0, "he_acks": 0, "jpeg_jobs": 0})

    def test_vm_restart_qmp_warns_when_disconnected_after_reset(self):
        class ResetShutdownQmp:
            def __init__(self):
                self.alive = True

            def execute(self, command, _arguments=None):
                if command == "system_reset":
                    self.alive = False
                    return {}
                if command == "query-status":
                    if not self.alive:
                        raise QmpError("connection closed")
                    return {"status": "running", "running": True}
                raise QmpError("unexpected")

        server = create_server(port=0, qmp=ResetShutdownQmp())
        self.serve(server)
        reply = self.get_json("/api/vm/restart", {}, server=server)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["mode"], "qmp")
        self.assertIsNone(reply["qemu"])
        self.assertIn("-no-reboot", reply["warning"])

    def test_vm_restart_process_callback_overrides_system_reset(self):
        restarts = []

        def on_restart():
            restarts.append("restarted")
            return {"restarts": len(restarts)}

        qmp = RecordingQmp()
        server = create_server(port=0, dry_run=True, qmp=qmp, on_restart=on_restart)
        self.serve(server)
        self.assertTrue(self.get_json("/api/status", server=server)["can_restart_process"])

        self.get_json("/api/key", {"key": "menu", "action": "press"}, server=server)
        qmp.calls.clear()
        reply = self.get_json("/api/vm/restart", {}, server=server)
        self.assertEqual(reply, {
            "ok": True,
            "action": "restart",
            "mode": "process",
            "qemu": {"status": "running", "running": True},
            "restarts": 1,
        })
        self.assertEqual(restarts, ["restarted"])
        self.assertEqual(server.camera.held, set())
        self.assertNotIn("system_reset", [cmd for cmd, _ in qmp.calls])

    def test_frame_download_endpoint_and_query_param(self):
        for path in ("/api/frame/download", "/api/frame?download=1"):
            with self.subTest(path=path):
                code, headers, frame = self.request(path)
                self.assertEqual(code, 200, frame[:200])
                self.assertEqual(headers.get_content_type(), "image/png")
                disposition = headers["Content-Disposition"]
                self.assertIn("attachment", disposition)
                self.assertIn("z502-lcd-", disposition)
                self.assertIn('.png"', disposition)
                self.assertEqual(frame[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", frame[16:24]), (720, 480))

    def test_owned_session_dir_is_unique_and_cleaned_on_close(self):
        s1 = create_server(port=0, dry_run=True)
        s2 = create_server(port=0, dry_run=True)
        d1 = s1.camera.session_dir
        d2 = s2.camera.session_dir
        try:
            self.assertNotEqual(d1, d2)
            self.assertTrue(d1.is_dir())
            self.assertTrue(d2.is_dir())
            s1.camera.frame()
            self.assertFalse((d1 / "frame.ppm").exists())
        finally:
            s1.server_close()
            s2.server_close()
        self.assertFalse(d1.exists())
        self.assertFalse(d2.exists())

    def test_vm_controls_unavailable_qmp_return_503(self):
        class OfflineQmp:
            def execute(self, *_):
                raise QmpError("monitor offline")

        server = create_server(port=0, qmp=OfflineQmp())
        self.serve(server)
        for path in ("/api/vm/pause", "/api/vm/resume", "/api/vm/restart"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path, {}, server=server)[0], 503)
        self.assertEqual(self.request("/api/frame/download", server=server)[0], 503)

    def test_ppm_scaling_keeps_leading_newline_in_pixels(self):
        ppm = b"P6\n2 1\n255\n" + b"\x0a\x14\x1e\x28\x32\x3c"
        png = frame_png(ppm)
        size = struct.unpack(">I", png[33:37])[0]
        rows = zlib.decompress(png[41:41 + size])
        row = b"\0" + b"\x0a\x14\x1e" * 360 + b"\x28\x32\x3c" * 360
        self.assertEqual(rows, row * 480)

    def verify_zip(self, manifest, server=None):
        status, headers, data = self.request("/api/sd/export", server=server)
        self.assertEqual(status, 200, data[:500])
        self.assertEqual(headers.get_content_type(), "application/zip")
        self.assertIn("attachment", headers["Content-Disposition"])
        with ZipFile(BytesIO(data)) as archive:
            bundled = json.loads(archive.read("manifest.json"))
            self.assertEqual(bundled, manifest)
            for entry in bundled["files"]:
                self.assertIn(entry["kind"], ("jpg", "nef", "other"))
                self.assertIsInstance(entry["size"], int)
                self.assertIsInstance(entry["paired"], bool)
            self.assertEqual(set(archive.namelist()),
                             {"manifest.json", "audit.json"} | {entry["path"] for entry in manifest["files"]})
            for entry in manifest["files"]:
                payload = archive.read(entry["path"])
                self.assertEqual(entry["size"], len(payload))
                self.assertEqual(entry["sha256"], sha256(payload).hexdigest())
            return json.loads(archive.read("audit.json"))

    def test_simulated_sd_list_audit_and_export(self):
        manifest = self.get_json("/api/sd/list")
        self.assertEqual(manifest["jpg_count"], 1)
        self.assertEqual(manifest["nef_count"], 0)
        audit = self.get_json("/api/sd/audit")
        self.assertTrue(audit["sample"])
        self.assertEqual(audit["manifest"], manifest)
        self.assertTrue(audit["files"][0]["structural_pass"])
        self.assertEqual(self.verify_zip(manifest)["files"], audit["files"])
        self.assertEqual(self.qmp.calls, [])

    def test_fat32_card_uses_existing_export_and_audit(self):
        with TemporaryDirectory() as directory:
            card = Path(directory, "card.img")
            card.write_bytes(fat_image({
                b"DSC_0001JPG": jpeg(16, 16),
                b"DSC_0002NEF": nef(16, 16),
            }))
            digest = sha256(card.read_bytes()).digest()
            server = create_server(port=0, sd_image=card, qmp=self.qmp)
            self.serve(server)
            manifest = self.get_json("/api/sd/list", server=server)
            self.assertEqual((manifest["jpg_count"], manifest["nef_count"]), (1, 1))
            audit = self.verify_zip(manifest, server=server)
            self.assertFalse(audit["sample"])
            self.assertEqual({row["kind"] for row in audit["files"]}, {"jpg", "nef"})
            self.assertEqual(sha256(card.read_bytes()).digest(), digest)

    def test_invalid_requests_never_reach_qmp(self):
        for path, body in (
            ("/api/key", {"key": "menu+ok"}), ("/api/key", {"key": "menu", "action": "repeat"}),
            ("/api/touch", {"x": 721, "y": 480}), ("/api/touch", {"x": True, "y": 1}),
            ("/api/touch", {"x": 1, "y": -1}), ("/api/eye", {"position": True}),
            ("/api/eye", ["near"]),
            ("/api/mode", {"mode": "INVALID"}), ("/api/mode", {"mode": 123}),
            ("/api/mode", {"adc": -1}), ("/api/mode", {"adc": 4096}),
            ("/api/mode", {"adc": True}), ("/api/mode", {"adc": "1531"}),
            ("/api/mode", {}), ("/api/mode", {"mode": "M", "adc": 1531}),
        ):
            with self.subTest(path=path, body=body):
                status, _, data = self.request(path, body)
                self.assertEqual(status, 400)
                self.assertIn("error", json.loads(data))
        self.assertEqual(self.qmp.calls, [])

    def test_loopback_binding_and_origin(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        with self.assertRaises(ValueError):
            create_server(host="0.0.0.0", port=0, dry_run=True)
        for headers in ({"Host": "outside.example"}, {"Origin": "https://outside.example"}):
            status, _, _ = self.request("/api/key", {"key": "menu"}, headers=headers)
            self.assertEqual(status, 403)
        self.assertEqual(self.qmp.calls, [])

    def test_unavailable_qmp_and_unconfigured_card(self):
        class OfflineQmp:
            def execute(self, *_):
                raise QmpError("monitor offline")

        server = create_server(port=0, qmp=OfflineQmp())
        self.serve(server)
        status = self.get_json("/api/status", server=server)
        self.assertIsNone(status["qemu"])
        self.assertFalse(status["sd_available"])
        self.assertEqual(self.request("/api/frame", server=server)[0], 503)
        self.assertEqual(self.request("/api/sd/list", server=server)[0], 400)


class QmpTests(unittest.TestCase):
    def test_tcp_monitor_negotiation_events_and_error(self):
        requests = []

        class Monitor(socketserver.StreamRequestHandler):
            def send(self, reply):
                self.wfile.write(json.dumps(reply).encode() + b"\r\n")

            def handle(self):
                self.send({"QMP": {"version": {}, "capabilities": []}})
                for _ in range(2):
                    request = json.loads(self.rfile.readline())
                    requests.append(request)
                    self.send({"event": "STOP"})
                    if request["execute"] == "query-status":
                        self.send({"return": {"running": True, "status": "running"}})
                    elif request["execute"] == "qmp_capabilities":
                        self.send({"return": {}})
                    else:
                        self.send({"error": {"class": "GenericError", "desc": "unsupported"}})

        with socketserver.TCPServer(("127.0.0.1", 0), Monitor) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            thread.start()
            try:
                client = QmpClient(f"tcp:127.0.0.1:{server.server_address[1]}")
                self.assertTrue(client.execute("query-status")["running"])
                args = {"path": "/machine", "property": "eye-near", "value": True}
                with self.assertRaisesRegex(QmpError, "qom-set: unsupported"):
                    client.execute("qom-set", args)
            finally:
                server.shutdown()
                thread.join(3)
        self.assertEqual(requests, [
            {"execute": "qmp_capabilities"}, {"execute": "query-status"},
            {"execute": "qmp_capabilities"}, {"execute": "qom-set", "arguments": args},
        ])


if __name__ == "__main__":
    unittest.main()
