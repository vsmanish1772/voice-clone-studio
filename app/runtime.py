"""Pinned installers. The web server can request a model ID, never a command or URL."""

import contextlib
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import nvidia

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / ".runtime"
MODELS = {"vox": "VoxCPM2", "qwen": "Qwen3-TTS", "omni": "OmniVoice"}
OS = {"darwin": "mac", "win32": "windows", "linux": "linux"}.get(sys.platform, "unknown")
MLX = OS == "mac"
QWEN_GPU = "qwen-cuda"
QWEN_KEYS = ("qwen", QWEN_GPU)


def gpu_available():
    return OS == "windows" and nvidia.status()["index"] is not None


def default_qwen(for_setup=False):
    if not gpu_available():
        return "qwen"
    if for_setup:
        return QWEN_GPU if nvidia.status()["recommended"] else "qwen"
    if installed(QWEN_GPU):
        return QWEN_GPU
    if installed("qwen"):
        return "qwen"
    if packages_ready(QWEN_GPU):
        return QWEN_GPU
    if packages_ready("qwen"):
        return "qwen"
    return QWEN_GPU if nvidia.status()["recommended"] else "qwen"


def allowed(key):
    return key in MODELS or (key == QWEN_GPU and gpu_available())


def label(key):
    return "Qwen3-TTS 1.7B · NVIDIA" if key == QWEN_GPU else MODELS[key]


def check_system():
    machine = platform.machine().lower()
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise RuntimeError("Use uv run studio.py to select 64-bit Python 3.12.")
    if MLX:
        if machine != "arm64" or int(platform.mac_ver()[0].split(".")[0]) < 15:
            raise RuntimeError(
                "The Mac build needs Apple Silicon, macOS 15 or later and a native terminal."
            )
    elif OS not in ("linux", "windows") or machine not in ("amd64", "x86_64"):
        raise RuntimeError("Supported targets are Apple Silicon, Windows x64 and Linux x86-64.")
    if OS == "linux":
        libc, version = platform.libc_ver()
        if libc != "glibc" or tuple(int(n) for n in version.split(".")[:2]) < (2, 28):
            raise RuntimeError("This Linux build needs glibc 2.28 or later.")
    if not shutil.which("uv"):
        raise RuntimeError("Install uv first, then reopen your terminal.")


def memory_gib():
    """Physical memory estimate, not a prediction of how much is available."""
    try:
        if OS == "mac":
            size = int(subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.memsize"]))
        elif OS == "windows":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_uint32),
                    ("load", ctypes.c_uint32),
                    ("total", ctypes.c_uint64),
                    ("rest", ctypes.c_uint64 * 6),
                ]

            state = Status()
            state.length = ctypes.sizeof(state)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
                return None
            size = state.total
        else:
            size = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return round(size / 2**30, 1)
    except (ValueError, AttributeError, subprocess.CalledProcessError, OSError):
        return None


@contextlib.contextmanager
def session_lock(base):
    """Keep separate studio processes from writing the same data at once."""
    base.mkdir(parents=True, exist_ok=True)
    with (base / ".session.lock").open("a+b") as file:
        try:
            if OS == "windows":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another studio session is active. Close it first.") from exc
        yield


def variant(key):
    return "mac-" + key if MLX and key in ("qwen", "vox") else key


def manifest(key):
    return json.loads((ROOT / "models" / (variant(key) + ".json")).read_text(encoding="utf-8"))


def model_path(key):
    return STORE / "models" / variant(key)


def lockfile(key):
    group = "mlx" if MLX and key in ("qwen", "vox") else key
    return ROOT / "locks" / f"{OS}-{group}.txt"


def venv(key):
    pins = lockfile(key).read_bytes()
    if not MLX and key in QWEN_KEYS:
        pins += (ROOT / "locks/sox.txt").read_bytes()
    digest = hashlib.sha256(pins).hexdigest()[:12]
    return STORE / "env" / f"{key}-{digest}"


def python(key):
    return venv(key) / ("Scripts/python.exe" if OS == "windows" else "bin/python")


def packages_ready(key):
    return python(key).is_file() and (venv(key) / ".ready").is_file()


def installed(key):
    if key == QWEN_GPU and not gpu_available():
        return False
    if not packages_ready(key):
        return False
    if key == "studio":
        return True
    doc = manifest(key)
    folder = model_path(key)
    return (folder / doc["revision"]).is_file() and all(
        not (folder / name).is_symlink()
        and (folder / name).is_file()
        and (folder / name).stat().st_size == spec["size"]
        for name, spec in doc["files"].items()
    )


def setup_env(key, progress=print):
    check_system()
    env = venv(key)
    if python(key).is_file() and (env / ".ready").is_file():
        return
    progress("Installing isolated Python packages")
    uv = [shutil.which("uv"), "--no-config", "--no-progress"]
    if not python(key).is_file():
        subprocess.run(uv + ["venv", "--python", sys._base_executable, str(env)], check=True)
    pip = uv + [
        "pip",
        "install",
        "--python",
        str(python(key)),
        "--no-deps",
        "--require-hashes",
        "-r",
    ]
    lock = lockfile(key)
    # The published 12 Hz Qwen package imports the SoX wrapper on startup.
    # Its pure Python sdist needs setuptools and wheel, both in the main lock.
    subprocess.run(pip + [str(lock), "--only-binary", ":all:"], check=True)
    if not MLX and key in QWEN_KEYS:
        subprocess.run(pip + [str(ROOT / "locks/sox.txt"), "--no-build-isolation"], check=True)
    (env / ".ready").touch()


