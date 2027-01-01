"""Local, single-user comparison studio."""

import argparse
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
import zipfile
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import imageio_ffmpeg
import runtime as rt
from engine import measure, render
from runtime import MODELS, installed

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
HOME = (
    Path(os.environ.get("VOICE_STUDIO_HOME", Path.home() / ".voice-clone-studio"))
    .expanduser()
    .resolve()
)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
REFS, RUNS = HOME / "Recordings", HOME / "Comparisons"
SCRIPTS = {
    r[0]: " ".join(r[5]) for r in json.loads((WEB / "scripts.json").read_text(encoding="utf-8"))
}
CHECK_NAME = "07-Real-Check"
ID = r"[0-9a-f]{32}"
LOCK = threading.RLock()
active = None
limit = 64 * 1024**2
static = {"/": ("text/html; charset=utf-8", WEB / "index.html")}
for name in (
    "microphone.js",
    "capture.js",
    "lab.js",
    "style.css",
    "inter.woff2",
    "space-grotesk.woff2",
    "scripts.json",
):
    kind = {
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css",
        ".woff2": "font/woff2",
        ".json": "application/json",
    }
    static["/" + name] = (kind[Path(name).suffix], WEB / name)

installation = {"busy": False, "key": "", "message": "", "error": ""}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(ID, value):
        raise ValueError("Invalid item ID.")
    return value


def metadata():
    details = {
        "vox": "2B · 8-bit MLX" if rt.MLX else "2B · CPU",
        "qwen": "1.7B Base · 8-bit MLX" if rt.MLX else "0.6B Base · CPU",
        "omni": "32 steps · Noncommercial",
    }
    entries = {
        k: dict(
            detail=details[k],
            size=round(sum(f["size"] for f in rt.manifest(k)["files"].values()) / 1e9, 2),
            legacy=(k == "qwen" and not rt.MLX),
        )
        for k in MODELS
    }
    qwen = entries["qwen"]
    if rt.OS == "windows":
        qwen["hint"] = rt.nvidia.status()["message"]
        if rt.gpu_available():
            profiles = {}
            for key in (rt.QWEN_GPU, "qwen"):
                profiles[key] = dict(
                    detail="1.7B Base · NVIDIA" if key == rt.QWEN_GPU else "0.6B Base · CPU",
                    size=round(sum(f["size"] for f in rt.manifest(key)["files"].values()) / 1e9, 2),
                    ready=installed(key),
                )
            qwen.update(profiles=profiles, default=rt.default_qwen())
    return entries


def install(key):
    def progress(message):
        with LOCK:
            installation.update(message=message)

    try:
        rt.setup_model(key, progress)
    except Exception as e:
        print("Setup error:", e, file=sys.stderr)
        with LOCK:
            installation.update(
                error=(
                    str(e)
                    if isinstance(e, RuntimeError)
                    or (isinstance(e, OSError) and str(e).startswith("Free "))
                    else "Setup failed. Check your connection and disk space, then retry."
                    + (" You can also choose 0.6B CPU." if key == rt.QWEN_GPU else "")
                )
            )
    finally:
        with LOCK:
            installation.update(busy=False)


def read(folder):
    if (
        folder.is_symlink()
        or (folder / "data.json").is_symlink()
        or not re.fullmatch(ID, folder.name)
        or not (folder / "data.json").is_file()
    ):
        raise ValueError("This item no longer exists.")
    data = json.loads((folder / "data.json").read_text(encoding="utf-8"))
    if data.get("id") != folder.name:
        raise ValueError("Invalid recording metadata.")
    return data


def save(folder, data):
    with LOCK:
        temp = folder / "next.json"
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(folder / "data.json")


def items(base):
    return sorted(
        (
            read(p.parent)
            for p in base.glob("*/data.json")
            if re.fullmatch(ID, p.parent.name) and not p.parent.is_symlink()
        ),
        key=lambda x: -x["created"],
    )


def clean(value, n, required=True):
    if (
        not isinstance(value, str)
        or len(value) > n
        or "\x00" in value
        or (required and not value.strip())
    ):
        raise ValueError("Check the length and content of the text fields.")
    return value.strip()


