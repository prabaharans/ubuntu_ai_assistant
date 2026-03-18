#!/usr/bin/env python3
"""
ubuntu_ai_apt.py — AI-powered APT package manager bridge.

Features:
  - Natural language → apt command translation via Gemini
  - Plain-English confirmation dialog before execution
  - Undo stack: tracks install/remove events for reversal
  - APT::Pre-Invoke hook to log raw apt invocations
  - Works standalone or imported by ubuntu_ai.py / ubuntu_ai_gui.py
"""

import os
import sys
import json
import re
import subprocess
import datetime
import urllib.request
import urllib.error
import argparse

# ─── Paths ────────────────────────────────────────────────────────
CONFIG_FILE    = os.path.expanduser("~/.ubuntu_ai_config")
APT_HOOK_FILE  = "/etc/apt/apt.conf.d/99ubuntu-ai-hook"
UNDO_LOG_FILE  = os.path.expanduser("~/.ubuntu_ai_apt_undo.json")
APT_HOOK_SCRIPT = os.path.expanduser("~/ubuntu_ai_assistant/apt_hook_logger.sh")

# ─── Colors ───────────────────────────────────────────────────────
class C:
    BOLD    = '\033[1m'
    GREEN   = '\033[92m'
    YELLOW  = '\033[93m'
    RED     = '\033[91m'
    CYAN    = '\033[96m'
    ORANGE  = '\033[38;5;208m'
    DIM     = '\033[2m'
    RESET   = '\033[0m'

# ─── Config ───────────────────────────────────────────────────────
def load_api_key():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f).get('gemini_api_key', '')
        except Exception:
            pass
    return ''

# ─── Undo Stack ───────────────────────────────────────────────────
def load_undo_log():
    if os.path.exists(UNDO_LOG_FILE):
        try:
            with open(UNDO_LOG_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_undo_log(log):
    with open(UNDO_LOG_FILE, 'w') as f:
        json.dump(log[-50:], f, indent=2)   # Keep last 50 events

def push_undo_event(action, packages):
    """Record a package action so it can be reversed."""
    log = load_undo_log()
    log.append({
        "timestamp": datetime.datetime.now().isoformat(),
        "action":    action,        # 'install' | 'remove'
        "packages":  packages,      # list[str]
    })
    save_undo_log(log)

def undo_last():
    """Reverse the most recent package action."""
    log = load_undo_log()
    if not log:
        print(f"{C.YELLOW}Undo stack is empty — nothing to undo.{C.RESET}")
        return

    event = log[-1]
    ts       = event['timestamp']
    action   = event['action']
    packages = event['packages']

    reverse_action = 'remove' if action == 'install' else 'install'
    pkg_str = ' '.join(packages)

    print(f"\n{C.BOLD}Last action:{C.RESET} {action} {', '.join(packages)}")
    print(f"{C.DIM}Recorded at: {ts}{C.RESET}\n")

    confirm = _confirm_dialog(
        action=f"Undo → {reverse_action}",
        packages=packages,
        summary=f"This will {reverse_action} the packages that were recently {action}ed."
    )
    if not confirm:
        print("Undo cancelled.")
        return

    cmd = ['sudo', 'apt', reverse_action, '-y'] + packages
    _run_apt(cmd)
    # Pop from stack
    save_undo_log(log[:-1])

# ─── APT Hook ─────────────────────────────────────────────────────
HOOK_SCRIPT_CONTENT = """\
#!/bin/bash
# Ubuntu AI APT Pre-Invoke Logger
# Logs every apt command to ~/.ubuntu_ai_apt_history.log
LOG="$HOME/.ubuntu_ai_apt_history.log"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] APT invoked: $@" >> "$LOG"
"""

APT_CONF_CONTENT = 'APT::Pre-Invoke {{ "{script}" }};'.format(script=APT_HOOK_SCRIPT)

def install_apt_hook():
    """Write the APT::Pre-Invoke hook config + logger script (requires sudo)."""
    # Write the logger script
    os.makedirs(os.path.dirname(APT_HOOK_SCRIPT), exist_ok=True)
    with open(APT_HOOK_SCRIPT, 'w') as f:
        f.write(HOOK_SCRIPT_CONTENT)
    os.chmod(APT_HOOK_SCRIPT, 0o755)
    print(f"{C.GREEN}✔ Logger script written to {APT_HOOK_SCRIPT}{C.RESET}")

    # Write APT conf (needs sudo)
    try:
        result = subprocess.run(
            ['sudo', 'tee', APT_HOOK_FILE],
            input=APT_CONF_CONTENT.encode(),
            capture_output=True
        )
        if result.returncode == 0:
            print(f"{C.GREEN}✔ APT::Pre-Invoke hook installed at {APT_HOOK_FILE}{C.RESET}")
        else:
            print(f"{C.RED}Failed to write hook (sudo error): {result.stderr.decode()}{C.RESET}")
    except Exception as e:
        print(f"{C.RED}Error installing hook: {e}{C.RESET}")

# ─── AI Translation ───────────────────────────────────────────────
def nl_to_apt(api_key, natural_query):
    """Ask Gemini to translate a natural-language request into an apt command."""
    system_prompt = (
        "You are an Ubuntu Linux APT package manager AI assistant. "
        "When given a natural language description, respond ONLY with the exact "
        "apt command(s) to run — nothing else, no explanation, no markdown fences. "
        "Examples:\n"
        "  Input: install python\n"
        "  Output: sudo apt install python3\n\n"
        "  Input: remove libreoffice\n"
        "  Output: sudo apt remove libreoffice\n\n"
        "  Input: search for text editors\n"
        "  Output: apt search 'text editor'\n\n"
        "  Input: show info about nginx\n"
        "  Output: apt show nginx\n\n"
        "If the request mentions multiple packages, include all of them on one line."
    )

    if not api_key:
        # Offline rule-based fallback
        return _offline_nl_to_apt(natural_query)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": natural_query}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 128}
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read())
            return result['candidates'][0]['content']['parts'][0]['text'].strip()
    except Exception as e:
        print(f"{C.RED}AI translation error: {e}. Falling back to offline.{C.RESET}")
        return _offline_nl_to_apt(natural_query)

