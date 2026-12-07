# Repository Guidelines

## Project Structure & Module Organization

`src/camera_guard/` contains the application: `capture/` reads RTSP frames through FFmpeg, `inference/` runs ONNX person detection, `rules/` handles presence, ROI, and schedules, `notifications/` delivers Telegram alerts, and `storage/` manages SQLite and photos. `api/` exposes FastAPI routes; `web/` holds Jinja templates, JavaScript, and CSS.

Tests live in `tests/`. Use `scripts/` for diagnostics, model export, benchmarks, and backups; `deploy/windows/` contains scheduled-task tooling. Configuration examples live in `config/`; `docs/` describes architecture and operations. Model metadata is in `models/manifest.json`; runtime data belongs in ignored `data/`.

## Build, Test, and Development Commands

Use Python 3.11 and install FFmpeg/ffprobe on PATH. From the repository root on Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements/requirements-dev.lock
.venv\Scripts\python -m pip install -e . --no-deps
.venv\Scripts\python scripts/check_environment.py
.venv\Scripts\python -m camera_guard --config config/config.yaml
.venv\Scripts\python -m pytest -q
node tests/test_roi_editor.cjs
```

These commands create the environment, install locked runtime/test dependencies and the editable package, check prerequisites, start the app, and run Python and JavaScript checks. Follow `README.md` for configuration and the separate model-export environment using `requirements/requirements-export.lock`.

## Coding Style & Naming Conventions

Use four-space indentation, `snake_case` for Python functions/modules, and `PascalCase` for classes. Follow existing type annotations and dataclass patterns. Keep rules separate from camera, network, and storage IO. Reuse existing helpers and keep changes focused. No formatter or linter is configured; follow surrounding code and avoid unrelated reformatting.

## Testing Guidelines

Use pytest with `tests/test_*.py` files and descriptive `test_*` functions. Cover changed behavior and relevant failure paths; prefer deterministic tests with temporary storage and mocked external services. Run the Node check when changing ROI interactions. No numeric coverage threshold is configured. Real-camera, model, and Telegram validation is separate; document any hardware checks performed.

After each change, run the relevant tests and restart the application to verify it runs. Report any checks that could not be performed and why.

## Commit & Pull Request Guidelines

History currently contains only `v1 version`, so no detailed commit convention is established. Use concise, imperative subjects describing the change. PRs should explain behavior, list validation results and remaining limitations, link relevant issues, and include screenshots for visible web changes.

For each new feature, create a separate branch, commit the completed changes, and push that branch to the remote.

## Security & Configuration

Copy `.env.example` to `.env` and `config/config.example.yaml` to `config/config.yaml`. Never commit credentials, camera URLs, runtime photos, or databases. Generate the admin hash with `python -m camera_guard --hash-password` inside the environment. Keep web access local by default and follow `docs/operations.md` before enabling LAN access.
