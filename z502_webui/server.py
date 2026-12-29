# SPDX-License-Identifier: GPL-2.0-or-later
"""Local HTTP adapter for the Z50II QMP and SD export tools."""

from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path, PurePosixPath
import shutil
import struct
from tempfile import TemporaryDirectory
from threading import Lock
import time
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import ZipFile
import zlib

from tools import audit_media_c103, sd_export

from .qmp_client import QmpClient, QmpError


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
WIDTH, HEIGHT = 720, 480
FRAME_INTERVAL = 1 / 3
PRESS_TIME = 0.12
KEY_PRESS_TIME = 0.35
MENU_PRESS_TIME = 0.55
KEYS = (
    "half", "full", "menu", "i", "disp", "play", "delete", "zoom-in", "zoom-out",
    "up", "down", "left", "right", "ok", "af-on", "fn", "movie",
)
MODE_DIAL_ADC = {
    "P": 118,
    "S": 490,
    "A": 1010,
    "M": 1531,
    "U3": 2034,
    "U2": 2535,
    "U1": 3048,
    "SCN": 3571,
    "AUTO": 3964,
}
ADC_TO_MODE = {adc: name for name, adc in MODE_DIAL_ADC.items()}
GUI = Path(__file__).with_name("gui.html")
MOCK_JPG = b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAAQABABAREA/8QAFQABAQAAAAAAAA"
    "AAAAAAAAAACAf/xAAWEAADAAAAAAAAAAAAAAAAAAAABkP/2gAIAQEAAD8AnSXMRKXMOyXMRKXM/9k="
)


def qom_set(qmp, property_name, value):
    qmp.execute("qom-set", {"path": "/machine", "property": property_name, "value": value})


CAPTURE_STATE_PATHS = "/machine/z9lab"
CAPTURE_STATE_PROPS = (
    "primary-d980-single-frame-state",
    "engine152c-he-still-state",
    "engine15e2-jpeg-state",
)


def _capture_int(state, key):
    value = state.get(key, 0) if isinstance(state, dict) else 0
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def capture_stats(qmp):
    """Read-only summary of the M4/M5 still-capture state machines."""
    rows = {}
    for name in CAPTURE_STATE_PROPS:
        try:
            reply = qmp.execute("qom-get", {"path": CAPTURE_STATE_PATHS, "property": name})
        except QmpError:
            reply = {}
        rows[name] = reply if isinstance(reply, dict) else {}
    d980 = rows["primary-d980-single-frame-state"]
    he = rows["engine152c-he-still-state"]
    jpeg = rows["engine15e2-jpeg-state"]
    return {
        "d980_frames": _capture_int(d980, "frames"),
        "he_jobs": _capture_int(he, "jobs"),
        "he_acks": _capture_int(he, "acks"),
        "jpeg_jobs": _capture_int(jpeg, "jobs"),
    }


