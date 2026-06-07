# Melvin AI - Agent Instructions

## Quick Commands
```bash
python main.py          # Run the application (downloads Whisper model on first start)
flake8 .                # Lint (flakes config in setup.cfg: max-line=88, ignore E203/W503/E501)
pip install -r requirements.txt  # Install dependencies
```

## Architecture Overview
Melvin AI is a GUI virtual assistant for visually impaired users. One process entry point only.

```
main.py                    → pywebview window + global keyboard shortcut (Ctrl+Alt+V)
  └── core/chat_backend.py → FastLLM Agent with tools, streaming responses via JS evaluation to UI
       ├── core/agents/autopilot.py   → Computer-use agent tool
       ├── core/tts.py               → Piper TTS synthesis
       └── core/screenshot.py        → Screen capture for vision input
```

- **Agent framework**: `fastllm` — a fork at `git+https://github.com/joao-savietto/fastllm@main`. Use `fastllm_docs.md` for API reference. Agent supports OpenAI-compatible APIs (Ollama, LM Studio, etc.).
- **GUI**: pywebview[qt]/PyQt5/PyQtWebEngine renders `index.html`. Backend methods are exposed as `js_api` to the webview.
- **Voice**: Whisper (STT) via `whisper-cpp-python`, Piper TTS for speech synthesis. Both optional — app runs without them at reduced functionality.
- **Hotkey**: pynput global hotkey (`Ctrl+Alt+V`) triggers voice assistant in a daemon thread.

## Configuration (critical)
- Config stored in `~/.melvin/`: `api.json`, `mcp.json`, `chat_history.json`, Whisper model `.gguf` file, `.env`
- **Priority**: `api.json` > `.env` env vars > hardcoded defaults (see `settings.py`)
- To change API settings at runtime: use `ChatBackend.save_api_config()` — it reloads the `settings` module and reconstructs the Agent. Direct edits to `api.json` without calling this method will **not** take effect until app restart.
- FastLLM MCP servers configured via `~/.melvin/mcp.json`

## Dependencies quirks
- `fastllm` is installed from a GitHub fork, not PyPI — use the local repo version
- `whisper-cpp-python`: if you get GGML errors, force CPU-only: `pip install whisper-cpp-python[cpu]` and uncomment the pinned version in `requirements.txt`
- `onnxruntime-gpu` is listed but Whisper runs CPU via whisper-cpp-python — not GPU-accelerated currently

## Code Style
- flake8 only (no ruff, no black). Max line length 88. Ignore E203, W503, E501.
- Type hints required for all functions. `Optional[X]` over `X | None` (Python 3.9 compat).
- Import order: stdlib → third-party → local (relative preferred within modules). No wildcards.
- Naming: snake_case funcs, PascalCase classes, UPPER_CASE constants, single underscore private, double underscore for class-private/overriding (`__new__`).
- Logging: use `logging.getLogger(__name__)` at module level. `print()` is acceptable for CLI feedback only.
- Docstrings: triple double-quotes. Portuguese comments are acceptable alongside English code.

## Settings module gotcha
`import settings` has side effects: creates `~/.melvin/` directory, generates default `.env`, validates API config files. Do this early — before other local imports that depend on it (e.g., `core/` modules). Multiple files import it as `import settings` (not relative), so the module is loaded once at top level.

## Testing
No test suite exists. When adding tests:
- Prefer real API calls over mocks (TTS, Whisper, LLM)
- Tests go in a `tests/` directory
- Run with: `pytest` / `pytest --cov=core`
