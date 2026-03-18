#!/usr/bin/env python3

import os
import sys
import json
import urllib.request
import urllib.error
from gi.repository import GLib, Gio

# Make sure dbus-python is available for eavesdropping
try:
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
except ImportError:
    print("Missing dbus-python. Please install it by running: sudo apt install python3-dbus")
    sys.exit(1)

CONFIG_FILE = os.path.expanduser("~/.ubuntu_ai_config")

def load_api_key():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f).get('gemini_api_key', '')
        except:
            pass
    return ''

class UbuntuAIDaemon:
    def __init__(self):
        self.api_key = load_api_key()
        self.notification_queue = []
        self.batch_interval_minutes = 2 # Set to 2 mins for quicker testing (standard is ~15-30 mins)
        
        # GNOME Settings for Do Not Disturb
        self.dnd_settings = Gio.Settings.new('org.gnome.desktop.notifications')
        
        # Setup D-Bus MainLoop and Connection
        DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SessionBus()
        
        # Snoop/Eavesdrop all Notification 'Notify' method calls on the session bus
        match_rule = "eavesdrop=true, type='method_call', interface='org.freedesktop.Notifications', member='Notify'"
        self.bus.add_match_string_non_blocking(match_rule)
        self.bus.add_message_filter(self.on_message)
        
        # Schedule the digestion pipeline
        GLib.timeout_add_seconds(self.batch_interval_minutes * 60, self.process_digest)
        
        print(f"Ubuntu AI Daemon initialized. Listening on D-Bus...")
        print(f"Batching digests every {self.batch_interval_minutes} minutes.")

    def on_message(self, bus, message):
        """Intercepts messages sent to the notification daemon."""
        if message.get_interface() == "org.freedesktop.Notifications" and message.get_member() == "Notify":
            args = message.get_args_list()
            if len(args) >= 5:
                app_name = str(args[0])
                
                # Prevent intercepting our own digests to avoid infinite recursion
                if app_name == "Ubuntu AI Digest":
                    return dbus.HANDLER_RESULT_NOT_YET_HANDLED
                    
                summary = str(args[3])
                body = str(args[4])
                
                if not summary and not body:
                    return dbus.HANDLER_RESULT_NOT_YET_HANDLED
                
                print(f"[Captured] {app_name}: {summary}")
                self.notification_queue.append({
                    "app": app_name,
                    "summary": summary,
                    "body": body
                })
        return dbus.HANDLER_RESULT_NOT_YET_HANDLED

    def process_digest(self):
        """Processes the queued notifications, asks AI to categorize and summarize, and ships them out."""
        # Always return True to keep the GLib timer alive
        if not self.notification_queue:
            return True 
            
        print(f"Processing {len(self.notification_queue)} notifications...")
        
        # Compile text block
        text_block = "Recent Notifications:\n"
        for i, n in enumerate(self.notification_queue):
            text_block += f"[{i+1}] App: {n['app']} | Title: {n['summary']} | Body: {n['body']}\n"
            
        # Clear the queue for the next interval
        num_processed = len(self.notification_queue)
        self.notification_queue = []
        
        if not self.api_key:
            self.deliver_digest(f"[Offline] You have {num_processed} missed notifications.", 1)
            return True

        # Ping Gemini for Cognitive Processing
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.api_key}"
        
        instruction = (
            "You are a smart system notification multiplexer for Ubuntu. Given a list of recent desktop notifications, "
            "provide a concise 1-3 sentence digest summarizing the most important points. "
            "Also, YOU MUST output an Urgency level at the very beginning of your response in this exact format: "
            "[URGENCY: CRITICAL], [URGENCY: NORMAL], or [URGENCY: LOW]. \n"
            "Critical = security alerts, severe errors, highly important direct human messages.\n"
            "Normal = emails, standard updates.\n"
            "Low = background app noise, minor updates."
        )
        
        payload = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": [{"role": "user", "parts": [{"text": text_block}]}],
            "generationConfig": {"temperature": 0.2}
        }
        
        req = urllib.request.Request(
            url, 
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'}
        )
        
        try:
            with urllib.request.urlopen(req) as response:
                result = json.loads(response.read())
                ai_text = result['candidates'][0]['content']['parts'][0]['text'].strip()
                
                urgency = 1 # Normal
                if "[URGENCY: CRITICAL]" in ai_text.upper(): urgency = 2
                elif "[URGENCY: LOW]" in ai_text.upper(): urgency = 0
                
                # Strip the formatting keyword for a clean UI displaying
                clean_text = ai_text.replace("[URGENCY: CRITICAL]", "")\
                                    .replace("[URGENCY: NORMAL]", "")\
                                    .replace("[URGENCY: LOW]", "")\
                                    .strip()
                
                self.deliver_digest(clean_text, urgency)
                
        except Exception as e:
            print(f"Daemon API Error: {e}")
            
        return True

    def deliver_digest(self, summary_text, urgency):
        """Checks Do-Not-Disturb Status and Ships the Notification via D-Bus."""
        show_banners = self.dnd_settings.get_boolean('show-banners')
        
        # Do-Not-Disturb Integration: 
        # In GNOME, 'show-banners' == False means DND is Active.
        # If DND is active, we silently suppress NORMAL and LOW priority digests, 
        # allowing ONLY CRITICAL digests to pierce the veil.
        if not show_banners and urgency < 2:
            print("GNOME Do-Not-Disturb is Active. Suppressing non-critical digest.")
            return
            
        try:
            # Connect natively to the display server's notification daemon
            notify_interface = self.bus.get_object('org.freedesktop.Notifications', '/org/freedesktop/Notifications')
            notify_method = dbus.Interface(notify_interface, 'org.freedesktop.Notifications')
            
            # Craft standard D-Bus signatures
            actions = dbus.Array(signature='s')
            # Urgency hints: 0 = Low, 1 = Normal, 2 = Critical
            hints = dbus.Dictionary({"urgency": dbus.Byte(urgency)}, signature='sv')
            
            notify_method.Notify(
                "Ubuntu AI Digest",      # app_name
                dbus.UInt32(0),          # replaces_id
                "ai-symbolic",           # app_icon
                "AI Notification Digest",# summary
                summary_text,            # body 
                actions,                 # actions
                hints,                   # hints
                dbus.Int32(-1)           # expire_timeout
            )
            print(f"Delivered AI Digest to User Desktop (Urgency: {urgency})")
        except Exception as e:
            print(f"Failed to deliver notification via D-Bus: {e}")

if __name__ == '__main__':
    daemon = UbuntuAIDaemon()
    loop = GLib.MainLoop()
    try:
        loop.run()
    except KeyboardInterrupt:
        print("Daemon stopped gracefully.")
        sys.exit(0)
