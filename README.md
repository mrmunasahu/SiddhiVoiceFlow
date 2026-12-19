<div align="center">
  <img src="assets/app_icon.png" width="84" alt="Siddhi Voice Flow Logo" />
  <h1>Siddhi Voice Flow</h1>
</div>

A Windows-native, Wispr Flow-inspired desktop **voice dictation, multilingual translation, and neural text-to-speech** utility built with Python, CustomTkinter, Silero ONNX VAD, Faster-Whisper, Groq Cloud, Gemini Cloud, and OpenAI-compatible LLM post-processing.

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)

---

## Studio Dashboard Previews

| Dictation Modes & Custom Hotkeys | AI Engines, Custom LLM & VAD |
| :---: | :---: |
| ![Modes and Hotkeys](assets/preview_modes.png) | ![AI Engines and VAD](assets/preview_ai_keys.png) |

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
git clone https://github.com/mrmunasahu/SiddhiVoiceFlow.git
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

### 3. Configure API Keys or Offline Models
- **Cloud STT / LLM (Recommended):** Right-click the **Siddhi Voice Flow** system tray icon → **Open Studio** → **AI, VAD & Keys**, and enter your **Groq** (`GROQ_API_KEY`) or **Gemini** (`GEMINI_API_KEY`) key (or copy `config.example.json` to `%APPDATA%\SiddhiVoiceFlow\config.json`).
- **100% Offline Mode:** In **Studio → AI, VAD & Keys**, download a local **Faster-Whisper** model (`tiny`, `base`, `small`, etc.) and optionally point post-processing to **Ollama** or **LM Studio**.

---

## How to Use Siddhi Voice Flow

1. **Launch:** Run `pythonw .\siddhi_voice_flow.pyw`, double-click `Run_Voice_Flow.vbs`, or launch the compiled `dist\SiddhiVoiceFlow.exe`. A **Siddhi Voice Flow** icon appears in the Windows system tray.
2. **Hold-to-Talk Dictation (Default: `Ctrl + Win`):** Hold the hotkey, speak naturally (Hindi, Odia, Hinglish, or English), and release — the polished/translated text is automatically pasted into your active app.
3. **Toggle Dictation (Default: `F8`):** Press once to start recording, press `F8` again to stop and paste.
4. **Read Selected Text Aloud (Default: `F9`):** Highlight text anywhere in Windows and press `F9` to hear Microsoft Neural TTS (`edge-tts`) with offline `pyttsx3` fallback.
5. **Customize in Studio Dashboard:** Right-click the tray icon → **Open Studio** to:
   - Switch **Prompt Modes** (`Auto`, `Translate → Fluent English`, `Polish English`, `Formal Email & Letter`, `Technical & Coding`, `Raw Verbatim`)
   - Remap global hotkeys (including single-key **`Right Alt`**)
   - Manage **Custom Vocabulary & Auto-Corrections** and view **WPM / Time-Saved Analytics**
6. **Optional Windows Startup:** Press `Win + R` → type `shell:startup` → place a shortcut to `Run_Voice_Flow_Delayed.vbs` (or `dist\SiddhiVoiceFlow.exe`) inside the Startup folder.

---

## Step-by-Step Guide: Compiling Standalone `.exe`

Follow these steps on Windows 10/11 to build a portable single-file executable (`dist\SiddhiVoiceFlow.exe`) that runs without Python installed:

### Step 1: Prepare Virtual Environment & Dependencies
```powershell
git clone https://github.com/mrmunasahu/SiddhiVoiceFlow.git
cd SiddhiVoiceFlow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### Step 2: Run Unit Tests (Pre-Build Check)
```powershell
python -m unittest discover -s tests -v
```
Confirm all tests pass (`OK`) before packaging.

### Step 3: Build with PyInstaller Spec
`SiddhiVoiceFlow.spec` automatically bundles `siddhi_voice_flow.pyw`, `assets/`, `Siddhi_Voice_Flow.ico`, `faster_whisper` data files, `customtkinter`, `onnxruntime`, and `pystray._win32`:
```powershell
pyinstaller SiddhiVoiceFlow.spec --noconfirm
```

### Step 4: Verify & Run the Compiled `.exe`
- Output path: `dist\SiddhiVoiceFlow.exe` (`~113 MB`, excluded from Git via `.gitignore`).
- Double-click `dist\SiddhiVoiceFlow.exe` (or run `.\dist\SiddhiVoiceFlow.exe` from PowerShell) — your settings and history remain safely stored in `%APPDATA%\SiddhiVoiceFlow\`.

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

## License

Released under the [MIT License](LICENSE).
