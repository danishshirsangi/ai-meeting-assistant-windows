# AI Meeting Assistant — Windows

A Windows desktop port of the AI Meeting Assistant. It combines resume-grounded question answering with microphone and system-audio recording.

The Windows repository is maintained separately from the [macOS application](https://github.com/danishshirsangi/ai-assistant). The two versions share the Gemini client, resume RAG, answer-generation logic and main Qt interface where practical. Their operating-system integrations and local audio/transcription dependencies are separate.

## Features

- PySide6 desktop interface.
- Upload resumes in PDF, DOCX, TXT and Markdown formats.
- Gemini Embedding API creates resume embeddings; local SQLite stores text chunks and vectors.
- Typed questions use semantic retrieval to ground Gemini answers in the uploaded resume.
- Record microphone and Windows speaker output using WASAPI loopback.
- Transcribe both tracks locally with faster-whisper.
- Stream generated answers into the UI and revisit previous questions during the current session.
- Global shortcuts: `Alt + S` to record/stop and `Alt + Q` to hide/restore the window.
- Best-effort Windows capture exclusion using `SetWindowDisplayAffinity`.

## Audio workflow and limitations

The current workflow is **record → stop → transcribe locally → send transcript/context to Gemini → display answer**. It does not continuously detect each interviewer question during an active recording. One recording session creates one transcript and one generated answer; long recordings are not yet segmented into individual question/answer entries.

The default Windows playback device is used for system-audio loopback. Select the intended Windows output device before recording. Microphone and system audio are written to temporary WAV files and deleted after transcription. The transcript, typed question, conversation context and retrieved resume excerpts are sent to Gemini for answer generation. Review Google's current API terms and your organisation's data policy before sending sensitive information.

Capture exclusion is best-effort and is not a security boundary. Some recording and screen-sharing applications may behave differently.

## Requirements

- Windows 10 (Windows 10 version 2004 or later recommended for capture exclusion) or Windows 11, 64-bit.
- Python 3.12, 64-bit.
- Internet access for dependency installation, Gemini requests and the first Whisper model download.
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/api-keys).
- A working microphone. A playback device is needed only for capturing system audio; microphone recording can continue without loopback.

Xcode, Swift, Homebrew, MLX, Ollama, ChromaDB, ONNX Runtime and a separately installed FFmpeg are not required for this Windows build.

## Installation

Open **PowerShell** and run the following commands.

### 1. Install Python 3.12

