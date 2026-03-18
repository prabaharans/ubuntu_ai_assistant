#!/usr/bin/env python3

import os
import sys
import json
import urllib.request
import urllib.error
import subprocess
import argparse

# Config path
CONFIG_FILE = os.path.expanduser("~/.ubuntu_ai_config")

# Colors for terminal styling
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    ORANGE = '\033[38;5;208m'
    CYAN = '\033[96m'

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f)

def setup_api_key():
    print(f"{Colors.ORANGE}{Colors.BOLD}Ubuntu AI Assistant Configuration{Colors.ENDC}")
    print("Welcome! To enable full AI functionality, please enter your Google Gemini API Key.")
    print("You can get a free key at: https://aistudio.google.com/app/apikey")
    api_key = input(f"\n{Colors.OKGREEN}API Key (leave blank to use offline mode):{Colors.ENDC} ").strip()
    
    config = load_config()
    if api_key:
        config['gemini_api_key'] = api_key
        save_config(config)
        print(f"{Colors.OKBLUE}\u2714 API Key saved successfully to {CONFIG_FILE}!{Colors.ENDC}")
    else:
        if 'gemini_api_key' in config:
            del config['gemini_api_key']
            save_config(config)
            print(f"{Colors.WARNING}API Key removed. Switched to Offline Mock Mode.{Colors.ENDC}")
        else:
            print(f"{Colors.WARNING}No API key entered. Operating in Offline Mock Mode.{Colors.ENDC}")

def get_active_app_context():
    context_file = os.path.expanduser("~/.ubuntu_ai_active_context")
    if os.path.exists(context_file):
        try:
            with open(context_file, 'r') as f:
                data = json.load(f)
            app_name = data.get('app_name', '')
            desc = data.get('app_description', '')
            title = data.get('title', '')
            wm_class = data.get('wm_class', '').lower()
            
            mode = "General Assistant"
            # Per-app AI mode logic
            if any(k in wm_class for k in ['code', 'terminal', 'pty', 'alacritty', 'kitty', 'konsole']):
                mode = "Coding & Development Mode - output well-formatted code blocks."
            elif any(k in wm_class for k in ['firefox', 'chrome', 'browser', 'edge']):
                mode = "Web Browsing Research Mode - optimize for summarizing sites."
            elif any(k in wm_class for k in ['writer', 'word', 'obsidian', 'gedit', 'nano', 'vim', 'emacs']):
                mode = "Writing & Documentation Mode - optimize for prose formatting."
                
            return f"\n[Active Focus: User is viewing '{app_name}' ({title}). App description: {desc}. Adopt Mode: {mode}]"
        except Exception:
            pass
    return ""