def verify(path, spec):
    if not path.is_file() or path.stat().st_size != spec["size"]:
        return False
    if "sha256" in spec:
        digest = hashlib.sha256()
    else:
        digest = hashlib.sha1(f"blob {spec['size']}\0".encode(), usedforsecurity=False)
    with path.open("rb") as src:
        while block := src.read(2**20):
            digest.update(block)
    return digest.hexdigest() == spec.get("sha256", spec.get("git_blob"))


def fetch(url, target, spec, progress=print):
    if target.is_symlink():
        raise ValueError("Model files cannot be symbolic links.")
    if verify(target, spec):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    if part.is_symlink():
        raise ValueError("Unexpected download link.")
    total = spec["size"]
    failures = 0
    while not part.exists() or part.stat().st_size < total:
        offset = part.stat().st_size if part.exists() else 0
        headers = {"User-Agent": "VoiceCloneStudio/1.0", "Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=60
            ) as stream:
                if not stream.geturl().startswith("https://"):
                    raise ValueError("Expected HTTPS for model weights.")
                if stream.status == 200:
                    offset = 0
                elif stream.status != 206 or not stream.headers.get("Content-Range", "").startswith(
                    f"bytes {offset}-"
                ):
                    raise ValueError("Invalid partial response.")
                with part.open("ab" if offset else "wb") as dest:
                    while block := stream.read(1024**2):
                        if dest.tell() + len(block) > total:
                            raise ValueError("Unexpected file size.")
                        dest.write(block)
                        if dest.tell() % (8 * 1024**2) == 0 or dest.tell() == total:
                            progress(f"{target.name} · {100 * dest.tell() // total}%")
            if part.stat().st_size != total:
                raise OSError("Incomplete download.")
        except OSError:
            failures += 1
            if failures >= 5:
                raise
            progress("Reconnecting to the model host")
            time.sleep(2**failures)
    if not verify(part, spec):
        part.unlink()
        raise ValueError("Integrity check failed for " + target.name + ". Retry setup.")
    part.replace(target)


def worker(key, params, log=None):
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
        "HF_HOME": str(STORE / "hf"),
        "TOKENIZERS_PARALLELISM": "false",
        "PYTORCH_ENABLE_MPS_FALLBACK": "1",
    }
    for name in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_TOKEN_PATH", "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    if not allowed(key):
        raise ValueError("Selected backend is unavailable.")
    params.update(
        key="qwen" if key == QWEN_GPU else key,
        model=str(model_path(key)),
        mlx=MLX and key != "omni",
        gpu_index=nvidia.status()["index"] if key == QWEN_GPU else None,
    )
    cmd = [str(python(key)), "-I", "-X", "utf8", str(Path(__file__).with_name("worker.py"))]
    if MLX and Path("/usr/bin/sandbox-exec").is_file():
        cmd = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)", *cmd]
    return subprocess.run(
        cmd,
        input=json.dumps(params).encode(),
        env=env,
        cwd=STORE,
        stdout=log,
        stderr=subprocess.STDOUT,
        timeout=1800,
    )


def setup_model(key, progress=print, packages_only=False):
    if not allowed(key):
        raise ValueError(
            "No suitable Windows NVIDIA GPU. Choose Qwen 0.6B CPU."
            if key == QWEN_GPU
            else "Unknown model"
        )
    if key == QWEN_GPU and not packages_ready(key) and shutil.disk_usage(ROOT).free < 15 * 10**9:
        raise OSError("Free at least 15 GB for NVIDIA setup or choose Qwen 0.6B CPU.")
    if not MLX and key in QWEN_KEYS:
        progress("Qwen uses an older Transformers release with security advisories. See README.")
    setup_env(key, progress)
    if packages_only:
        return
    if key == QWEN_GPU:
        progress("Testing CUDA before downloading the 1.7B weights")
        if worker(key, dict(probe=True)).returncode:
            raise RuntimeError(
                "CUDA test failed. Update your NVIDIA driver or select Qwen 0.6B CPU."
            )
    doc = manifest(key)
    folder = model_path(key)
    marker = folder / doc["revision"]
    marker.unlink(missing_ok=True)
    pending = 0
    for name, spec in doc["files"].items():
        file = folder / name
        if not file.is_file() or file.stat().st_size != spec["size"]:
            part = file.with_suffix(file.suffix + ".part")
            pending += max(0, spec["size"] - (part.stat().st_size if part.is_file() else 0))
    if shutil.disk_usage(ROOT).free < pending + 256 * 1024**2:
        raise OSError("Free up disk space for the model and retry.")
    for name, spec in doc["files"].items():
        target = folder / name
        if target.is_symlink() or not target.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Unexpected model path")
        progress("Checking " + name)
        fetch(
            f"https://huggingface.co/{doc['repo']}/resolve/{doc['revision']}/{name}",
            target,
            spec,
            progress,
        )
    marker.touch()
    progress(label(key) + " ready")
