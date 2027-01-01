"""One isolated process per take. Keep recordings and scripts out of the argument list."""

import json
import os
import re
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
import runtime as rt


def measure(path):
    with wave.open(str(path), "rb") as f:
        samples = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(float)
        sr = f.getframerate()
        seconds = len(samples) / sr
    if not 0.15 <= seconds <= 180 or np.max(np.abs(samples)) < 10:
        raise ValueError("Audio is silent or outside the supported duration.")
    peaks = np.abs(samples[: len(samples) // 500 * 500]).reshape(500, -1).max(axis=1)
    return dict(
        duration=round(seconds, 3),
        rate=sr,
        peaks=np.rint(peaks / peaks.max() * 100).astype(int).tolist(),
    )


def worker(key, params, log=None):
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
        "HF_HOME": str(rt.STORE / "hf"),
        "TOKENIZERS_PARALLELISM": "false",
        "PYTORCH_ENABLE_MPS_FALLBACK": "1",
    }
    for name in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_TOKEN_PATH", "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    params.update(key=key, model=str(rt.model_path(key)), mlx=rt.MLX and key != "omni")
    cmd = [str(rt.python(key)), "-I", "-X", "utf8", str(Path(__file__).with_name("worker.py"))]
    if rt.MLX and Path("/usr/bin/sandbox-exec").is_file():
        cmd = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)", *cmd]
    return subprocess.run(
        cmd,
        input=json.dumps(params).encode(),
        env=env,
        cwd=rt.STORE,
        stdout=log,
        stderr=subprocess.STDOUT,
        timeout=1800,
    )


def render(key, job, audio, folder):
    if key == "vox" and not rt.MLX:
        # The official VoxCPM2 audio VAE uses a PyTorch checkpoint.
        name = "audiovae.pth"
        if not rt.verify(rt.model_path(key) / name, rt.manifest(key)["files"][name]):
            raise ValueError("Audio VAE did not pass verification. Run uv run studio.py setup vox.")
    output = folder / (key + ".wav")
    params = dict(
        text=job["text"],
        lang=job["lang"],
        audio=str(audio),
        transcript=job["transcript"],
        output=str(output),
    )
    start = time.monotonic()
    path = folder / (key + ".log")
    with path.open("wb") as log:
        result = worker(key, params, log)
    wall = time.monotonic() - start
    report = path.read_text(encoding="utf-8", errors="replace")
    if result.returncode or not output.exists():
        raise RuntimeError(
            f"Generation failed. See Comparisons/{folder.name}/{key}.log in your studio data folder."
        )
    timing = re.search(r"([0-9.]+)s generation", report)
    return dict(
        status="ready",
        wall=round(wall, 2),
        elapsed=float(timing[1]) if timing else round(wall, 2),
        **measure(output),
    )


if __name__ == "__main__":
    import sys

    for key in sys.argv[1:]:
        if key not in rt.MODELS:
            sys.exit("Unknown model")
        worker(key, dict(probe=True)).check_returncode()
