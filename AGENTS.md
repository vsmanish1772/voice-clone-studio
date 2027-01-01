# Working with Voice Clone Studio

When a user asks for installation, work from the folder containing `studio.py`. Keep the source and their private library separate.

1. Check `uv --version`. If missing, use an appropriate [official uv installation method](https://docs.astral.sh/uv/getting-started/installation/) for the user's system. No global Python or pip changes are needed.
2. Run `uv run studio.py doctor`. Check the platform, free disk space and physical memory. Support Apple Silicon macOS 15+, Windows x64 and Linux x86-64 with glibc 2.28+. Do not promise that a memory threshold guarantees success.
3. For a standard installation, run `uv run studio.py setup` and `uv run studio.py test`. This leaves the multi-gigabyte downloads optional in the app. For a requested model run `uv run studio.py setup vox`, `uv run studio.py setup qwen` or `uv run studio.py setup omni`. Use `setup all` for a requested full installation. Explain the noncommercial OmniVoice terms and the optional Windows/Linux Qwen dependency advisory from the README when relevant.
4. Verify requested models with `uv run studio.py verify MODEL` and `uv run studio.py probe MODEL`, substituting a model ID or `all`. If an installation is interrupted, rerun the same setup command. Preserve unrelated environments and recordings.
5. Start `uv run studio.py`. Let the browser open on the user's machine. Keep the terminal running until the user wants to stop it. The printed URL grants access to their recordings. Do not copy it into shared logs or screenshots.

## Privacy and development

- Use only authorized voices. Use generated tones and temporary directories for tests. Never send recordings, transcripts, logs or local links to outside services.
- Keep the server on loopback. Do not enable remote model code or accept custom download URLs from the browser.
- Keep each engine in its own environment. Update the corresponding hash-pinned locks and model manifests when changing versions. Validate model-specific imports and at least one generation for each changed backend.
- Run `uv run studio.py test` after changes. Run `node --check` for changed browser scripts when Node is available. Verify the browser flow for recording, consent, comparison, blind testing, export and deletion.
- Never commit environments, downloaded weights, audio, private libraries, local paths or secrets. Use a Git archive of reviewed tracked files when making a release.