class MockQmp:
    """Exercise the same command paths with a synthetic monitor and LCD."""

    def __init__(self):
        self.properties = {"mcu-keys": "", "touch": "up", "eye-near": False, "mcu-mode-adc": None}
        self.running = True
        self.status = "running"
        self.resets = 0
        self._paused_offset = None
        # M4/M5 still-capture counters, read-only via qom-get /machine/z9lab.
        self.capture_state = {
            "primary-d980-single-frame-state": {"frames": 0},
            "engine152c-he-still-state": {"jobs": 0, "acks": 0},
            "engine15e2-jpeg-state": {"jobs": 0},
        }

    def execute(self, command, arguments=None):
        if command == "query-status":
            return {"status": self.status, "running": self.running}
        if command == "stop":
            if self.running:
                self._paused_offset = int(time.monotonic() * 30) % (HEIGHT - 8)
            self.running = False
            self.status = "paused"
            return {}
        if command == "cont":
            self.running = True
            self.status = "running"
            self._paused_offset = None
            return {}
        if command == "system_reset":
            self.running = True
            self.status = "running"
            self.resets += 1
            self._paused_offset = None
            self.properties["mcu-keys"] = ""
            self.properties["touch"] = "up"
            self.capture_state = {
                "primary-d980-single-frame-state": {"frames": 0},
                "engine152c-he-still-state": {"jobs": 0, "acks": 0},
                "engine15e2-jpeg-state": {"jobs": 0},
            }
            return {}
        if command == "qom-get":
            name = arguments["property"]
            if name in self.capture_state:
                return dict(self.capture_state[name])
            raise QmpError(f"unknown qom property: {name}")
        if command == "qom-set":
            if arguments["property"] == "mcu-mode-adc" and not isinstance(arguments["value"], str):
                raise QmpError("Invalid parameter type for 'mcu-mode-adc', expected: string")
            self.properties[arguments["property"]] = arguments["value"]
            if arguments["property"] == "mcu-keys" and "full" in str(arguments["value"]).split("+"):
                self._simulate_shot()
            return {}
        if command == "screendump":
            bands = ((32, 39, 53), (57, 77, 98), (129, 152, 154),
                     (217, 195, 147), (215, 165, 64), (232, 229, 198))
            row = b"".join(bytes(color) * (WIDTH // len(bands)) for color in bands)
            bar = bytes((246, 214, 82)) * WIDTH
            if not self.running and self._paused_offset is not None:
                offset = self._paused_offset
            else:
                offset = int(time.monotonic() * 30) % (HEIGHT - 8)
            pixels = row * offset + bar * 8 + row * (HEIGHT - offset - 8)
            Path(arguments["filename"]).write_bytes(f"P6\n{WIDTH} {HEIGHT}\n255\n".encode() + pixels)
            return {}
        raise QmpError(f"Unsupported simulated QMP command: {command}")

    def _simulate_shot(self):
        """A dry-run shutter press bumps the same counters a real capture would."""
        self.capture_state["primary-d980-single-frame-state"]["frames"] += 1
        self.capture_state["engine152c-he-still-state"]["jobs"] += 1
        self.capture_state["engine152c-he-still-state"]["acks"] += 1
        self.capture_state["engine15e2-jpeg-state"]["jobs"] += 1


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def frame_png(ppm):
    """Read the P6 header written by QEMU and fit the scanout to the touch grid."""
    try:
        magic, geometry, max_value, pixels = ppm.split(b"\n", 3)
        width, height = map(int, geometry.split())
    except ValueError as exc:
        raise QmpError("Invalid QEMU screendump header") from exc
    if (magic != b"P6" or max_value.strip() != b"255" or width <= 0 or height <= 0
            or len(pixels) != width * height * 3):
        raise QmpError("Invalid QEMU RGB screendump")

    stride = width * 3
    offsets = [x * width // WIDTH * 3 for x in range(WIDTH)]

    def rows():
        for y in range(HEIGHT):
            start = (y * height // HEIGHT) * stride
            row = pixels[start:start + stride]
            if width != WIDTH:
                row = b"".join(row[x:x + 3] for x in offsets)
            yield b"\0" + row

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
            + png_chunk(b"IDAT", zlib.compress(b"".join(rows()), level=1)) + png_chunk(b"IEND", b""))


class Camera:
    def __init__(self, qmp, *, on_restart=None, session_dir=None):
        self.qmp = qmp
        self.on_restart = on_restart
        self.input_lock = Lock()
        self.lifecycle_lock = Lock()
        self.held = set()
        self.keys_dirty = False
        self.touch_dirty = False
        self.dial_mode = None
        self.mode_adc = None
        self.frame_lock = Lock()
        self.frame_data = b""
        self.frame_time = float("-inf")
        self._owned_session_dir = None
        if session_dir is None:
            self._owned_session_dir = TemporaryDirectory(prefix="z502-webui-session-")
            self.session_dir = Path(self._owned_session_dir.name)
        else:
            self.session_dir = Path(session_dir)
            self.session_dir.mkdir(parents=True, exist_ok=True)

    def _write_keys(self, keys):
        self.keys_dirty = True
        qom_set(self.qmp, "mcu-keys", "+".join(key for key in KEYS if key in keys))
        self.keys_dirty = bool(keys)

    def key(self, body):
        key = body.get("key")
        action = body.get("action", "tap")
        if key == "ae-af-lock":
            key = "af-on"
        if key not in KEYS or action not in ("press", "release", "tap"):
            raise ValueError("Expected a Z50II key and press, release or tap")
        with self.input_lock:
            if action == "tap":
                if key not in self.held:
                    hold = MENU_PRESS_TIME if key == "menu" else KEY_PRESS_TIME
                    try:
                        self._write_keys(self.held | {key})
                        time.sleep(hold)
                    finally:
                        self._write_keys(self.held)
            else:
                keys = self.held | {key} if action == "press" else self.held - {key}
                self._write_keys(keys)
                self.held = keys
            return {"held": [name for name in KEYS if name in self.held]}

    def _touch(self, value):
        self.touch_dirty = True
        qom_set(self.qmp, "touch", value)
        self.touch_dirty = value != "up"

    def touch(self, body):
        action = body.get("action", "tap")
        x, y = body.get("x"), body.get("y")
        if action not in ("press", "release", "tap"):
            raise ValueError("Expected touch press, release or tap")
        if action != "release" and (
            type(x) is not int or type(y) is not int or not (0 <= x <= WIDTH and 0 <= y <= HEIGHT)
        ):
            raise ValueError(f"Touch coordinates must be integers in 0..{WIDTH} × 0..{HEIGHT}")
        with self.input_lock:
            if action == "tap":
                try:
                    self._touch(f"{x}:{y}")
                    time.sleep(PRESS_TIME)
                finally:
                    self._touch("up")
            else:
                self._touch("up" if action == "release" else f"{x}:{y}")
        return {"action": action}

    def eye(self, body):
        position = body.get("position")
        if position not in ("near", "far"):
            raise ValueError("Expected eye position near or far")
        with self.input_lock:
            qom_set(self.qmp, "eye-near", position == "near")
        return {"position": position}

    def mode(self, body):
        has_mode = "mode" in body
        has_adc = "adc" in body
        if has_mode == has_adc:
            raise ValueError("Expected either mode or adc")
        if has_mode:
            raw_mode = body["mode"]
            if not isinstance(raw_mode, str):
                raise ValueError("Mode must be a string")
            name = raw_mode.strip().upper()
            if name not in MODE_DIAL_ADC:
                raise ValueError(f"Unknown mode dial position: {raw_mode}")
            adc = MODE_DIAL_ADC[name]
        else:
            adc = body["adc"]
            if type(adc) is not int or not (0 <= adc <= 4095):
                raise ValueError("Mode ADC must be an integer in 0..4095")
            name = ADC_TO_MODE.get(adc)
        with self.input_lock:
            qom_set(self.qmp, "mcu-mode-adc", str(adc))
            self.dial_mode = name
            self.mode_adc = adc
        return {"ok": True, "mode": name, "adc": adc}

    def _invalidate_frame(self):
        with self.frame_lock:
            self.frame_time = float("-inf")
            self.frame_data = b""

    def _clear_input_state(self):
        with self.input_lock:
            self.held.clear()
            self.keys_dirty = False
            self.touch_dirty = False

    def _query_status_safe(self):
        try:
            return self.qmp.execute("query-status")
        except QmpError:
            return None

    def pause(self, _body=None):
        with self.lifecycle_lock:
            self.qmp.execute("stop")
            return {"ok": True, "action": "pause", "qemu": self._query_status_safe()}

    def resume(self, _body=None):
        with self.lifecycle_lock:
            self.qmp.execute("cont")
            with self.frame_lock:
                self.frame_time = float("-inf")
            return {"ok": True, "action": "resume", "qemu": self._query_status_safe()}

    def restart(self, _body=None):
        with self.lifecycle_lock:
            self.release_inputs()
            self._clear_input_state()
            self._invalidate_frame()
            if self.on_restart is not None:
                extra = self.on_restart()
                status = self._query_status_safe()
                reply = {"ok": True, "action": "restart", "mode": "process", "qemu": status}
                if isinstance(extra, dict):
                    reply.update(extra)
                return reply
            self.qmp.execute("system_reset")
            status = self._query_status_safe()
            reply = {"ok": True, "action": "restart", "mode": "qmp", "qemu": status}
            if status is None:
                reply["warning"] = (
                    "QMP disconnected after system_reset "
                    "(QEMU may have exited if started with -no-reboot)"
                )
            return reply

    def frame(self):
        with self.frame_lock:
            started = time.monotonic()
            if started - self.frame_time >= FRAME_INTERVAL:
                path = self.session_dir / "frame.ppm"
                try:
                    self.qmp.execute("screendump", {"filename": str(path), "format": "ppm"})
                    self.frame_data = frame_png(path.read_bytes())
                finally:
                    path.unlink(missing_ok=True)
                self.frame_time = started
            return self.frame_data

    def close(self):
        if self._owned_session_dir is not None:
            self._owned_session_dir.cleanup()
            self._owned_session_dir = None

    def release_inputs(self):
        with self.input_lock:
            for active, name, value in ((self.keys_dirty, "mcu-keys", ""),
                                        (self.touch_dirty, "touch", "up")):
                if active:
                    try:
                        qom_set(self.qmp, name, value)
                    except QmpError as exc:
                        print(f"Could not release {name}: {exc}")
            self.held.clear()
            self.keys_dirty = False
            self.touch_dirty = False


def file_kind(path):
    """Classify a DCIM capture by suffix: jpg, nef or other."""
    suffix = Path(str(path)).suffix.lower()
    if suffix == ".jpg":
        return "jpg"
    if suffix == ".nef":
        return "nef"
    return "other"


def classify_manifest(manifest):
    """Add file kind, byte size, pairing flags and totals to an sd_export manifest."""
    files = [dict(row) for row in manifest.get("files", [])]
    stems = {}
    for row in files:
        stem = Path(str(row.get("path", ""))).with_suffix("").as_posix().casefold()
        stems.setdefault(stem, set()).add(file_kind(row.get("path")))
    for row in files:
        stem = Path(str(row.get("path", ""))).with_suffix("").as_posix().casefold()
        kinds = stems.get(stem, set())
        row["kind"] = file_kind(row.get("path"))
        row["size"] = row.get("size", 0)
        row["paired"] = bool({"jpg", "nef"} <= kinds)
    return {
        "files": files,
        "jpg_count": sum(row["kind"] == "jpg" for row in files),
        "nef_count": sum(row["kind"] == "nef" for row in files),
        "other_count": sum(row["kind"] == "other" for row in files),
        "paired_count": sum(row["kind"] == "jpg" and row.get("paired") for row in files),
        "total_bytes": sum(row["size"] for row in files if isinstance(row["size"], int)),
    }


def check_download_path(relative):
    """Reject any path that could escape the exported DCIM tree."""
    if "\x00" in relative:
        raise ValueError("Invalid download path")
    text = relative.replace("\\", "/")
    if not text or text.startswith("/") or ":" in text:
        raise ValueError("Invalid download path")
    parts = PurePosixPath(text).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid download path")
    if parts[0] != "DCIM":
        raise ValueError("Downloads are limited to the DCIM directory")
    return PurePosixPath(*parts).as_posix()


class Card:
    """Read an offline card with the same export and audit code as the CLI tools."""

    def __init__(self, image, qemu_img, dry_run):
        self.image = Path(image).absolute() if image is not None else None
        self.qemu_img = qemu_img
        self.dry_run = dry_run
        self.lock = Lock()

    @property
    def available(self):
        return self.dry_run or self.image is not None

    def list(self, output=None):
        if not self.available:
            raise ValueError("Start the WebUI with --sd-image pointing to an offline card image")
        if not self.dry_run:
            return classify_manifest(sd_export.export(self.image, output, qemu_img=self.qemu_img))

        name = "DCIM/100NZ502/DSC_0001.JPG"
        report = {"files": [{"path": name, "size": len(MOCK_JPG), "sha256": sha256(MOCK_JPG).hexdigest()}],
                  "jpg_count": 1, "nef_count": 0}
        if output is not None:
            photo = output / name
            photo.parent.mkdir(parents=True)
            photo.write_bytes(MOCK_JPG)
            (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return classify_manifest(report)

    def download(self, relative):
        """Return (name, bytes) for one DCIM capture after path-traversal checks."""
        if not self.available:
            raise ValueError("Start the WebUI with --sd-image pointing to an offline card image")
        checked = check_download_path(relative)
        report = self.list()
        for row in report["files"]:
            if str(row.get("path", "")).replace("\\", "/") == checked:
                break
        else:
            raise ValueError("Unknown SD file")
        with self.exported() as (directory, manifest, _audit):
            path = directory.joinpath(*checked.split("/"))
            if not path.is_file():
                raise ValueError("Unknown SD file")
            return checked.rsplit("/", 1)[-1], path.read_bytes()

    @contextmanager
    def exported(self):
        with TemporaryDirectory(prefix="z502-card-") as directory:
            output = Path(directory, "export")
            with self.lock:
                manifest = self.list(output)
                (output / "manifest.json").write_text(
                    json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
                geometry = ((16, 16) if self.dry_run else
                            (audit_media_c103.DX_WIDTH, audit_media_c103.DX_HEIGHT))
                audit = []
                for item in manifest["files"]:
                    row = audit_media_c103.audit_file(output / item["path"], geometry, "none", None)
                    row["path"] = item["path"]
                    audit.append(row)
            yield output, manifest, {"files": audit, "sample": self.dry_run}


class WebUIHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def _headers(self, content_type, size, code=200, filename=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()

    def _send(self, content_type, data, code=200):
        self._headers(content_type, len(data), code)
        self.wfile.write(data)

    def _json(self, body, code=200):
        self._send("application/json; charset=utf-8", json.dumps(body).encode("utf-8"), code)

    def _body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected application/json request body")
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal() or len(length) > 4 or not 0 < int(length) <= 4096:
            raise ValueError("Expected a JSON body of up to 4096 bytes")
        body = json.loads(self.rfile.read(int(length)))
        if not isinstance(body, dict):
            raise ValueError("Expected a JSON object")
        return body

    def _optional_body(self):
        length = self.headers.get("Content-Length", "")
        if not length or length == "0":
            return {}
        return self._body()

    def _get(self, path, query=None):
        server = self.server
        query = query or {}
        if path == "/":
            self._send("text/html; charset=utf-8", GUI.read_bytes())
        elif path == "/api/status":
            status = {
                "mode": server.mode,
                "dial_mode": server.camera.dial_mode,
                "mode_adc": server.camera.mode_adc,
                "sd_available": server.card.available,
                "can_restart_process": server.camera.on_restart is not None,
            }
            try:
                status["qemu"] = server.camera.qmp.execute("query-status")
            except QmpError as exc:
                status.update(qemu=None, error=str(exc))
            status["capture_stats"] = capture_stats(server.camera.qmp)
            self._json(status)
        elif path == "/api/frame/download" or (
            path == "/api/frame" and query.get("download", ["0"])[0] in ("1", "true", "yes")
        ):
            data = server.camera.frame()
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self._headers("image/png", len(data), filename=f"z502-lcd-{stamp}.png")
            self.wfile.write(data)
        elif path == "/api/frame":
            self._send("image/png", server.camera.frame())
        elif path == "/api/sd/list":
            with server.card.lock:
                report = server.card.list()
            self._json(report)
        elif path.startswith("/api/sd/file/"):
            self._sd_file(path)
        elif path in ("/api/sd/audit", "/api/sd/export"):
            self._card_export(path)
        else:
            self._json({"error": "Unknown endpoint"}, 404)

    def _sd_file(self, path):
        """Serve one DCIM capture by its manifest path, refusing traversal."""
        relative = unquote(path[len("/api/sd/file/"):])
        name, data = self.server.card.download(relative)
        content_type = "image/jpeg" if name.lower().endswith(".jpg") else "application/octet-stream"
        self._headers(content_type, len(data), filename=name)
        self.wfile.write(data)

    def _card_export(self, path):
        with self.server.card.exported() as (directory, manifest, audit):
            if path == "/api/sd/audit":
                self._json({**audit, "manifest": manifest})
                return
            archive = directory.parent / "z50ii-sd.zip"
            with ZipFile(archive, "w") as bundle:
                bundle.write(directory / "manifest.json", "manifest.json")
                bundle.writestr("audit.json", json.dumps(audit, indent=2) + "\n")
                for item in manifest["files"]:
                    name = item["path"]
                    bundle.write(directory / name, name)
            with archive.open("rb") as stream:
                self._headers("application/zip", archive.stat().st_size, filename=archive.name)
                shutil.copyfileobj(stream, self.wfile)

    def _post(self, path, _query=None):
        camera = self.server.camera
        lifecycle = {
            "/api/vm/pause": camera.pause,
            "/api/vm/resume": camera.resume,
            "/api/vm/restart": camera.restart,
        }.get(path)
        if lifecycle is not None:
            self._json(lifecycle(self._optional_body()))
            return
        handler = {
            "/api/key": camera.key,
            "/api/touch": camera.touch,
            "/api/eye": camera.eye,
            "/api/mode": camera.mode,
        }.get(path)
        if handler is None:
            self._json({"error": "Unknown endpoint"}, 404)
            return
        self._json(handler(self._body()))

    def _handle(self, handler):
        try:
            hosts = self.headers.get_all("Host", [])
            origins = self.headers.get_all("Origin", [])
            if len(hosts) != 1 or hosts[0].lower() not in self.server.allowed_hosts or (
                origins and origins != [f"http://{hosts[0].lower()}"]
            ):
                self._json({"error": "This console only accepts requests from its local origin"}, 403)
                return
            parts = urlsplit(self.path)
            handler(parts.path, parse_qs(parts.query))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except ValueError as exc:
            self._json({"error": str(exc)}, 400)
        except (OSError, QmpError) as exc:
            self._json({"error": str(exc)}, 503)

    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def log_message(self, *_):
        pass


class WebUIServer(ThreadingHTTPServer):
    def server_close(self):
        camera = getattr(self, "camera", None)
        if camera is not None:
            camera.close()
        super().server_close()


def create_server(host=DEFAULT_HOST, port=DEFAULT_PORT, qmp_socket=".local/qmp.sock",
                  sd_image=None, qemu_img="qemu-img", *, dry_run=False, qmp=None,
                  on_restart=None, session_dir=None):
    if host not in (DEFAULT_HOST, "localhost"):
        raise ValueError("WebUI can only listen on 127.0.0.1")
    if qmp is None:
        qmp = MockQmp() if dry_run else QmpClient(qmp_socket)
    server = WebUIServer((DEFAULT_HOST, port), WebUIHandler)
    port = server.server_port
    server.allowed_hosts = {f"{name}:{port}" for name in (DEFAULT_HOST, "localhost")}
    if port == 80:
        server.allowed_hosts.update((DEFAULT_HOST, "localhost"))
    server.camera = Camera(qmp, on_restart=on_restart, session_dir=session_dir)
    server.card = Card(sd_image, qemu_img, dry_run)
    server.mode = "dry-run" if dry_run else "qmp"
    return server