def _offline_nl_to_apt(query):
    """Simple regex-based offline fallback for common patterns."""
    q = query.lower()
    pkg = re.sub(r'^(install|remove|uninstall|search for|look for|find|show info about|info on)\s+', '', q).strip()

    if any(w in q for w in ['install', 'get ', 'add ']):
        return f"sudo apt install {pkg}"
    if any(w in q for w in ['remove', 'uninstall', 'delete', 'purge']):
        return f"sudo apt remove {pkg}"
    if any(w in q for w in ['search', 'find', 'look for']):
        return f"apt search '{pkg}'"
    if any(w in q for w in ['info', 'show', 'details', 'about']):
        return f"apt show {pkg}"
    if any(w in q for w in ['update']):
        return "sudo apt update"
    if any(w in q for w in ['upgrade']):
        return "sudo apt update && sudo apt upgrade -y"
    if any(w in q for w in ['autoremove', 'clean', 'purge unused']):
        return "sudo apt autoremove -y && sudo apt clean"
    return f"apt search '{pkg}'"

def _ai_plain_english_summary(api_key, apt_command):
    """Ask Gemini to describe what the command will do in plain English."""
    if not api_key:
        return f"This will run: {apt_command}"

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text":
            "You are a helpful Ubuntu Linux assistant. "
            "Describe in ONE concise sentence what the following apt command will do. "
            "Do not repeat the command itself. Be friendly and non-technical."
        }]},
        "contents": [{"role": "user", "parts": [{"text": apt_command}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 80}
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read())
            return result['candidates'][0]['content']['parts'][0]['text'].strip()
    except Exception:
        return f"This will run: {apt_command}"

# ─── Confirmation Dialog ──────────────────────────────────────────
def _confirm_dialog(action, packages, summary):
    """Show a terminal confirmation box and return True if user confirms."""
    print()
    print(f"{'─'*52}")
    print(f"  {C.BOLD}{C.ORANGE}Ubuntu AI Package Manager{C.RESET}")
    print(f"{'─'*52}")
    print(f"  {C.BOLD}Action:{C.RESET}   {C.CYAN}{action.upper()}{C.RESET}")
    if packages:
        print(f"  {C.BOLD}Packages:{C.RESET} {', '.join(packages)}")
    print(f"  {C.BOLD}Summary:{C.RESET}  {summary}")
    print(f"{'─'*52}")
    try:
        answer = input(f"  {C.GREEN}Proceed?{C.RESET} [Y/n]: ").strip().lower()
        return answer in ('', 'y', 'yes')
    except (KeyboardInterrupt, EOFError):
        return False

# ─── Command Parser ───────────────────────────────────────────────
def _extract_packages(apt_cmd):
    """Pull package names out of an apt command string (heuristic)."""
    parts = apt_cmd.split()
    packages = []
    skip_next = False
    skip_verbs = {'sudo', 'apt', 'apt-get', 'install', 'remove', 'purge',
                  'update', 'upgrade', 'autoremove', 'clean', 'search', 'show',
                  '-y', '--yes', '-q', '--quiet'}
    for p in parts:
        if skip_next:
            skip_next = False
            continue
        if p.startswith('-'):
            skip_next = p in ('-o', '-t')
            continue
        if p in skip_verbs:
            continue
        # Skip shell operators
        if p in ('&&', '||', ';'):
            break
        packages.append(p)
    return packages

def _detect_action(apt_cmd):
    """Detect whether it's an install or remove so we can record the undo."""
    c = apt_cmd.lower()
    if 'install' in c: return 'install'
    if 'remove' in c or 'purge' in c: return 'remove'
    return None

def _simulate_apt(cmd_list):
    """Run apt with --simulate to detect conflicts and unmet dependencies."""
    sim_cmd = [c for c in cmd_list if c != 'sudo']
    # Add -s/--simulate if not present
    if '-s' not in sim_cmd and '--simulate' not in sim_cmd:
        sim_cmd.insert(1, '-s')
    
    try:
        proc = subprocess.run(sim_cmd, capture_output=True, text=True, timeout=10)
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as e:
        return -1, "", str(e)

def _get_conflict_explanation(api_key, error_msg, command):
    """Ask Gemini to explain the APT conflict and suggest pinning/alternatives."""
    system_prompt = (
        "You are an Ubuntu APT expert. Analysis of package conflicts is your specialty. "
        "The user tried to run a command and it failed with unmet dependencies. "
        "Provide a structured response in the following format:\n\n"
        "ROOT CAUSE: (Why does this fail? e.g. Version mismatch in libc6)\n"
        "EXPLANATION: (One clear sentence in plain English)\n"
        "SUGGESTED ACTION: (A specific command or strategy: e.g. 'sudo apt install package=version' or 'Try package-common instead')\n"
        "PINNING ADVICE: (If applicable, suggest a /etc/apt/preferences.d/ entry)\n"
    )
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": f"Command: {command}\n\nError Output:\n{error_msg}"}]}],
        "generationConfig": {"temperature": 0.2}
    }
    
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read())
            return result['candidates'][0]['content']['parts'][0]['text'].strip()
    except Exception as e:
        return f"Could not analyze conflict: {e}"

