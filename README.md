# Siddhi Voice Flow

A Windows-native, Wispr Flow-inspired desktop **voice dictation, multilingual translation, and neural text-to-speech** utility built with Python, CustomTkinter, Silero ONNX VAD, Faster-Whisper, Groq Cloud, Gemini Cloud, and OpenAI-compatible LLM post-processing.

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)

---

## Key Features

- **Multilingual Speech → Fluent English (`translate_en`) & Prompt Modes:**
  - **Auto (App-Aware):** Automatically detects your foreground window (`VS Code`, `Cursor`, `Terminal`, `Microsoft Word`, `Outlook`, `Chrome`, `WhatsApp`, etc.) and adapts formatting prompts dynamically.
  - **Translate → Fluent English:** Dictate naturally in Hindi, Odia, Hinglish, or Indian English and paste crisp English output.
  - **Polish English / Formal Email & Letter / Technical & Coding / Raw Verbatim** selectable from the tray menu or Studio Dashboard.
- **Silero ONNX Voice Activity Detection (VAD):** Strips dead air and skips pure silence/background noise *before* calling cloud APIs or local Whisper, reducing latency and preventing subtitle hallucinations.
- **Flexible Speech & LLM Backends:**
  - **Cloud STT:** Groq (`whisper-large-v3` + configurable Groq LLM cleanup) or Google Gemini (`gemini-3.5-flash-lite` direct multimodal audio).
  - **100% Offline Local STT:** Faster-Whisper CPU/INT8 models (`tiny`, `base`, `small`, `medium`, `large-v3-turbo`, `distil-large-v3`, `large-v3`) managed right inside Studio.
  - **OpenAI-Compatible Post-Processing:** Route transcripts through **Ollama**, **LM Studio**, **OpenRouter**, or any `/v1/chat/completions` endpoint.
- **Configurable Global Hotkeys:** Remap **Hold-to-Talk** (default `ctrl+win`), **Toggle Dictation** (`f8`), and **Read Selected Text Aloud** (`f9`) in the Studio UI.
- **Custom Vocabulary & Auto-Correction Dictionary:** Bias Whisper prompts with domain terminology and enforce deterministic longest-match phrase replacements.
- **Neural Read-Aloud TTS:** Press `F9` over highlighted text anywhere in Windows to hear Microsoft Neural speech (`edge-tts`) with offline SAPI5 (`pyttsx3`) fallback.
- **Privacy-Safe Data Storage:** All personal API keys, transcript history, analytics stats, logs, and downloaded models are stored outside the repository in `%APPDATA%\SiddhiVoiceFlow\`.

---

## Quick Start

### 1. Clone & Install
```powershell
git clone https://github.com/<your-username>/SiddhiVoiceFlow.git
cd SiddhiVoiceFlow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Run
```powershell
pythonw .\siddhi_voice_flow.pyw
```
*(Or double-click `Run_Voice_Flow.vbs` on Windows.)*

### 3. Configure Keys / Models
- Right-click the **Siddhi Voice Flow** system tray icon → **AI, VAD & Keys** (or copy `config.example.json` to `%APPDATA%\SiddhiVoiceFlow\config.json` or set `GROQ_API_KEY` / `GEMINI_API_KEY` environment variables).

---

## Project Structure

```text
SiddhiVoiceFlow/
├── siddhi_voice_flow.pyw      # Floating pill UI, audio capture, tray & TTS runner
├── studio_dashboard.py        # CustomTkinter Analytics, History, Modes, Vocabulary & AI UI
├── transcriber.py             # Unified STT + OpenAI-compatible/Groq/Gemini post-processing
├── vad_processor.py           # Silero ONNX VAD silence trimming
├── context_detector.py        # Active foreground window & app classifier
├── hotkey_manager.py          # Configurable global hotkey parser & poller
├── config_manager.py          # Config schema, prompt modes, secrets & dictionary engine
├── stats_manager.py           # WPM, time-saved analytics & searchable transcript history
├── paths.py                   # %APPDATA% data paths & legacy migration
├── config.example.json        # Safe template configuration (no secrets)
├── SiddhiVoiceFlow.spec       # Portable PyInstaller build specification
├── Run_Voice_Flow.vbs         # Silent Windows launcher
└── tests/test_voice_flow.py   # Automated unit test suite
```

---

## Testing & Building Standalone `.exe`

Run tests:
```powershell
python -m unittest discover -s tests -v
```

Build standalone Windows executable:
```powershell
pip install -r requirements-dev.txt
pyinstaller SiddhiVoiceFlow.spec --noconfirm
```
Output is generated at `dist\SiddhiVoiceFlow.exe` (excluded from Git via `.gitignore`).

---

## License

Released under the [MIT License](LICENSE).
