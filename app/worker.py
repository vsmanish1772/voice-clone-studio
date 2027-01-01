"""Run just one model, release its memory on exit. Only local input paths from engine.py."""

import json
import os
import sys
import time


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto"):
        raise PermissionError("This audio worker is offline.")


sys.addaudithook(offline)
import numpy as np
import soundfile as sf


def generate(job):
    key = job["key"]
    probe = job.get("probe")
    path = job.get("model")
    if job["mlx"]:
        import mlx.core as mx
        from mlx_audio.tts import load_model

        if probe:
            return
        mx.random.seed(42)
        model = load_model(path)
        options = dict(text=job["text"], ref_audio=job["audio"], max_tokens=1100)
        if key == "qwen":
            options.update(
                ref_text=job["transcript"], lang_code="english" if job["lang"] == "en" else "auto"
            )
        else:
            options.update(inference_timesteps=7)
        start = time.monotonic()
        parts = [
            np.asarray(part.audio.astype(mx.float32)).reshape(-1)
            for part in model.generate(**options)
        ]
        return np.concatenate(parts), model.sample_rate, start

    import torch

    torch.manual_seed(42)
    if key == "omni":
        from omnivoice import OmniVoice

        if probe:
            return
        use_mps = os.getenv("VOICE_STUDIO_OMNI_CPU") != "1" and torch.backends.mps.is_available()
        device = "mps" if use_mps else "cpu"
        model = OmniVoice.from_pretrained(
            path,
            device_map=device,
            local_files_only=True,
            dtype=torch.float16 if device == "mps" else torch.float32,
            use_safetensors=True,
        )
        start = time.monotonic()
        wav = model.generate(
            text=job["text"],
            language=None if job["lang"] == "auto" else job["lang"],
            ref_audio=job["audio"],
            ref_text=job["transcript"],
            num_step=32,
        )[0]
        return wav, model.sampling_rate, start
    if key == "vox":
        from voxcpm import VoxCPM

        if probe:
            return
        model = VoxCPM.from_pretrained(
            path, load_denoiser=False, optimize=False, local_files_only=True, device="cpu"
        )
        start = time.monotonic()
        wav = model.generate(
            text=job["text"],
            reference_wav_path=job["audio"],
            inference_timesteps=7,
            normalize=False,
            denoise=False,
        )
        return wav, model.tts_model.sample_rate, start
    if key == "qwen":
        from qwen_tts import Qwen3TTSModel

        index = job.get("gpu_index")
        device, dtype = "cpu", torch.float32
        if index is not None:
            if not torch.cuda.is_available() or index >= torch.cuda.device_count():
                raise RuntimeError("The selected NVIDIA device is unavailable.")
            torch.cuda.set_device(index)
            device = f"cuda:{index}"
            dtype = (
                torch.bfloat16
                if torch.cuda.is_bf16_supported(including_emulation=False)
                else torch.float16
            )
            if probe:
                # Verify compiled kernels, not just driver enumeration.
                mat = torch.ones((32, 32), device=device, dtype=dtype)
                if (mat @ mat)[0, 0].item() != 32:
                    raise RuntimeError("CUDA matrix check failed.")
        if probe:
            return
        model = Qwen3TTSModel.from_pretrained(
            path,
            device_map=device,
            dtype=dtype,
            attn_implementation="sdpa",
            local_files_only=True,
        )
        start = time.monotonic()
        parts, rate = model.generate_voice_clone(
            text=job["text"],
            language="English" if job["lang"] == "en" else "Auto",
            ref_audio=sf.read(job["audio"], dtype="float32"),
            ref_text=job["transcript"],
            max_new_tokens=1100,
        )
        return parts[0], rate, start
    raise ValueError("Unknown model")


if __name__ == "__main__":
    job = json.load(sys.stdin)
    if job.get("probe"):
        generate(job)
        print("Imported", job["key"])
    else:
        audio, sr, start = generate(job)
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all() or np.max(np.abs(audio)) < 0.0001:
            raise ValueError("Invalid or silent audio")
        audio = audio / max(1.0, np.abs(audio).max() / 0.97)
        sf.write(job["output"], audio, sr, subtype="PCM_16")
        print(f"{time.monotonic() - start:.2f}s generation")
