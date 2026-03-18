# 🤖 Ubuntu AI Assistant

A **fully native, deeply integrated AI assistant for Ubuntu Linux** — spanning the terminal, a GTK4 desktop GUI, a GNOME Shell extension, a background daemon, and a vision/OCR capture tool.

---

## 🗂 Project Structure

```
ubuntu_ai_assistant/
├── ubuntu_ai.py              # CLI tool (interactive + single-shot)
├── ubuntu_ai_gui.py          # GTK4 + Adwaita native desktop app
├── ubuntu_ai_daemon.py       # D-Bus notification digest daemon
├── ubuntu_ai_vision.py       # XDG screenshot portal + OCR + multimodal AI
├── ubuntu_ai_assistant.html  # Web-based frontend (runs in browser)
├── ubuntu-ai-extension/      # GNOME Shell extension
│   ├── extension.js          # Lifecycle, panel icon, context capture
│   ├── prefs.js              # AdwPreferencesWindow
│   ├── metadata.json         # Shell version 45/46/47 manifest
│   ├── schemas/              # GSettings schema
│   └── test-xvfb.sh          # Headless CI test runner
└── .github/
    └── workflows/
        └── gnome-ci.yml      # GitHub Actions CI pipeline
```

---

## ⚡ Features

### 🖥️ CLI Tool (`ubuntu_ai.py`)
- **Offline mode** with built-in commands: `health`, `disk space`, `logs`, `network`, `update`, `firewall`, `clean`
- **Gemini AI** integration for full conversational assistance
- **Conversational memory** across a session (context-aware multi-turn)
- **Pipe support**: `cat /etc/fstab | ubuntu-ai "what does this do?"`
- **File injection**: `ubuntu-ai -f myfile.py "explain this"`
- **Command extraction** with one-click execution prompt
- **Safety guard** blocks destructive commands (`rm -rf`, `dd`, `mkfs`, etc.)
- **Script saving**: save any AI-generated commands as executable `.sh` files
- **Per-app context** switching (Coding / Writing / Web Browsing modes) via GNOME focus tracking

```bash
# Interactive mode
./ubuntu_ai.py

# Single query
./ubuntu_ai.py "how do I monitor disk I/O?"

# Pipe stdin
dmesg | tail -n 20 | ./ubuntu_ai.py "what errors are here?"

# Analyze a file
./ubuntu_ai.py -f /etc/ssh/sshd_config "is this secure?"

# Setup API key
./ubuntu_ai.py --setup
```

---

### 🪟 Desktop GUI (`ubuntu_ai_gui.py`)
- **AdwNavigationSplitView** — modern sidebar + chat pane layout
- **GtkListView + SignalListItemFactory** — GPU-efficient message rendering
- **Streaming token insertion** via `GLib.idle_add` (never freezes UI)
- **Pango Markdown renderer** — bold, italic, inline code
- **Code blocks** with language label + one-click copy button
- **AdwPreferencesWindow** — inline API key management
- **Per-app context awareness** reads active focus from GNOME extension

```bash
./ubuntu_ai_gui.py
```
> Requires: `python3-gi` with GTK4 and Adwaita bindings

---

### 🔔 Notification Daemon (`ubuntu_ai_daemon.py`)
- **D-Bus eavesdrop** on `org.freedesktop.Notifications → Notify`
- **Batch digesting** every N minutes (configurable)
- **AI urgency classification**: `[CRITICAL]`, `[NORMAL]`, `[LOW]`
- **GNOME DND integration**: reads `org.gnome.desktop.notifications.show-banners` and suppresses low-urgency digests during Do Not Disturb
- Delivers AI summaries back through the native notification daemon

```bash
# Install dependency
sudo apt install python3-dbus

# Start daemon
./ubuntu_ai_daemon.py
```

---

### 📷 Vision AI (`ubuntu_ai_vision.py`)
- **XDG Desktop Portal** screenshot capture (works on Wayland + X11)
- **Tesseract OCR** with OSD language detection
- **Bounding box annotation** using ImageMagick `convert`
- **Multimodal Gemini 1.5 Flash** — passes both image + OCR text for analysis
- **Active app context injection** (from GNOME focus tracker)

```bash
# Install dependencies
sudo apt install tesseract-ocr imagemagick

# Run (interactive area select opens via portal)
./ubuntu_ai_vision.py

# Ask a specific question about the screenshot
./ubuntu_ai_vision.py "What errors are visible on screen?"
```

