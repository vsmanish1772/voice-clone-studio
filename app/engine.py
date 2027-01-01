"""One isolated process per take. Keep recordings and scripts out of the argument list."""

import re
import time
import wave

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


def render(key, job, audio, folder):
    if key == "vox" and not rt.MLX:
        # The official VoxCPM2 audio VAE uses a PyTorch checkpoint.
        name = "audiovae.pth"
        if not rt.verify(rt.model_path(key) / name, rt.manifest(key)["files"][name]):
            raise ValueError("Audio VAE did not pass verification. Run uv run studio.py setup vox.")
    runner = job["takes"][key].get("variant", key) if key == "qwen" else key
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
        result = rt.worker(runner, params, log)
    wall = time.monotonic() - start
    report = path.read_text(encoding="utf-8", errors="replace")
    if result.returncode or not output.exists():
        if runner == rt.QWEN_GPU:
            raise RuntimeError(
                f"NVIDIA generation failed. Free GPU memory or choose Qwen 0.6B CPU in New comparison. See Comparisons/{folder.name}/{key}.log."
            )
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
        if not rt.allowed(key):
            sys.exit("Unknown model")
        rt.worker(key, dict(probe=True)).check_returncode()