def _run_apt(cmd_list):
    """Execute an apt command, capturing exit code."""
    print(f"\n{C.DIM}Running: {' '.join(cmd_list)}{C.RESET}\n")
    ret = subprocess.call(cmd_list)
    if ret == 0:
        print(f"\n{C.GREEN}✔ Done.{C.RESET}")
    else:
        print(f"\n{C.RED}✘ apt exited with code {ret}.{C.RESET}")
    return ret

# ─── Main Flow ────────────────────────────────────────────────────
def run_apt_ai(natural_query, dry_run=False, api_key=None):
    """
    Full pipeline:
      1. Translate NL → apt command
      2. Simulate execution to detect conflicts
      3. If conflict: AI Root Cause Analysis
      4. Else: Fetch plain-English summary + Confirmation
      5. Execute & record undo entry
    """
    if api_key is None:
        api_key = load_api_key()

    print(f"{C.ORANGE}Translating:{C.RESET} {natural_query}")
    apt_command = nl_to_apt(api_key, natural_query)
    print(f"{C.CYAN}Command:{C.RESET}     {apt_command}")

    cmd_list = apt_command.split()
    
    # ── Simulation Phase ──
    print(f"{C.DIM}Simulating package changes...{C.RESET}")
    ret_sim, out_sim, err_sim = _simulate_apt(cmd_list)
    
    has_conflict = "unmet dependencies" in out_sim.lower() or "unmet dependencies" in err_sim.lower() or ret_sim != 0
    
    if has_conflict and any(verb in apt_command for verb in ['install', 'remove', 'upgrade']):
        print(f"\n{C.RED}{C.BOLD}Dependency Conflict Detected!{C.RESET}")
        print(f"{C.DIM}Gathering AI Root Cause Analysis...{C.RESET}\n")
        
        explanation = _get_conflict_explanation(api_key, out_sim + err_sim, apt_command)
        
        print(f"{'─'*52}")
        print(f"{C.YELLOW}{explanation}{C.RESET}")
        print(f"{'─'*52}\n")
        
        # Still allow the user to try running it if they want to override AI caution
        # (Though usually apt will just fail again)
        summary = "CONFLICT DETECTED. See AI Analysis above."
    else:
        # Normal flow
        summary = _ai_plain_english_summary(api_key, apt_command)

    action   = _detect_action(apt_command)
    packages = _extract_packages(apt_command)

    confirmed = _confirm_dialog(action or "run", packages, summary)
    if not confirmed:
        print("Cancelled.")
        return

    if dry_run:
        print(f"{C.YELLOW}[Dry-run] Would execute: {apt_command}{C.RESET}")
        return

    ret = _run_apt(cmd_list)

    # Record undo entry only for install / remove operations that succeeded
    if ret == 0 and action and packages:
        push_undo_event(action, packages)
        print(f"{C.DIM}(Undo recorded. Run with --undo to reverse.){C.RESET}")

