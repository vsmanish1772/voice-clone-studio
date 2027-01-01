"""Offline regression test. A temporary directory keeps all test data out of the library."""

import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server


def verify():
    source = server.HOME / "sample.m4a"
    subprocess.run(
        [
            server.FFMPEG,
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=9",
            "-ac",
            "2",
            "-ar",
            "44100",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    ref = server.add_ref("My sample.m4a", source.read_bytes())
    assert ref["rate"] == 24000 and 8.99 <= ref["duration"] <= 9.1
    assert (server.REFS / ref["id"] / "original.m4a").read_bytes() == source.read_bytes()
    assert len(ref["peaks"]) == 500
    ref.update(start=2, end=7, name="Variation A", transcript="Exact words.")
    server.api("/recording", ref)
    for start, end in [(2, 12), (2, 1), (3, 4)]:
        try:
            server.api("/recording", dict(ref, start=start, end=end))
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid trim accepted")

    def fake(key, job, audio, folder):
        if key == "vox":
            raise RuntimeError("simulated failure")
        assert server.measure(audio)["duration"] == 5
        (folder / (key + ".wav")).write_bytes(audio.read_bytes())
        return {"status": "ready"}

    with patch.object(server, "render", fake), patch.object(server, "installed", lambda k: True):
        job = server.api(
            "/compare",
            dict(
                consent=True,
                text="Trial line",
                ref=ref["id"],
                lang="hi",
                models=list(server.MODELS),
            ),
        )
        while server.active:
            time.sleep(0.02)
    job = server.read(server.RUNS / job["id"])
    assert set(job["takes"]) == {"vox", "omni"}
    assert job["takes"]["vox"]["status"] == "failed" and job["takes"]["omni"]["status"] == "ready"
    with zipfile.ZipFile(io.BytesIO(server.export_wavs(job["id"]))) as archive:
        assert archive.namelist() == ["AI-OmniVoice.wav"]
        assert archive.read("AI-OmniVoice.wav").startswith(b"RIFF")
    server.api("/favorite", dict(id=job["id"], key="omni"))
    server.api("/recording", dict(ref, start=0, end=4, transcript="Changed"))
    assert server.items(server.RUNS)[0]["favorite"] == "omni"
    assert server.items(server.RUNS)[0]["transcript"] == "Exact words."
    try:
        server.api("/remove", dict(kind="ref", id=ref["id"]))
    except ValueError:
        pass
    else:
        raise AssertionError("Deleted referenced recording")
    server.api("/remove", dict(kind="job", id=job["id"]))
    server.api("/remove", dict(kind="ref", id=ref["id"]))
    assert not server.items(server.REFS) and not server.items(server.RUNS)
    pcm = server.HOME / "test.wav"
    server.decode(source, pcm)
    take = server.add_ref("01-Natural.wav", pcm.read_bytes(), microphone=True)
    again = server.add_ref("01-Natural.wav", pcm.read_bytes(), microphone=True)
    assert take["transcript"] == server.SCRIPTS["01-Natural"] and take["id"] != again["id"]
    check = server.add_ref("07-Real-Check.wav", pcm.read_bytes(), microphone=True)
    assert not (server.REFS / check["id"]).exists()
    assert check["purpose"] == "listening" and len(server.items(server.REFS)) == 2
    assert (
        server.HOME / "ListeningChecks" / check["id"] / "original.wav"
    ).read_bytes() == pcm.read_bytes()
    try:
        server.api(
            "/compare", dict(consent=True, ref=check["id"], text="test", lang="en", models=["vox"])
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Listening check used as reference")
    server.api("/remove", dict(kind="check", id=check["id"]))


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        for name, path in [
            ("HOME", base),
            ("REFS", base / "Recordings"),
            ("RUNS", base / "Comparisons"),
        ]:
            context = patch.object(server, name, path)
            context.start()
            self.addCleanup(context.stop)
        server.setup()

    def test_audio_and_history(self):
        verify()

    @unittest.skipUnless(
        os.getenv("STUDIO_TEST_CHROME"), "Set STUDIO_TEST_CHROME for the headless UI test"
    )
    def test_browser(self):
        ready = threading.Event()
        original_get = server.Handler.do_GET

        def observe(handler):
            result = original_get(handler)
            if handler.path == "/state?ready" and handler.authorized():
                ready.set()
            return result

        # Inject an assertion only into this temporary copy served during the test.
        mime, source = server.static["/lab.js"]
        test_js = server.HOME / "lab.js"
        test_js.write_text(
            source.read_text(encoding="utf-8")
            + """
        const check = setInterval(() => {
          if (document.querySelectorAll('#results button.install').length === 3 &&
              document.getElementById('generate').disabled &&
              document.getElementById('status').textContent === '0 of 3 installed') {
            clearInterval(check);
            fetch('/state?ready');
          }
        }, 80);
        """,
            encoding="utf-8",
        )
        with (
            server.create_server(0) as httpd,
            patch.object(server, "installed", return_value=False),
            patch.object(server.Handler, "do_GET", observe),
            patch.dict(server.static, {"/lab.js": (mime, test_js)}),
        ):
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with subprocess.Popen(
                    [
                        os.environ["STUDIO_TEST_CHROME"],
                        "--headless",
                        "--disable-background-networking",
                        "--disable-component-update",
                        "--no-first-run",
                        "--disable-sync",
                        "--user-data-dir=" + str(server.HOME / "chrome"),
                        httpd.link,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                ) as browser:
                    try:
                        self.assertTrue(ready.wait(15), "First-run model list did not load")
                    finally:
                        browser.terminate()
                        try:
                            browser.wait(timeout=4)
                        except subprocess.TimeoutExpired:
                            browser.kill()
            finally:
                httpd.shutdown()
                thread.join()

    def test_nvidia_selection(self):
        rt = server.rt
        choose = rt.nvidia.choose
        self.assertIsNone(choose(12090, [(0, (8, 6), 8192)])["index"])
        self.assertIsNone(choose(13000, [])["index"])
        self.assertIsNone(choose(13000, [(0, (7, 0), 16384), (1, (8, 6), 4096)])["index"])
        self.assertFalse(choose(13000, [(0, (7, 5), 6144)])["recommended"])
        good = choose(13000, [(0, (8, 6), 8192), (1, (8, 9), 12288)])
        self.assertEqual(good["index"], 1)
        self.assertTrue(good["recommended"])
        with (
            patch.object(rt, "OS", "windows"),
            patch.object(rt, "MLX", False),
            patch.object(rt.nvidia, "status", return_value=good),
            patch.object(rt, "installed", return_value=False),
            patch.object(rt, "packages_ready", return_value=False),
            patch.object(server, "installed", return_value=False),
        ):
            self.assertEqual(rt.default_qwen(for_setup=True), "qwen-cuda")
            self.assertNotEqual(rt.venv("qwen-cuda"), rt.venv("qwen"))
            self.assertNotEqual(rt.model_path("qwen-cuda"), rt.model_path("qwen"))
            profile = server.metadata()["qwen"]
            self.assertEqual(profile["default"], "qwen-cuda")
            self.assertEqual(profile["profiles"]["qwen-cuda"]["size"], 4.54)
            self.assertTrue(rt.manifest("qwen-cuda")["repo"].endswith("-1.7B-Base"))
            self.assertIn("cu130", rt.lockfile("qwen-cuda").read_text())
            with patch.object(rt.subprocess, "run") as process:
                rt.worker("qwen-cuda", {"probe": True})
                params = json.loads(process.call_args.kwargs["input"])
                self.assertEqual(params["gpu_index"], 1)
                self.assertEqual(params["key"], "qwen")
                self.assertEqual(params["model"], str(rt.model_path("qwen-cuda")))
                self.assertEqual(process.call_args.kwargs["env"]["HF_HUB_OFFLINE"], "1")
                rt.worker("qwen", {"probe": True})
                self.assertIsNone(json.loads(process.call_args.kwargs["input"])["gpu_index"])
            with (
                patch.object(rt, "packages_ready", return_value=True),
                patch.object(rt, "setup_env"),
                patch.object(rt, "worker") as probe,
                patch.object(rt, "fetch") as fetch,
            ):
                probe.return_value.returncode = 1
                with self.assertRaisesRegex(RuntimeError, "CUDA test failed"):
                    rt.setup_model("qwen-cuda", lambda message: None)
                fetch.assert_not_called()
        with (
            patch.object(rt, "OS", "windows"),
            patch.object(rt, "MLX", False),
            patch.object(rt.nvidia, "status", return_value=choose(13000, [])),
        ):
            self.assertEqual(rt.default_qwen(for_setup=True), "qwen")
            self.assertNotIn("profiles", server.metadata()["qwen"])
            with self.assertRaises(ValueError):
                server.api("/install", {"key": "qwen-cuda"})

    def test_free_recording_and_qwen(self):
        source = server.HOME / "sample.wav"
        subprocess.run(
            [server.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=duration=4", str(source)],
            check=True,
        )
        ref = server.add_ref("08-Free.wav", source.read_bytes(), microphone=True)
        self.assertEqual(ref["transcript"], "")
        data = dict(
            ref=ref["id"],
            lang="en",
            models=["qwen"],
            consent=True,
            text="Example",
            qwen_variant="qwen-cuda",
        )
        with self.assertRaises(ValueError):
            server.api("/compare", data)
        server.api("/recording", dict(ref, transcript="Test tone"))
        with patch.object(server.rt, "gpu_available", return_value=False):
            with self.assertRaisesRegex(ValueError, "Qwen version"):
                server.api("/compare", data)
        with (
            patch.object(server.rt, "gpu_available", return_value=True),
            patch.object(server, "installed", side_effect=lambda k: k == "qwen-cuda"),
            patch.object(server, "render", return_value=dict(status="ready")) as render,
        ):
            job = server.api("/compare", data)
            for _ in range(200):
                if not server.active:
                    break
                time.sleep(0.01)
            self.assertFalse(server.active)
            self.assertEqual(render.call_count, 1)
            self.assertEqual(
                server.read(server.RUNS / job["id"])["takes"]["qwen"]["variant"], "qwen-cuda"
            )

    def test_session_lock(self):
        with server.rt.session_lock(server.HOME):
            with self.assertRaises(RuntimeError):
                with server.rt.session_lock(server.HOME):
                    self.fail("Second session should not acquire the same library")
        with server.rt.session_lock(server.HOME):
            pass

    def test_private_api(self):
        with server.create_server(0) as httpd:
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()

            def call(path, headers=None, body=None):
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                try:
                    conn.request("POST" if body else "GET", path, body, headers or {})
                    res = conn.getresponse()
                    return res.status, dict(res.getheaders()), res.read()
                finally:
                    conn.close()

            try:
                self.assertEqual(call("/state")[0], 403)
                status, headers, _ = call("/open/" + httpd.token)
                self.assertEqual(status, 303)
                self.assertIn("HttpOnly", headers["Set-Cookie"])
                auth = {"Cookie": headers["Set-Cookie"].split(";")[0]}
                self.assertEqual(call("/", auth)[0], 200)
                self.assertEqual(call("/scripts.json", auth)[0], 200)
                self.assertEqual(call("/state", {**auth, "Host": "other.test"})[0], 403)
                self.assertEqual(call("/state", {**auth, "Origin": "https://other.test"})[0], 403)
                self.assertEqual(call("/../studio.py", auth)[0], 404)
                self.assertEqual(call("/install", auth, "{}")[0], 403)
                self.assertEqual(
                    call("/install", {**auth, "X-Voice-Studio": "1"}, '{"key":"unknown"}')[0], 400
                )
                self.assertEqual(
                    set(json.loads(call("/state", auth)[2])["models"]), set(server.MODELS)
                )
                memo = server.REFS / ("a" * 32)
                memo.mkdir()
                (memo / "memo.wav").write_bytes(b"12345")
                status, headers, body = call(
                    "/audio/" + memo.name + "/memo.wav", {**auth, "Range": "bytes=1-2"}
                )
                self.assertEqual((status, body), (206, b"23"))
                self.assertEqual(headers["Content-Range"], "bytes 1-2/5")
                self.assertEqual(call("/shutdown", auth, '{"stop":true}')[0], 403)
                post = {**auth, "X-Voice-Studio": "1"}
                with patch.object(server, "active", "busy"):
                    self.assertEqual(call("/shutdown", post, '{"stop":true}')[0], 400)
                self.assertEqual(call("/shutdown", post, '{"stop":true}')[0], 200)
            finally:
                httpd.shutdown()
                thread.join()

    def test_inputs_and_installer(self):
        with self.assertRaisesRegex(ValueError, "permission"):
            server.api("/compare", {"consent": False})
        for bad in ["..", "a/../../x", "/abc", "a" * 33, "C:/data", "abc"]:
            with self.assertRaisesRegex(ValueError, "ID"):
                server.api("/remove", {"kind": "ref", "id": bad})
        with self.assertRaises(ValueError):
            server.api("/install", dict(key="qwen", url="unknown"))
        with self.assertRaises(ValueError):
            server.add_ref("unsupported.exe", b"")
        with (
            patch.object(server.rt, "setup_model") as installer,
            patch.object(server, "installation", dict(busy=False)),
        ):
            with server.LOCK:
                server.api("/install", dict(key="omni"))
                with self.assertRaisesRegex(ValueError, "Wait"):
                    server.api("/install", dict(key="qwen"))
            for _ in range(100):
                if not server.installation["busy"]:
                    break
                time.sleep(0.01)
            self.assertFalse(server.installation["busy"])
            self.assertEqual(installer.call_args.args[0], "omni")
        ident = "b" * 32
        ref = server.REFS / ident
        ref.mkdir()
        server.save(ref, dict(id=ident, created=1, transcript="A word."))
        with (
            patch.object(server, "installed", return_value=False),
            self.assertRaisesRegex(ValueError, "available"),
        ):
            server.api(
                "/compare", dict(consent=True, ref=ident, lang="en", models=["vox"], text="Test.")
            )

    def test_integrity(self):
        import hashlib

        import runtime

        target = server.HOME / "file"
        target.write_bytes(b"abc")
        spec = dict(size=3, sha256=hashlib.sha256(b"abc").hexdigest())
        self.assertTrue(runtime.verify(target, spec))
        target.write_bytes(b"abd")
        self.assertFalse(runtime.verify(target, spec))
        for filename in (runtime.ROOT / "models").glob("*.json"):
            doc = json.loads(filename.read_bytes())
            self.assertRegex(doc["revision"], r"^[a-f0-9]{40}$")
            for name, item in doc["files"].items():
                self.assertTrue((server.HOME / name).resolve().is_relative_to(server.HOME))
                self.assertIn(
                    Path(name).suffix, (".md", ".json", ".safetensors", ".txt", ".pth", "")
                )
                if item["size"] > 10_000_000:
                    self.assertIn("sha256", item)
