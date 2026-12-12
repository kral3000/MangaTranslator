# MangaTranslatorKo

- Use the bundled `runtime\python.exe` from this directory. For headless PyQt6 tests set `QT_QPA_PLATFORM=offscreen`.
- Preserve the shared translation and rendering paths, editor session compatibility, layer order and shortcuts. For performance changes compare the same inputs, pixels and timings. Separate model latency from local work.
- Treat user pages, sessions, credentials and logs as private. Keep live settings, model prompts and running jobs unchanged unless requested. Never commit local data or send samples to a provider without permission.
- Commit only requested changes. Include `Committed-By: Codex` in the commit body.