def get_system_context():
    try:
        uname = subprocess.check_output(['uname', '-a'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
        lsb = subprocess.check_output(['lsb_release', '-d'], stderr=subprocess.DEVNULL).decode('utf-8').split(':')[1].strip()
        whoami = subprocess.check_output(['whoami'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
        return f"[System Context: OS={lsb}, Kernel={uname}, User={whoami}]{get_active_app_context()}"
    except Exception:
        return f"[System Context: Ubuntu Linux]{get_active_app_context()}"

def get_offline_response(prompt):
    """Provides basic built-in responses when no API key is present."""
    query = prompt.lower()
    
    # 1. System Health
    if 'health' in query or 'resource' in query or 'top' in query or 'cpu' in query or 'ram' in query or 'memory' in query:
        try:
            free_mem = subprocess.check_output(['free', '-h'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
            uptime = subprocess.check_output(['uptime', '-p'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
            return f"**System Health & Resources:**\n\nUptime: {uptime}\n\nMemory Usage:\n```bash\n{free_mem}\n```\n\nTip: Run `htop` or `top` in your terminal for real-time monitoring."
        except Exception:
            return "To check system health, run `top` or `free -h` in your terminal."
            
    # 2. Network Status
    if 'network' in query or 'ip address' in query or 'ip ' in query:
        try:
            ip = subprocess.check_output(['ip', '-br', 'a'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
            return f"**Network Interfaces & IP Addresses:**\n```bash\n{ip}\n```"
        except Exception:
            return "Command to check IP address:\n```bash\nip a\n```"
            
    # 3. System Logs / Errors
    if 'log' in query or 'error' in query or 'journal' in query:
        try:
            logs = subprocess.check_output(['journalctl', '-p', '3', '-xb', '-n', '5'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
            if not logs:
                logs = "No critical errors found in recent logs."
            return f"**Recent System Errors (journalctl):**\n```bash\n{logs}\n```"
        except Exception:
            return "To check recent system errors, run:\n```bash\njournalctl -p 3 -xb\n```"
            
    # 4. Updates / Upgrades
    if 'update' in query or 'upgrade' in query:
        try:
            # Let's just suggest the command since apt update requires sudo and can be slow
            return "To update Ubuntu and check for upgradeable packages, run:\n```bash\nsudo apt update && sudo apt upgrade -y\n```\nTo list packages that can be upgraded right now:\n```bash\napt list --upgradable\n```"
        except Exception:
            pass

    # 5. Disk Space
    if 'disk' in query or 'space' in query:
        try:
            df = subprocess.check_output(['df', '-h', '-t', 'ext4', '-t', 'btrfs', '-t', 'vfat'], stderr=subprocess.DEVNULL).decode('utf-8').strip()
            return f"**Disk Usage (Physical Drives):**\n```bash\n{df}\n```"
        except Exception:
            return "Command to check disk usage:\n```bash\ndf -h\n```"

    # 6. Time and Date
    if 'time' in query or 'date' in query:
        import datetime
        return f"Current system time: **{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}**"
        
    # 7. System Info
    if 'system info' in query or 'kernel' in query or 'whoami' in query or 'os info' in query:
        return f"**System Context:**\n```bash\n{get_system_context()}\n```\nFor more details, try `neofetch` or `cat /etc/os-release`."

    # 8. Firewall
    if 'firewall' in query or 'ufw' in query:
        return "**Firewall (UFW) Management:**\nCheck status: `sudo ufw status`\nEnable: `sudo ufw enable`\nAllow port (e.g. 22): `sudo ufw allow 22`"
        
    # 9. Clear cache / clean system
    if 'clean' in query or 'clear cache' in query or 'free space' in query:
        return "**Free up Space (Apt Cleanup):**\nRun this to clean apt cache and remove unused packages:\n```bash\nsudo apt autoremove -y && sudo apt clean\n```"

    # Default offline mode fallback
    return ("I am currently operating in **offline built-in mode**. Please run `ubuntu_ai.py --setup` "
            "and configure a valid **Gemini API Key** to enable full conversational AI features.\n\n"
            "**Available Built-in Commands:**\n"
            "- `health` (CPU/RAM)\n"
            "- `network` (IP addresses)\n"
            "- `logs` (Recent system errors)\n"
            "- `disk space` (Storage usage)\n"
            "- `system info` (OS version & Kernel)\n"
            "- `clean` (Free up disk space)\n"
            "- `update` (System upgrades)")

def format_output(text):
    """Adds minimal ANSI formatting for terminal readability."""
    # Bold the **text**
    import re
    text = re.sub(r'\*\*(.+?)\*\*', f"{Colors.BOLD}\\1{Colors.ENDC}", text)
    
    # Highlight ```bash code blocks
    text = re.sub(r'```(bash|sh|shell)?\n', f"\n{Colors.CYAN}", text)
    text = text.replace("```", f"{Colors.ENDC}\n")
    
    # Highlight inline `code`
    text = re.sub(r'`([^`]+)`', f"{Colors.WARNING}\\1{Colors.ENDC}", text)
    return text

def ask_gemini(api_key, prompt, history=None):
    if history is None:
        history = []

    if not api_key:
        return get_offline_response(prompt), history
        
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
    
    system_instruction = (
        "You are Ubuntu AI, a deeply integrated command-line AI assistant for Ubuntu Linux. "
        "Keep your answers extremely concise, practical, and optimized for the terminal. "
        "Always provide exact commands when asked how to do something. "
        "Format bash commands in markdown like ```bash ... ```. "
        "You do not need to say 'Hello' or use conversational filler. Provide the answer immediately. "
        f"{get_system_context()}"
    )
    
    contents = history.copy()
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    
    payload = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3}
    }
    
    headers = {"Content-Type": "application/json"}
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers=headers)
    
    try:
        response = urllib.request.urlopen(req)
        result = json.loads(response.read())
        try:
            text_resp = result['candidates'][0]['content']['parts'][0]['text']
            contents.append({"role": "model", "parts": [{"text": text_resp}]})
            return text_resp, contents
        except KeyError:
            return "Error parsing response from Gemini API.", history
    except urllib.error.HTTPError as e:
        error_msg = f"{Colors.FAIL}HTTP Error 400:{Colors.ENDC} Invalid request. This might happen if your API key is invalid." if e.code == 400 else f"{Colors.FAIL}HTTP Error {e.code}:{Colors.ENDC} {e.reason}"
        return error_msg, history
    except Exception as e:
        return f"{Colors.FAIL}An error occurred:{Colors.ENDC} {str(e)}", history

def extract_and_run_commands(text):
    import re
    commands = re.findall(r'```(?:bash|sh|shell)?\n(.*?)\n```', text, re.DOTALL)
    if not commands:
        return
    
    valid_cmds = [cmd.strip() for cmd in commands if cmd.strip()]
    if not valid_cmds:
        return
        
    print(f"{Colors.WARNING}Actionable commands detected.{Colors.ENDC}")
    for idx, cmd in enumerate(valid_cmds, 1):
        print(f"[{idx}] {Colors.CYAN}{cmd}{Colors.ENDC}")
    
    try:
        # Note: reading from stdin might be consumed if piped. Skip if not interactive.
        if not sys.stdin.isatty():
            print(f"{Colors.WARNING}(Skipping execution prompt because input is piped. Run manually.){Colors.ENDC}")
            return

        print()
        choice = input(f"{Colors.OKGREEN}Run/Save command?{Colors.ENDC} (Enter number, 'a' for all, 's' to save script, 'n' to skip) [n]: ").strip().lower()
        if choice == 'n' or not choice:
            return
            
        if choice == 's' or choice == 'save':
            filename = input(f"Enter filename to save script {Colors.CYAN}[script.sh]{Colors.ENDC}: ").strip()
            if not filename:
                filename = 'script.sh'
            with open(filename, 'w') as f:
                f.write("#!/bin/bash\n\n")
                for c in valid_cmds:
                    f.write(c + "\n")
            os.chmod(filename, 0o755)
            print(f"{Colors.OKBLUE}Saved commands to {filename} and made it executable!{Colors.ENDC}")
            return

        cmds_to_run = []
        if choice in ['a', 'all']:
            cmds_to_run = valid_cmds
        elif choice.isdigit() and 1 <= int(choice) <= len(valid_cmds):
            cmds_to_run = [valid_cmds[int(choice)-1]]
            
        dangerous_kws = ['rm -rf', 'rm -f', 'mkfs', 'dd ', '> /dev/null', ':(){ :|:& };:']
        for cmd in cmds_to_run:
            if any(kw in cmd for kw in dangerous_kws):
                print(f"\n{Colors.FAIL}{Colors.BOLD}WARNING:{Colors.ENDC} This command looks potentially destructive.")
                sure = input(f"Are you absolutely sure you want to run: {Colors.CYAN}{cmd}{Colors.ENDC}? (y/N): ").strip().lower()
                if sure != 'y':
                    print("Skipping.")
                    continue
            print(f"\n{Colors.ORANGE}Executing:{Colors.ENDC} {cmd}")
            os.system(cmd)
            print("-" * 40)
    except KeyboardInterrupt:
        print(f"\n{Colors.WARNING}Command execution cancelled.{Colors.ENDC}")
    except Exception as e:
        print(f"{Colors.FAIL}Error executing command: {e}{Colors.ENDC}")

def run_interactive_mode(api_key):
    print(f"{Colors.ORANGE}{Colors.BOLD}╭──────────────────────────────────────────────╮{Colors.ENDC}")
    print(f"{Colors.ORANGE}{Colors.BOLD}│            Ubuntu AI CLI Assistant           │{Colors.ENDC}")
    print(f"{Colors.ORANGE}{Colors.BOLD}╰──────────────────────────────────────────────╯{Colors.ENDC}")
    
    status = f"{Colors.OKBLUE}Online (Gemini){Colors.ENDC}" if api_key else f"{Colors.WARNING}Offline (Built-in){Colors.ENDC}"
    print(f"Status: {status}")
    print(f"Type {Colors.CYAN}'exit'{Colors.ENDC} to quit, {Colors.CYAN}'clear'{Colors.ENDC} to clear screen, {Colors.CYAN}'setup'{Colors.ENDC} to change API key.\n")
    
    chat_history = []
    while True:
        try:
            prompt = input(f"{Colors.OKGREEN}ubuntu-ai>{Colors.ENDC} ").strip()
            
            if prompt.lower() in ['exit', 'quit']:
                print(f"{Colors.OKBLUE}Goodbye!{Colors.ENDC}")
                break
            if prompt.lower() == 'clear':
                os.system('clear')
                chat_history = []  # Clear history on clear
                continue
            if prompt.lower() == 'setup':
                setup_api_key()
                config = load_config()
                api_key = config.get('gemini_api_key')
                continue
            if not prompt:
                continue
            
            # Print a thinking indicator (cleared later)
            sys.stdout.write(f"{Colors.ORANGE}Thinking...{Colors.ENDC}")
            sys.stdout.flush()
            
            response, chat_history = ask_gemini(api_key, prompt, chat_history)
            
            # Clear "Thinking..." line
            sys.stdout.write('\r\033[K')
            
            print(format_output(response) + "\n")
            
            extract_and_run_commands(response)
            
        except KeyboardInterrupt:
            print(f"\n{Colors.OKBLUE}Goodbye!{Colors.ENDC}")
            break
        except EOFError:
            print(f"\n{Colors.OKBLUE}Goodbye!{Colors.ENDC}")
            break

def main():
    parser = argparse.ArgumentParser(description="Ubuntu AI Assistant CLI")
    parser.add_argument('query', nargs='*', help="The question or command you want to ask Ubuntu AI")
    parser.add_argument('--setup', action='store_true', help="Set up your API key")
    parser.add_argument('--chat', action='store_true', help="Start interactive chat mode (default without queries)")
    parser.add_argument('-f', '--file', type=str, help="Read a file and append its contents to the prompt")
    
    args = parser.parse_args()
    
    if args.setup:
        setup_api_key()
        return

    config = load_config()
    api_key = config.get('gemini_api_key')
    
    has_piped_data = not sys.stdin.isatty()
    
    if args.query or has_piped_data or args.file:
        query_parts = args.query if args.query else []
        query = " ".join(query_parts)
        
        if args.file:
            try:
                with open(args.file, 'r') as f:
                    file_content = f.read()
                query += f"\n\n[File Contents of {args.file}]:\n{file_content}"
            except Exception as e:
                print(f"{Colors.FAIL}Error reading file {args.file}: {e}{Colors.ENDC}")
                return

        if has_piped_data:
            piped_input = sys.stdin.read().strip()
            if piped_input:
                query = f"{query}\n\n[Piped Input Context]:\n{piped_input}".strip()
                
        # Print a thinking indicator safely
        if sys.stdout.isatty():
            sys.stdout.write(f"{Colors.ORANGE}Thinking...{Colors.ENDC}")
            sys.stdout.flush()
        
        response, _ = ask_gemini(api_key, query)
        
        if sys.stdout.isatty():
            sys.stdout.write('\r\033[K')
            
        print(format_output(response))
        extract_and_run_commands(response)
    else:
        # Default behavior: run interactive if no args
        run_interactive_mode(api_key)

if __name__ == "__main__":
    main()
