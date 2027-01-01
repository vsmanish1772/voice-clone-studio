# Voice Clone Studio

Record a short voice sample, type a new line and hear how VoxCPM2, Qwen3-TTS and OmniVoice read it. Try a blind comparison, star a favorite and download one WAV or all generated takes. The studio runs on your computer. No account or API key is needed.

![The listening room comparing three generated readings of the same line](docs/preview.png)

## Get started

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once. On Windows use `winget install --id=astral-sh.uv -e`. With Homebrew on macOS or Linux use `brew install uv`. Alternatively, download a [standalone uv release](https://github.com/astral-sh/uv/releases) and put it on your PATH.

### Option A · Clone with Git

```sh
git clone https://github.com/vsmanish1772/voice-clone-studio.git
cd voice-clone-studio
uv run studio.py
```

To update a clone, close the studio and run `git pull --ff-only` in the project folder.

### Option B · Download the ZIP

[Download the latest ZIP](https://github.com/vsmanish1772/voice-clone-studio/archive/refs/heads/main.zip) and extract it into a writable folder. Keep the path short on Windows, for example `C:\VoiceStudio`. Both the clone and ZIP include launchers.

| System | Open the studio |
| --- | --- |
| Windows | Double-click **Start Studio.cmd** |
| macOS | Double-click **Start Studio.command** |
| Linux | Run **Start Studio.command** as an executable script in your file manager, if supported |
| All three | Run `uv run studio.py` from the folder containing `studio.py` |

If the OS blocks a downloaded launcher, use the terminal command. uv selects Python 3.12 and prepares the app. The browser opens automatically. Otherwise open the private link printed at launch. Keep the launcher running while you work. Click **Stop studio** at the bottom of the page when finished.

### Use the browser

1. Under **Voice models**, click **Install** next to any model. If you have a compatible Windows NVIDIA GPU, choose **Qwen3-TTS → 1.7B Base · NVIDIA**. Confirm the download size. Return to this list with **New comparison**. Downloads need internet access. Generation runs locally.
2. Open **Record** and pick a guided script or **08 · Your own words**. Select a microphone, click **Record**, allow microphone access, wait for the countdown, then speak. Click **Stop** and play the preview.
3. **Discard** clears the unsaved take. **Redo** starts over after confirmation. **Save take** keeps a copy in Recordings. **Record another** preserves previous saves. **Save & compare** saves and opens the take in Compare. After saving, **Use in comparison** opens the saved version without duplicating it.
4. Check the exact transcript, enter a new line and generate takes. Playback, blind comparisons, favorites, downloads and deletion are all available in the browser. Script 07 stays separate for listening only.

A coding assistant can follow [AGENTS.md](AGENTS.md) to check your laptop and launch the studio.

## Tips for a better comparison

1. Click **Record voice** to use a guided script, or drop in an audio file. Use a voice you own or have explicit permission to clone. Choose a quiet room and one speaker. Avoid music, synthetic voices, echo and noise reduction artifacts.
2. Import WAV, M4A, MP3, AAC, AIFF, CAF, FLAC, OGG or WebM audio, up to 64 MiB and three minutes. **Trim** to 3–30 seconds. Start with 8–15 seconds of continuous speech and transcribe exactly those words. For guided recordings, correct any differences from the suggested transcript.
3. Write a new line of up to 500 characters. Start with one short sentence. Pick models, confirm permission and click **Generate**. The workers run one at a time, so one failure won't discard other takes. English is a good starting point. Hindi excludes Qwen. Auto detection depends on each model.
4. Listen to the reference and the generated WAVs. **Blind test** shuffles two or more finished takes and hides model names. Star a take, reveal the models, then download one WAV or **Download all**. The ZIP contains generated audio only. **History** keeps the original comparison settings.
5. For an optional listening check, read script 07 yourself, then generate its words using 01–06 as references. Script 07 is stored separately for playback. Changing a reference or its delivery changes the next result. No model is trained on your voice.

## Which laptop?

| Target | VoxCPM2 | Qwen3-TTS Base | OmniVoice |
| --- | --- | --- | --- |
| Apple Silicon, macOS 15+ | [8-bit MLX](https://huggingface.co/mlx-community/VoxCPM2-8bit) · 3.23 GB | [1.7B 8-bit MLX](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit) · 3.10 GB | [MPS or CPU](https://huggingface.co/k2-fsa/OmniVoice) · 3.27 GB |
| Windows x64 with compatible NVIDIA GPU | CPU · 4.96 GB | [1.7B CUDA](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) · 4.54 GB | CPU · 3.27 GB |
| Windows x64 or Linux x86-64 with glibc 2.28+ | [CPU](https://huggingface.co/openbmb/VoxCPM2) · 4.96 GB | [0.6B CPU](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) · 2.52 GB | [CPU](https://huggingface.co/k2-fsa/OmniVoice) · 3.27 GB |

Sizes are approximate model downloads in decimal GB. Python packages, uv caches and saved audio need additional disk space. For all three models, budget **20–30 GB free disk**. The release ZIP contains source, fonts and a screenshot. Each install fetches its weights directly from the linked repository.

**10 GB of RAM is no guarantee.** Start with 16 GB RAM if possible. For CPU VoxCPM2, 24 GB or more gives extra headroom. These are planning estimates. Other apps, clip length, model loading and system memory limits affect performance. CPU inference can take minutes. The CPU options work without NVIDIA hardware. Intel Macs, Windows on ARM and Linux ARM are outside this build.

### Windows with NVIDIA graphics

The studio checks the local NVIDIA driver before offering the larger [Qwen3-TTS 1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) voice clone. On a fresh install it recommends 1.7B for compatible cards with about **8 GB VRAM or more**. Cards with about **6 GB** can opt in but may run out of memory. These are studio estimates. A working CPU installation stays available while you add the GPU version.

This build uses [PyTorch 2.14.1 for CUDA 13.0](https://pytorch.org/get-started/previous-versions/). The studio checks for a [CUDA 13.0-capable driver](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html) and compute capability 7.5 or newer. Allow 15 GB of free disk for the GPU setup, including the 4.54 GB model and roughly 2 GB PyTorch download. The installer tests a small CUDA calculation before fetching the weights. If the option is missing, update your NVIDIA driver and restart the studio. If setup fails or GPU memory runs low, select **0.6B Base · CPU** in the same row. Each version has its own isolated environment and model folder.

### Validation for this preview

On a 24 GB Apple Silicon Mac, all three models produced non-silent WAVs from a synthetic reference. The browser test covered import, generation, a blind favorite, history and WAV downloads. A simulated microphone tested the recording workflow. The CPU backends also generated short samples on macOS.

The Windows CUDA lock passed a dependency dry run. The 1.7B weights generated a sample on CPU. NVIDIA selection was tested with simulated devices. **Real Windows CUDA inference remains unverified.** The included GitHub workflow runs regression tests across all three operating systems. Trigger it manually to also install model packages and check CPU imports without downloading model weights. Model size and runtime differ across platforms, so outputs and timing may differ.

## Terminal reference

Run setup commands with the studio closed. Every model has a separate virtual environment inside `.runtime`. No global Python packages, system FFmpeg or manual environment activation are needed.

| Command | Purpose |
| --- | --- |
| `uv run studio.py doctor` | Show platform, memory estimate, free disk and installation status |
| `uv run studio.py setup` | Prepare only the web app |
| `uv run studio.py setup omni` | Install one model. Substitute `vox` or `qwen` |
| `uv run studio.py setup qwen-cuda` | Install the 1.7B NVIDIA edition on a compatible Windows PC |
| `uv run studio.py setup qwen-cpu` | Force the 0.6B CPU edition on Windows or Linux |
| `uv run studio.py setup all` | Install all three after reviewing the terms and security notes |
| `uv run studio.py setup all --packages-only` | Prepare all Python environments without model weights |
| `uv run studio.py probe all` | Import the installed engines without generating audio |
| `uv run studio.py verify all` | Recheck all model files against their manifests |
| `uv run studio.py test` | Run regression tests using temporary audio and a mock renderer |
| `uv run studio.py --no-open --port 0` | Choose a free loopback port and print the private link |

`setup qwen` and `setup all` choose the recommended version automatically. `probe` and `verify` also accept individual IDs including `qwen-cuda` and `qwen-cpu`.

## Privacy and security

- Only use this single-user studio on a trusted computer. The server listens on `127.0.0.1`, requires the private launch link and checks browser requests. Don't share the link, expose the port or put it behind a tunnel. Use trusted input files. A virtual environment separates dependencies, but does not sandbox arbitrary code.
- Setup uses uv, Python package indexes, PyTorch and Hugging Face. The installer uses hash-pinned packages and allowlisted model files at fixed revisions. It checks large files with SHA-256 and small files against their Git blob IDs. Training and hosted demo dependencies are excluded. The workers use local paths, offline library settings and block common Python network calls. macOS additionally uses `sandbox-exec` when available. These controls do not replace an OS firewall.
- **Windows and Linux Qwen users** should review [Qwen's dependency pin](https://github.com/QwenLM/Qwen3-TTS/blob/main/pyproject.toml) and [PyPI's security records for Transformers 4.57.3](https://pypi.org/pypi/transformers/4.57.3/json). This optional backend requires a release with published advisories. Use only the fixed local model files. Skip this backend if that risk is unacceptable. Apple Silicon uses a separate MLX implementation.
- Audio and scripts are processed locally. The app keeps unencrypted originals, excerpts, transcripts, generated WAVs and worker logs in `~/.voice-clone-studio` (Windows `%USERPROFILE%\.voice-clone-studio`). Override with `VOICE_STUDIO_HOME` before starting. Choose a private directory outside cloud sync and the source tree. The browser remembers completed script numbers and your Qwen device preference.
- Delete comparisons in **History** before deleting linked recordings in **Recordings**. Downloads and backups are separate copies. To remove the installed packages and models, stop the studio and delete its `.runtime` directory. The personal library remains separate. uv has a shared download cache.
- Label shared output as synthetic. Never use a clone to mislead, impersonate someone without permission or bypass identity checks.

## Troubleshooting

- **Setup interrupted** • Retry the same setup command. Model files resume when the host permits it. If verification fails, rerun setup for that model. Use a fresh extraction if the project was moved or copied with `.runtime` inside.
- **Generation failed** • Check the model log under `Comparisons/<id>` in the private library. Logs may contain sensitive text and paths. Close other apps and try a shorter sentence. If OmniVoice runs into an Apple GPU error, start with `VOICE_STUDIO_OMNI_CPU=1 uv run studio.py`. The 12 Hz Qwen CPU model can warn about missing SoX and FlashAttention even when inference succeeds.
- **Microphone unavailable** • Use the printed link in a current browser, allow microphone access in both browser and OS settings or import a recording.
- **Windows DLL errors** • Use a short project path and check the [Microsoft Visual C++ x64 runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist). Linux needs a modern glibc distribution. On macOS use a native Apple Silicon terminal.

## Licenses

The studio source uses the [MIT license](LICENSE). The two bundled fonts have separate [Inter](app/web/inter-LICENSE.txt) and [Space Grotesk](app/web/space-grotesk-LICENSE.txt) licenses. Third-party packages and model weights retain their own terms.

The linked VoxCPM2 and Qwen model cards list Apache 2.0. **[OmniVoice weights](https://huggingface.co/k2-fsa/OmniVoice#license) are noncommercial** and include a tokenizer with the [Boson Higgs Audio 2 Community License](https://huggingface.co/k2-fsa/OmniVoice/blob/main/audio_tokenizer/LICENSE). Review these terms before using a model or distributing output.