def decode(src, target, start=0, length=181):
    result = subprocess.run(
        [
            FFMPEG,
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,mp3,wav,aiff,flac,ogg,caf,aac,matroska,webm",
            "-i",
            str(src),
            "-ss",
            str(start),
            "-t",
            str(length),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            str(target),
        ],
        capture_output=True,
        timeout=45,
    )
    if result.returncode:
        raise ValueError("Cannot read that recording. Try a WAV or M4A file.")
    return measure(target)


def add_ref(filename, body, microphone=False):
    name = Path(filename).name
    ext = Path(name).suffix.lower()
    if ext not in (
        ".m4a",
        ".wav",
        ".mp3",
        ".aac",
        ".aif",
        ".aiff",
        ".flac",
        ".caf",
        ".ogg",
        ".webm",
    ):
        raise ValueError("Choose an audio file such as M4A, WAV or MP3.")
    take = Path(name).stem
    if microphone and ((take not in SCRIPTS and take != "08-Free") or ext != ".wav"):
        raise ValueError("Select a recording script.")
    check = bool(re.fullmatch(r"07-Real-Check(?: ?[(-]?[0-9]+[)]?)?", take, re.IGNORECASE))
    if check:
        take = CHECK_NAME
    folder = (HOME / "ListeningChecks" if check else REFS) / uuid.uuid4().hex
    folder.mkdir()
    try:
        src = folder / ("original" + ext)
        src.write_bytes(body)
        stats = decode(src, folder / "memo.wav")
        if stats["duration"] < 3:
            raise ValueError("Please choose at least 3 seconds of continuous speech.")
        info = dict(
            id=folder.name,
            name="Free recording"
            if microphone and take == "08-Free"
            else Path(name).stem[:70] or "My recording",
            created=time.time(),
            transcript="",
            start=0,
            end=min(20, stats["duration"]),
            **stats,
        )
        if microphone or check:
            if stats["duration"] > 30:
                raise ValueError("Record a maximum of 30 seconds.")
            info.update(
                transcript=SCRIPTS.get(take, ""),
                end=stats["duration"],
                script=take,
                purpose="listening" if check else "reference",
                microphone=microphone,
            )
        save(folder, info)
        return info
    except Exception:
        shutil.rmtree(folder)
        raise


def edit_ref(data):
    folder = REFS / identifier(data.get("id"))
    ref = read(folder)
    start, end = float(data["start"]), float(data["end"])
    if not (0 <= start < end <= ref["duration"] and 3 <= round(end - start, 3) <= 30):
        raise ValueError("Choose a 3–30 second excerpt.")
    ref.update(
        name=clean(data["name"], 70),
        transcript=clean(data["transcript"], 1200, False),
        start=start,
        end=end,
    )
    save(folder, ref)
    return ref


def run(job):
    global active
    folder = RUNS / job["id"]
    audio = folder / "reference.wav"
    try:
        for key, take in job["takes"].items():
            take["status"] = "running"
            save(folder, job)
            try:
                if not installed(take.get("variant", key)):
                    raise RuntimeError("Model files are incomplete. Check setup and try again.")
                take.update(render(key, job, audio, folder))
            except Exception as exc:
                take.update(status="failed", error=str(exc)[:200])
            save(folder, job)
    finally:
        with LOCK:
            active = None