Install 64-bit Python 3.12 from [python.org](https://www.python.org/downloads/windows/). During setup, enable **Add Python to PATH**.

Verify:

```powershell
py -3.12 --version
```

### 2. Clone the Windows repository

```powershell
git clone https://github.com/danishshirsangi/ai-meeting-assistant-windows.git
cd ai-meeting-assistant-windows
```

The active development branch is currently `mybranch`. Switch to it when required:

```powershell
git checkout mybranch
```

### 3. Create and activate a virtual environment

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python --version
```

If PowerShell activation is blocked by your organisation's policy, use Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

### 4. Install dependencies

```powershell
python -m pip install --upgrade pip wheel setuptools
python -m pip install -r requirements.txt
python -m pip install -r requirements-audio-windows.txt
```

The audio dependencies include faster-whisper and CTranslate2, so installation may download sizeable packages.

### 5. Configure a provider

Launch the app and enter a key in Settings → AI providers. Choose a model and save.
Windows encrypts keys using current-user DPAPI. Older plaintext entries for supported
providers are migrated on startup. Keep the same writable data directory, Windows account
and computer to reuse them. A copy on another computer may need fresh credentials.
The eye reveals only the last six characters for six seconds. Leave the field untouched
when changing only the model. Never share configured folders or commit credentials.

At launch the app requests model catalogs for configured providers without generating
answers. Refresh can use a new key before saving. Catalogs are suggestions, since model
availability and chat support depend on the account. An offline launch keeps your selection.

### 6. Test the Gemini connection

```powershell
python diagnostics\gemini_smoke_test.py
```

The diagnostic checks API-key loading, chat-model access, embeddings and a short generation request. Resolve API or quota errors before troubleshooting audio.

### 7. Launch

```powershell
python main.py
```

The first transcription downloads the `base` faster-whisper model from Hugging Face and caches it locally. Internet access is required for the first download; subsequent runs use the cached model.

## Windows permissions and audio setup

Open **Settings → Privacy & security → Microphone** and enable microphone access for desktop apps. Check that the correct devices are selected:

- **Input:** Windows Settings → System → Sound → Input.
- **Output:** Windows Settings → System → Sound → Output.

The app attempts to record the default output device using WASAPI loopback. If loopback cannot initialize (for example, because the Windows audio driver or Bluetooth/virtual device does not expose a compatible endpoint), microphone recording continues and the app shows a system-audio warning. To capture both sides, confirm the intended output device is selected and audio is playing through it. Some virtual audio devices, Bluetooth routes and exclusive-mode configurations may behave differently.

Global shortcuts may be blocked by security software or another app that has registered the same combination. The on-screen buttons remain available.

## How to use it

### Ask a typed question

1. Click **Upload resume** and select a PDF, DOCX, TXT or MD file.
2. Wait for the resume-indexing confirmation.
3. Type a question in the composer.
4. Click **Generate answer** or press Enter.
5. Select an earlier question in the left panel to revisit its answer.

The local index is stored at:

```text
vector_db_gemini/resume_vectors.sqlite3
```

The database contains extracted text chunks and their embeddings, not a copy of the original resume. Resume text is sent to Gemini when embeddings are created.

### Record a meeting

- Press `Alt + S` or click **Start recording**.
- Speak into the selected microphone while meeting participants speak through the default Windows output device.
- Press `Alt + S` again or click **Stop recording**.
- Wait for local transcription and Gemini answer generation.

### Hide and restore the window

- Press `Alt + Q` or click **Hide window**.
- Press `Alt + Q` again to restore it.

Hiding the window does not stop an active recording.

### Capture privacy

Use **Capture privacy** to request Windows display-affinity exclusion for the main window. This feature depends on Windows version and capture API support. It is not guaranteed in every app; do not treat it as a security control.

### Revisit a session

Open **History** and select a question to see its answer. Questions and answers remain in memory through hiding, minimizing, Settings and provider changes. Switching providers resets the outgoing conversation context. Closing the application ends the session and discards its history. The saved resume and API keys remain on the device.

## Project structure

```text
ai-meeting-assistant-windows/
├── audio/
│   ├── controller.py
│   └── transcriber.py
├── assets/
├── core/
│   ├── answer_generator.py
│   ├── document_loader.py
│   ├── gemini_client.py
│   ├── prompts.py
│   └── resume_rag.py
├── diagnostics/
│   └── gemini_smoke_test.py
├── tests/
├── ui/
│   ├── main_window.py
│   ├── rich_text.py
│   ├── windows_window_privacy.py
│   └── worker.py
├── .env.example
├── main.py
├── requirements.txt
└── requirements-audio-windows.txt
```

## Troubleshooting

**Gemini API key missing**

Enter your key in Settings → AI providers and choose Save and check connection.

**Gemini unavailable**

Run `python diagnostics\gemini_smoke_test.py`. Check internet access, API-key validity, model availability and project quotas.

**No microphone listed**

Check Windows microphone privacy settings, reconnect the input device, and click **Refresh** in the app.

**System audio did not start**

Check that Windows has a default output device. Play audio through that device and retry. As a comparison, test with built-in speakers if you are using Bluetooth or a virtual audio driver.

**Transcription dependency/model error**

Activate the project virtual environment and run:

```powershell
python -m pip install -r requirements-audio-windows.txt
```

Ensure the first model download can reach Hugging Face. The model cache normally does not need to be cleared.

**Global shortcuts do not work**

Use the on-screen controls and check whether another application or security tool is intercepting `Alt + S` or `Alt + Q`.

## Development checks

Run from the repository root:

```powershell
python -m pytest
python -m compileall -q .
```

Windows CI and Windows packaging are manual workflows.

## Privacy notes

- Audio transcription runs locally with faster-whisper.
- Temporary WAV files are removed after transcription.
- Resume text is sent to Gemini when embeddings are created.
- Typed questions, transcripts, conversation context and retrieved resume excerpts are sent to Gemini to generate answers.
- The SQLite resume index stays on the local machine.
- Review Google's current Gemini API pricing, data-use terms and your organisation's requirements before using confidential or personal information.

## Roadmap

- Validate audio devices and capture behavior on Windows 10/11 hardware.
- Add an installer and signed Windows executable.
- Improve long-recording segmentation and question-level audio processing.
- Add selection for system loopback sources.
- Expand Windows hardware integration tests.

## Portable Windows application

Extract the entire portable ZIP into a writable directory and launch AI-Meeting-Assistant.exe.
See packaging/PORTABLE-NOTES.txt for the overlay, shortcuts, privacy and troubleshooting.
The default branch exposes the Build Windows Portable button in GitHub Actions.
It checks out Dev-Setup. Neither packaging nor CI starts on a push.

### Local portable build

The cross-compiled preview uses the CPython 3.12 Windows x64 embeddable distribution
with a GUI launcher built with Zig 0.13.0. Keep the interpreter DLL, standard library,
python.exe and license in the portable root. The launcher loads python312.dll by absolute path.

```sh
zig cc -target x86_64-windows-gnu -Os -s -Wl,--subsystem,windows packaging/launcher.c -luser32 -o AI-Meeting-Assistant.exe
```

Install Windows x64 wheels from both requirements files into packages with uv pip install
using --python-platform windows --python-version 3.12 --target packages --only-binary :all:
and substitute PySide6-Essentials for PySide6. Include packages and import site in python312._pth.
Copy main.py, assets, core, ui and audio. Never include credentials, user data, logs or caches.
This preview is unsigned and has not undergone the manual workflow’s Windows Defender checks.

### Settings and shortcuts

Startup offers an API key and a resume when missing. Choose **Set up later** on either step.
Use Settings for Keyboard Shortcuts, AI providers, Resume and Appearance. History opens
history, microphone selection, typed questions and resume import in the same window.
The black background starts at 50% transparency when protection is active. Protection off
uses a solid background. The slider does not change Windows display affinity.
The Windows register-hotkey check probes Alt plus 26 letters and 10 digits. Results are
specific to this PC at that time. Application menu shortcuts can still conflict.
Alt+Q is the new hide/restore default. Existing saved choices are retained.

### Provider access

Claude, OpenAI, Gemini, Groq, OpenRouter, Mistral, Cerebras and DeepSeek use separate keys.
Model IDs are editable. Generation may require credits even when a connection check succeeds.
All providers request streamed answers. Gemini supports semantic indexing. Other providers
use local keyword retrieval. Relevant resume excerpts are shared with the active provider.
The local resume database remains unencrypted. Do not redistribute a configured directory.


### Response speed

The title bar measures time from submitting a question or stopping recording to the first
answer text, including local transcription and resume lookup. Green means fast (up to
1.5 seconds), amber means moderate (under 4 seconds), and red means slow (4 seconds
or more). The timer stops when text arrives, even while the answer continues. If a
provider sends the whole answer at once, the time includes the entire generation.
Cached speech models start loading during recording. First use may require a download.


### Local AI providers

Choose **Ollama · Free (local)** or **LM Studio · Free (local)** in Settings. Install the respective local server separately, download a compatible text model and start the server. Refresh lists installed models on localhost (Ollama port 11434, LM Studio port 1234). Ollama needs no key for local inference; LM Studio has optional token authentication. The assistant does not install model weights, silently use another provider, or guarantee low latency on a CPU. Local server settings determine whether inference stays on the device. Cloud free-tier quotas and eligibility vary by provider. Model refresh runs asynchronously on startup and when selecting a configured provider; the current selection is retained if discovery fails.


### Window recovery and speech language

On Windows with an available notification area, the assistant uses a tool window and a normal system tray icon with Restore and Quit actions. Minimize sends it to the tray. Alt+Q remains available if registered; the tray provides an alternative if a shortcut is occupied. If the tray is unavailable, normal taskbar minimization is retained. The process is not hidden from Task Manager.

Local faster-whisper now detects mixed languages rather than forcing English and converts Hindi transcript words to Roman-script Hinglish without a second AI call. English and technical terms already recognized in English stay unchanged. Transliteration and mixed-language recognition are best effort; model errors, rapid code switching, and non-Hindi languages may need correction. Answers are prompted to use English or natural Roman Hinglish. Multilingual decoding may take extra time compared with English-only recognition.