# ─── CLI Entry Point ──────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Ubuntu AI APT Bridge — manage packages with natural language",
        epilog="Examples:\n"
               "  ubuntu-ai-apt 'install the latest rust compiler'\n"
               "  ubuntu-ai-apt 'remove snapd completely'\n"
               "  ubuntu-ai-apt --undo\n"
               "  ubuntu-ai-apt --history\n"
               "  sudo ubuntu-ai-apt --install-hook",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('query',    nargs='*', help="Natural language package request")
    parser.add_argument('--dry-run', action='store_true', help="Translate but do not execute")
    parser.add_argument('--undo',   action='store_true', help="Undo the last package action")
    parser.add_argument('--history', action='store_true', help="Show undo stack / recent changes")
    parser.add_argument('--install-hook', action='store_true', help="Install APT::Pre-Invoke logger hook (needs sudo)")
    args = parser.parse_args()

    if args.install_hook:
        install_apt_hook()
        return

    if args.undo:
        undo_last()
        return

    if args.history:
        log = load_undo_log()
        if not log:
            print("No package history recorded yet.")
        else:
            print(f"\n{C.BOLD}Recent Package Changes (newest last):{C.RESET}")
            for i, e in enumerate(log, 1):
                ts  = e['timestamp'][:19].replace('T', ' ')
                act = e['action'].upper()
                pkgs = ', '.join(e['packages'])
                print(f"  [{i}] {C.DIM}{ts}{C.RESET}  {C.CYAN}{act}{C.RESET}  {pkgs}")
        return

    if not args.query:
        parser.print_help()
        return

    query = ' '.join(args.query)
    run_apt_ai(query, dry_run=args.dry_run)

if __name__ == '__main__':
    main()