def start(data):
    global active
    if active or installation["busy"]:
        raise ValueError("Wait for setup or generation to finish.")
    if data.get("consent") is not True:
        raise ValueError("Confirm this is your own voice or you have permission to clone it.")
    ref = read(REFS / identifier(data.get("ref")))
    # Replay a historical excerpt without overwriting a newer default for the memo.
    if data.get("source"):
        previous = read(RUNS / identifier(data["source"]))
        if previous["ref"] != ref["id"]:
            raise ValueError("The recording has changed.")
        for field in ("start", "end", "transcript"):
            ref[field] = previous[field]
    elif "transcript" in data:
        start_sec, end_sec = float(data["start"]), float(data["end"])
        if not (
            0 <= start_sec < end_sec <= ref["duration"] and 3 <= round(end_sec - start_sec, 3) <= 30
        ):
            raise ValueError("Choose a 3–30 second excerpt.")
        ref.update(start=start_sec, end=end_sec, transcript=data["transcript"])
    transcript = clean(ref["transcript"], 1200)
    lang = data.get("lang")
    if lang not in ("auto", "en", "hi"):
        raise ValueError("Choose a language.")
    if not isinstance(data.get("models"), list) or any(k not in MODELS for k in data["models"]):
        raise ValueError("Unknown model selection.")
    keys = [k for k in MODELS if k in data["models"] and not (lang == "hi" and k == "qwen")]
    variants = {k: k for k in keys}
    if "qwen" in keys:
        variant = data.get("qwen_variant", "qwen")
        if variant not in rt.QWEN_KEYS or not rt.allowed(variant):
            raise ValueError("Choose an available Qwen version.")
        variants["qwen"] = variant
    if not keys or not all(installed(k) for k in variants.values()):
        raise ValueError("Select at least one available model.")
    text = clean(data["text"], 500)
    folder = RUNS / uuid.uuid4().hex
    folder.mkdir()
    try:
        memo = REFS / ref["id"] / "memo.wav"
        if memo.is_symlink():
            raise ValueError("Recording cannot be a symbolic link.")
        stats = decode(memo, folder / "reference.wav", ref["start"], ref["end"] - ref["start"])
        job = dict(
            id=folder.name,
            created=time.time(),
            ref=ref["id"],
            name=ref["name"],
            start=ref["start"],
            end=ref["end"],
            reference=stats,
            transcript=transcript,
            lang=lang,
            text=text,
            favorite="",
            takes={k: dict(status="queued", variant=variants[k]) for k in keys},
        )
        save(folder, job)
    except Exception:
        shutil.rmtree(folder)
        raise
    active = job["id"]
    threading.Thread(target=run, args=(job,), daemon=False).start()
    return job


def api(route, data):
    if not isinstance(data, dict):
        raise ValueError("Invalid request.")
    if route == "/install":
        key = data["key"]
        if not rt.allowed(key) or set(data) != {"key"}:
            raise ValueError("Unknown setup option.")
        if active or installation["busy"]:
            raise ValueError("Wait for setup or generation to finish.")
        installation.update(busy=True, key=key, message="Preparing setup", error="")
        threading.Thread(target=install, args=(key,), daemon=True).start()
        return dict(installation)
    if route == "/recording":
        return edit_ref(data)
    if route == "/compare":
        return start(data)
    if route == "/favorite":
        folder = RUNS / identifier(data["id"])
        job = read(folder)
        key = data["key"]
        if key != "" and key not in MODELS:
            raise ValueError("Unknown model.")
        if active == job["id"] or (key and job["takes"].get(key, {}).get("status") != "ready"):
            raise ValueError("Wait for the comparison to finish.")
        job["favorite"] = key
        save(folder, job)
        return job
    if route == "/remove":
        base = {"ref": REFS, "job": RUNS, "check": HOME / "ListeningChecks"}[data["kind"]]
        folder = base / identifier(data["id"])
        read(folder)
        if active and (active == folder.name or read(RUNS / active)["ref"] == folder.name):
            raise ValueError("Wait for this comparison to finish.")
        if base == REFS and any(j["ref"] == folder.name for j in items(RUNS)):
            raise ValueError("Remove comparisons for this recording first.")
        shutil.rmtree(folder)
        return {}
    raise ValueError("Unknown action.")


def export_wavs(ident):
    folder = RUNS / identifier(ident)
    job = read(folder)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, mode="w") as archive:
        for k, model in MODELS.items():
            if job["takes"].get(k, {}).get("status") == "ready":
                file = folder / (k + ".wav")
                if file.is_file() and not file.is_symlink():
                    archive.writestr(f"AI-{model}.wav", file.read_bytes())
        if not archive.namelist():
            raise ValueError("No generated takes available.")
    return payload.getvalue()


