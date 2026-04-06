# AI Dungeon Master

An AI-powered Dungeon Master device for kids. Uses a local LLM (Mistral 7B via Ollama) for narration, Whisper for speech-to-text, and Piper for multi-voice text-to-speech. Features a pygame display with an animated hooded DM figure, party stats bar, and word-by-word narration synced to speech. Parents configure adventures through a web UI or the in-app start screen.

## Features

- **Voice interaction** — Push-to-talk with speech recognition (Whisper) and multi-voice TTS (Piper)
- **Animated DM** — Hooded figure with amplitude-driven mouth animation
- **Multiple character voices** — Narrator, NPCs, and unnamed characters each get distinct voices
- **Campaign system** — YAML-driven campaigns with party, NPCs, adventure arcs, and guardrails
- **Start screen** — Edit players (name, race, class, abilities) before starting
- **Pause & save** — Pause mid-game, save progress, resume later from the start screen
- **Web config UI** — Parent-friendly browser interface at http://localhost:8080
- **D&D rules** — Condensed DMG rules reference included in the LLM prompt
- **Kid-safe guardrails** — Configurable violence level, no character death, always winnable

## Hardware

**Production (Jetson Orin Nano Super):**
- NVIDIA Jetson Orin Nano Super 8GB
- Waveshare 7" HDMI display (1024x600)
- ReSpeaker USB Mic Array v2.0
- Adafruit MAX98357A I2S amp + 3W speaker
- 60mm illuminated arcade button (GPIO pin 18)

**Development (Windows desktop):**
- Any NVIDIA GPU (RTX recommended)
- USB mic/speaker combo
- PTT via SPACEBAR, pause via ESC

---

## Windows Development Setup

### 1. Install Ollama

Download from [ollama.ai](https://ollama.ai), then:

```bash
ollama pull mistral:7b-instruct-q4_K_M
```

### 2. Install Python Dependencies

Requires Python 3.10+.

```bash
pip install -r requirements.txt
```

PyAudio on Windows may need:
```bash
pip install pipwin && pipwin install pyaudio
```

### 3. Install Piper TTS

Download from [Piper releases](https://github.com/rhasspy/piper/releases) — get `piper_windows_amd64.zip`. Extract to `piper/` in the project root.

Download voice models (`.onnx` + `.onnx.json`) from [Piper voices](https://github.com/rhasspy/piper/blob/master/VOICES.md) and place in `voices/`:
- `en_US-ryan-high` (narrator)
- `en_US-danny-low` (villain)
- `en_GB-alba-medium` (female NPCs)
- `en_GB-cori-high` (elderly/wise NPCs)

### 4. Run

```bash
python main.py
```

- Start screen appears — edit players, then click **Start Adventure**
- Web config UI available at http://localhost:8080
- Hold **SPACEBAR** to talk, release to send
- Press **ESC** or click the pause button to pause/save/quit
- Quit returns to the start screen

---

## Jetson Production Setup

### 1. Install JetPack 6

Flash JetPack 6 (Ubuntu 22.04) using NVIDIA SDK Manager.

### 2. Install Dependencies

```bash
curl -fsSL https://ollama.ai/install.sh | sh
ollama pull mistral:7b-instruct-q4_K_M
pip install -r requirements.txt
```

### 3. Configure

Edit `config.py`:
```python
DEV_MODE = False
```

### 4. Enable Services

```bash
sudo cp services/ollama.service /etc/systemd/system/
sudo cp services/dm-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable ollama dm-app
sudo systemctl start ollama dm-app
```

---

## Web Config UI

Open http://localhost:8080 in any browser (available as soon as the app starts).

| Tab | Controls |
|---|---|
| **Campaign** | Name, setting, tone, age group |
| **Guardrails** | Violence level, scary content, player death, max words |
| **Party** | Add/remove players with race/class dropdowns |
| **Characters** | Narrator voice, NPC voices with preview |
| **Adventure** | Three-act structure, win condition, opening scene |

---

## Adding Custom Mouth Sprites

Place 5 PNGs in `display/assets/mouth/`:
- `closed.png`, `slight.png`, `half.png`, `open.png`, `wide.png`
- ~300x350px with transparency
- Auto-detected on launch

---

## Adding D&D Rules Knowledge

Place the condensed rules in `dm_rules.yaml` (already included). The LLM uses these for ability checks, combat, difficulty classes, and encounter guidance. Edit the file to customize which rules the DM follows.

To add content from your own DMG or sourcebooks, place PDFs in the `local/` folder (gitignored) and extract key rules into `dm_rules.yaml`.

---

## Troubleshooting

| Issue | Fix |
|---|---|
| Ollama not responding | Run `ollama serve` and check `curl http://localhost:11434/api/tags` |
| No audio output | Check `config.py` DEV_OUTPUT_DEVICE_NAME matches your speaker |
| Mic not working | Check `config.py` DEV_INPUT_DEVICE_NAME matches your mic |
| Piper not found | Set `PIPER_BINARY` path in `config.py` |
| Display wrong size | Adjust `SCREEN_WIDTH`/`SCREEN_HEIGHT` in `config.py` |

---

## Project Structure

```
ai-dungeon-master/
├── main.py                  # Entry point — start screen → game loop
├── config.py                # DEV_MODE flag and all settings
├── campaign.yaml            # Campaign config (editable via UI)
├── dm_rules.yaml            # Condensed D&D rules for the LLM
├── requirements.txt         # Python dependencies
├── core/
│   ├── llm.py               # Ollama LLM with conversation history
│   ├── stt.py               # Whisper speech-to-text
│   ├── tts.py               # Piper multi-voice TTS with amplitude
│   ├── gpio_handler.py      # PTT button (GPIO or keyboard)
│   ├── audio.py             # Mic recording
│   ├── prompt_builder.py    # Builds LLM prompt from YAML + rules
│   └── save_manager.py      # Save/load game state
├── display/
│   ├── ui.py                # Pygame game display with pause menu
│   ├── start_screen.py      # Multi-screen start menu + player editor
│   ├── mouth.py             # Hooded figure with animated mouth
│   ├── party_bar.py         # Player stats bar
│   └── assets/mouth/        # Custom sprite frames (add PNGs here)
├── web/
│   ├── app.py               # Flask web config backend
│   ├── templates/index.html # Config wizard frontend
│   └── static/style.css     # D&D-themed styles
├── services/
│   ├── ollama.service        # systemd for Ollama
│   └── dm-app.service        # systemd for the app
├── voices/                   # Piper .onnx voice models (gitignored)
├── piper/                    # Piper binary (gitignored)
├── saves/                    # Saved game files (gitignored)
└── local/                    # Personal files, PDFs (gitignored)
```
