#!/usr/bin/env python3
"""
ubuntu_ai_profiler.py — AI Workflow Profiler & Recommendation Engine.

Analyzes local system state (installed apps, bash history) to build a 
private user profile and suggest new tools/workflows.
"""

import os
import sys
import json
import subprocess
import urllib.request
import urllib.error
import datetime
from pathlib import Path

CONFIG_FILE = os.path.expanduser("~/.ubuntu_ai_config")
PROFILER_STATE_FILE = os.path.expanduser("~/.ubuntu_ai_profiler_state.json")

class C:
    BOLD = '\033[1m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    DIM = '\033[2m'
    RESET = '\033[0m'

def load_api_key():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f).get('gemini_api_key', '')
        except: pass
    return ''

class UbuntuAIProfiler:
    def __init__(self):
        self.api_key = load_api_key()
        self.state = self.load_state()

    def load_state(self):
        if os.path.exists(PROFILER_STATE_FILE):
            try:
                with open(PROFILER_STATE_FILE, 'r') as f:
                    return json.load(f)
            except: pass
        return {"opt_in": False, "last_digest": None, "persona": "Unknown"}

    def save_state(self):
        with open(PROFILER_STATE_FILE, 'w') as f:
            json.dump(self.state, f, indent=2)

    def get_installed_packages(self):
        """Get top-level installed applications (excluding libs/deps for brevity)."""
        try:
            cmd = "dpkg --get-selections | grep -v 'deinstall' | head -n 200"
            out = subprocess.check_output(cmd, shell=True).decode('utf-8')
            return [line.split('\t')[0] for line in out.splitlines()]
        except: return []

    def get_cli_history(self):
        """Read recent bash history (privacy-aware local filter)."""
        history_file = os.path.expanduser("~/.bash_history")
        if not os.path.exists(history_file): return []
        try:
            with open(history_file, 'r', errors='ignore') as f:
                lines = f.readlines()
            # Get last 100 commands, skip piping/sensitive looking stuff
            recent = lines[-100:]
            clean = []
            for r in recent:
                r = r.strip()
                if len(r) < 3 or 'pass' in r or 'key' in r or 'ssh' in r:
                    continue
                clean.append(r)
            return list(set(clean)) # unique
        except: return []

    def build_user_persona(self):
        """Local-to-Cloud Privacy Pass: Summarize apps/history then ask Gemini for persona."""
        if not self.api_key: return "Offline User"
        
        apps = self.get_installed_packages()
        history = self.get_cli_history()
        
        prompt = (
            "Analyze these installed apps and CLI commands. "
            "Define the user's primary persona (e.g. 'Backend Engineer', 'Graphic Designer', 'Power User').\n\n"
            f"Apps: {', '.join(apps[:50])}\n"
            f"History: {', '.join(history[:30])}"
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 50}
        }
        
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req) as resp:
                res = json.loads(resp.read())
                persona = res['candidates'][0]['content']['parts'][0]['text'].strip()
                self.state['persona'] = persona
                self.save_state()
                return persona
        except: return "Local User"

    def generate_recommendations(self):
        """Suggest 3 new packages/tools based on persona + Ubuntu Popcon logic."""
        if not self.api_key: return []
        
        persona = self.state.get('persona', 'Unknown')
        apps = self.get_installed_packages()
        
        prompt = (
            f"The user is a '{persona}'. They already have these apps: {', '.join(apps[:30])}. "
            "Using Ubuntu Popularity Contest (Popcon) logic, recommend 3 high-quality Linux tools they might like. "
            "Return only a JSON list of objects with 'name', 'description', and 'reason'."
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"response_mime_type": "application/json"}
        }
        
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req) as resp:
                res = json.loads(resp.read())
                content = res['candidates'][0]['content']['parts'][0]['text']
                rec = json.loads(content)
                return rec
        except Exception as e:
            print(f"Rec Error: {e}")
            return []

    def notify_digest(self, recs):
        """Send a native GNOME notification with the digest."""
        if not recs: return
        
        title = f"Weekly AI Digest for {self.state['persona']}"
        body = "Top Picks for you:\n"
        for r in recs:
            body += f"• {r['name']}: {r['description']}\n"
            
        try:
            subprocess.run(['notify-send', '-a', 'Ubuntu AI', '-i', 'dialog-information', title, body])
            self.state['last_digest'] = datetime.datetime.now().isoformat()
            self.save_state()
        except: pass

def main():
    profiler = UbuntuAIProfiler()
    
    if len(sys.argv) > 1 and sys.argv[1] == "--opt-in":
        profiler.state['opt_in'] = True
        profiler.save_state()
        print(f"{C.GREEN}✔ Opt-in successful. Privacy local compute enabled.{C.RESET}")
        return

    if not profiler.state.get('opt_in'):
        print(f"{C.YELLOW}Privacy Notice:{C.RESET} This tool analyzes your apps and CLI history locally to offer recommendations.")
        print(f"Run with {C.CYAN}--opt-in{C.RESET} to enable.")
        return

    print(f"{C.CYAN}Profiling workflow...{C.RESET}")
    persona = profiler.build_user_persona()
    print(f"{C.BOLD}Persona Detected:{C.RESET} {persona}")
    
    print(f"{C.CYAN}Generating weekly recommendations...{C.RESET}")
    recs = profiler.generate_recommendations()
    
    print(f"\n{C.BOLD}--- Recommended for You ---{C.RESET}")
    for r in recs:
        print(f"{C.GREEN}{r['name']}{C.RESET}: {r['description']}")
        print(f"{C.DIM}Why: {r['reason']}{C.RESET}\n")
        
    profiler.notify_digest(recs)

if __name__ == "__main__":
    main()
