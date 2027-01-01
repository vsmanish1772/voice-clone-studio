# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = []
# ///
"""Launch with uv run studio.py. This script itself uses only the standard library."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
import runtime as rt


def main():
    parser = argparse.ArgumentParser(description="Local Voice Clone Studio")
    parser.add_argument(
        "action",
        choices=["start", "setup", "doctor", "test", "verify", "probe"],
        default="start",
        nargs="?",
    )
    parser.add_argument(
        "models", nargs="*", metavar="MODEL", help="omni, vox, qwen, qwen-cpu, qwen-cuda or all"
    )
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument(
        "--packages-only", action="store_true", help="Install dependencies without weights"
    )
    parser.add_argument("--port", type=int, default=8766)
    a = parser.parse_args()
    if a.models and a.action not in ("setup", "verify", "probe"):
        parser.error("Model names apply to setup, probe and verify.")
    rt.check_system()
    requested = (
        list(rt.MODELS)
        if a.models == ["all"] or (not a.models and a.action in ("verify", "probe"))
        else a.models
    )
    keys = []
    for name in requested:
        key = (
            rt.default_qwen(for_setup=a.action == "setup")
            if name == "qwen"
            else "qwen"
            if name == "qwen-cpu" and not rt.MLX
            else name
        )
        if not rt.allowed(key):
            parser.error(
                "Qwen CUDA requires a compatible Windows NVIDIA GPU."
                if key == rt.QWEN_GPU
                else "Use omni, vox, qwen or all. qwen-cpu is for Windows and Linux."
            )
        if key not in keys:
            keys.append(key)
    os.umask(0o077)
    os.chdir(ROOT)
    if a.action == "doctor":
        print("Python", sys.version.split()[0], rt.OS, "|", rt.STORE)
        print(
            "Physical RAM (GiB)",
            rt.memory_gib() or "unknown",
            "| Free disk (GB)",
            round(shutil.disk_usage(ROOT).free / 1e9, 1),
        )
        print("Models run sequentially. 10 GB of memory does not guarantee compatibility.")
        if rt.OS == "windows":
            print(rt.nvidia.status()["message"])
        for key in ["studio", *rt.MODELS, *([rt.QWEN_GPU] if rt.gpu_available() else [])]:
            print(
                key,
                "ready"
                if rt.installed(key)
                else "packages only"
                if rt.packages_ready(key)
                else "not installed",
            )
        return 0
    if a.action == "verify":
        for k in keys or list(rt.MODELS):
            if not rt.installed(k):
                raise RuntimeError(f"{k} is missing. Run uv run studio.py setup {k}")
            for name, spec in rt.manifest(k)["files"].items():
                if not rt.verify(rt.model_path(k) / name, spec):
                    raise RuntimeError("Model check failed for " + k + "/" + name)
            print(k, "verified")
        return 0
    rt.setup_env("studio")
    if a.action == "setup":
        with rt.session_lock(rt.STORE):
            for k in keys:
                print("Preparing", rt.label(k), flush=True)
                rt.setup_model(k, packages_only=a.packages_only)
        print("Start the studio with uv run studio.py")
        return 0
    if a.action == "probe":
        keys = keys or list(rt.MODELS)
        if any(not rt.packages_ready(k) for k in keys):
            raise RuntimeError(
                "Install model packages first. Try uv run studio.py setup all --packages-only"
            )
        cmd = ["app/engine.py", *keys]
    elif a.action == "test":
        cmd = ["-m", "unittest", "discover", "-s", "tests", "-v"]
    else:
        cmd = ["app/server.py", "--port", str(a.port)] + (["--no-open"] if a.no_open else [])
    return subprocess.call([str(rt.python("studio")), "-E", "-s", "-X", "utf8", *cmd])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit("Setup or startup failed. " + str(error))