class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        pass

    def respond(self, data, kind="application/json", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        start, end = 0, len(data) - 1
        length = len(data)
        byte_range = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if byte_range and kind == "audio/wav":
            start = int(byte_range[1])
            end = min(end, int(byte_range[2] or end))
            if start > end:
                return self.send_error(416)
            status = 206
            data = data[start : end + 1]
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        if kind == "application/zip":
            self.send_header("Content-Disposition", 'attachment; filename="AI-voice-takes.zip"')
        if kind == "audio/wav":
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{length}")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        return (
            self.headers.get("Host") == self.server.host
            and self.headers.get("Origin", self.server.url) == self.server.url
        )

    def authorized(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(self.server.cookie)
            return cookie and secrets.compare_digest(cookie.value, self.server.token)
        except (TypeError, CookieError):
            return False

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        route = urlsplit(self.path).path
        if route == "/open/" + self.server.token:
            self.send_response(303)
            self.send_header(
                "Set-Cookie",
                f"{self.server.cookie}={self.server.token}; HttpOnly; SameSite=Strict; Path=/",
            )
            self.send_header("Location", "/")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if not self.authorized():
            return self.send_error(403, "Open the private launch link in your terminal.")
        if route in static:
            kind, path = static[route]
            return self.respond(path.read_bytes(), kind)
        if route == "/state":
            with LOCK:
                state = dict(
                    refs=items(REFS),
                    checks=items(HOME / "ListeningChecks"),
                    jobs=items(RUNS),
                    active=active,
                    models={k: installed(k) for k in MODELS},
                    setup=dict(installation),
                    engines=metadata(),
                )
            return self.respond(state)
        export = re.fullmatch(f"/export/({ID})[.]zip", route)
        if export:
            try:
                return self.respond(export_wavs(export[1]), "application/zip")
            except (ValueError, OSError):
                return self.send_error(404)
        match = re.fullmatch(f"/audio/({ID})/(memo|check|reference|vox|qwen|omni)[.]wav", route)
        if match and route.endswith(".wav"):
            ident, key = match.groups()
            folder = (REFS if key == "memo" else RUNS) / ident
            if key == "check":
                folder = HOME / "ListeningChecks" / ident
                key = "memo"
            file = folder / (key + ".wav")
            if (
                not folder.is_symlink()
                and not file.is_symlink()
                and file.is_file()
                and (
                    key in ("memo", "reference")
                    or read(folder)["takes"].get(key, {}).get("status") == "ready"
                )
            ):
                return self.respond(file.read_bytes(), "audio/wav")
        self.send_error(404)

    def do_POST(self):
        if not self.allowed() or not self.authorized() or self.headers.get("X-Voice-Studio") != "1":
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= (limit if self.path in ("/import", "/record") else 16000):
                raise ValueError("Use a nonempty recording under 64 MB.")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("Incomplete request.")
            with LOCK:
                if self.server.stopping:
                    raise ValueError("The studio is stopping.")
                if self.path in ("/import", "/record"):
                    result = add_ref(
                        unquote(self.headers.get("X-Name", "")),
                        body,
                        microphone=self.path == "/record",
                    )
                elif self.path == "/shutdown":
                    if active or installation["busy"] or json.loads(body) != {"stop": True}:
                        raise ValueError("Finish any installation or comparison before stopping.")
                    self.server.stopping = True
                    result = {"stopped": True}
                else:
                    result = api(self.path, json.loads(body))
            try:
                self.respond(result)
            finally:
                if self.path == "/shutdown":
                    self.server.shutdown()
        except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
            self.respond(dict(error=str(exc)), status=400)


def setup():
    os.umask(0o077)
    for base in [REFS, RUNS, HOME / "ListeningChecks"]:
        base.mkdir(parents=True, exist_ok=True)
    for job in items(RUNS):
        if any(t["status"] in ("running", "queued") for t in job["takes"].values()):
            for take in job["takes"].values():
                if take["status"] in ("running", "queued"):
                    take.update(status="failed", error="Interrupted. Run a new comparison.")
            save(RUNS / job["id"], job)


def create_server(port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.stopping = False
    server.host = f"127.0.0.1:{server.server_port}"
    server.url = "http://" + server.host
    server.token = secrets.token_urlsafe(32)
    server.cookie = f"voice_{server.server_port}"
    server.link = server.url + "/open/" + server.token
    return server


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--no-open", action="store_true")
    args.add_argument("--port", type=int, default=8766)
    opt = args.parse_args()
    try:
        server = create_server(opt.port)
    except OSError as exc:
        sys.exit("Could not bind the local port. Close the previous session and retry. " + str(exc))
    with server, rt.session_lock(rt.STORE), rt.session_lock(HOME):
        setup()
        print("Voice Clone Studio • open this private link • Ctrl+C to stop", flush=True)
        print(server.link, flush=True)
        if not opt.no_open:
            webbrowser.open(server.link)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