---

### 🔌 GNOME Shell Extension (`ubuntu-ai-extension/`)
- Panel icon in the top-right status area
- **Start/Stop Notification Daemon** toggle menu item
- **Launch Interactive CLI** in `gnome-terminal`
- **Open Desktop App** (launches `ubuntu_ai_gui.py`)
- **Take Vision AI Screenshot** (launches `ubuntu_ai_vision.py`)
- **Native focus tracking**: writes active app metadata to `~/.ubuntu_ai_active_context` on every window switch — enabling per-app AI mode (Coding / Writing / Browsing)
- **AdwPreferencesWindow** accessible from the menu
- Properly cleans up processes and signals on `disable()`
- Tested via headless **xvfb** CI pipeline

#### Install Extension
```bash
# Pack (already done)
cd ubuntu-ai-extension
gnome-extensions pack --force --extra-source=schemas/

# Install
gnome-extensions install ubuntu-ai@prabaharan.github.com.shell-extension.zip --force

# Re-login or restart GNOME Shell
# Then enable via GNOME Extensions app
```

---

### 🌐 Web Interface (`ubuntu_ai_assistant.html`)
- Sleek dark-mode web frontend
- Gemini API integration (set key via Settings ⚙️)
- Built-in offline commands (no API key required)
- Run via the local server already started:

```bash
python3 -m http.server 8080
# Open: http://localhost:8080/ubuntu_ai_assistant.html
```

---

## 🔑 Setup

1. **Get a free Gemini API Key**: [https://aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)
2. **Configure the CLI:**
   ```bash
   ./ubuntu_ai.py --setup
   ```
   This saves to `~/.ubuntu_ai_config`.  All tools (CLI, GUI, daemon, vision) read from the same file.

3. **Optional alias for easy access:**
   ```bash
   echo "alias ubuntu-ai='~/ubuntu_ai_assistant/ubuntu_ai.py'" >> ~/.bashrc
   source ~/.bashrc
   ubuntu-ai "what's eating my RAM?"
   ```

---

## 🧪 CI Testing

```bash
# Run headless xvfb tests locally
cd ubuntu-ai-extension
./test-xvfb.sh
```

GitHub Actions automatically runs the CI pipeline on every push/PR (`gnome-ci.yml`).

---

## 📦 Dependencies

| Component | Dependency | Install |
|---|---|---|
| CLI tool | Python 3 stdlib only | Built-in |
| GTK GUI | python3-gi, GTK4, Adwaita | `sudo apt install python3-gi gir1.2-adw-1` |
| Daemon | python3-dbus | `sudo apt install python3-dbus` |
| Vision | tesseract-ocr, imagemagick | `sudo apt install tesseract-ocr imagemagick` |
| Extension | GNOME Shell 45+ | Built-in on Ubuntu 23.10+ |

---

## 🗺 Architecture

```
                  ┌──────────────────────────────────────────┐
                  │           GNOME Shell Extension           │
                  │  (Panel Menu, Focus Tracker, App Context)│
                  └────────────┬──────────────┬──────────────┘
                               │              │
           ┌───────────────────┘              └────────────────────┐
           ▼                                                        ▼
 ┌──────────────────┐    ~/.ubuntu_ai_active_context    ┌──────────────────┐
 │  ubuntu_ai.py    │◄─────────────────────────────────►│ubuntu_ai_gui.py  │
 │  (CLI / Pipe)    │                                    │ (GTK4 Desktop)   │
 └────────┬─────────┘                                    └────────┬─────────┘
          │                                                        │
          └─────────────────────┬──────────────────────────────────┘
                                ▼
                    ┌──────────────────────┐
                    │  Gemini Flash API    │
                    │  (Text + Multimodal) │
                    └──────────┬───────────┘
                               │
       ┌───────────────────────┴──────────────┐
       ▼                                       ▼
┌─────────────────┐                  ┌──────────────────┐
│ubuntu_ai_daemon │                  │ubuntu_ai_vision  │
│ (D-Bus Digest)  │                  │ (OCR + XDG Portal│
└─────────────────┘                  └──────────────────┘
```

---

*Built with ❤️ for Ubuntu Linux — GPL-3.0 Licensed*
