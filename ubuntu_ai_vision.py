#!/usr/bin/env python3

import os
import sys
import json
import base64
import urllib.request
import urllib.error
import subprocess
import random
from urllib.parse import urlparse

import gi
gi.require_version('GLib', '2.0')
gi.require_version('Gio', '2.0')
from gi.repository import GLib, Gio

CONFIG_FILE = os.path.expanduser("~/.ubuntu_ai_config")

def load_api_key():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f).get('gemini_api_key', '')
        except:
            pass
    return ''

class VisionAssistant:
    def __init__(self):
        self.api_key = load_api_key()
        self.loop = GLib.MainLoop()
        self.screenshot_path = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def trigger_xdg_portal(self):
        """Asks the XDG Desktop Portal for an interactive screenshot."""
        print("[Vision] Invoking XDG Screenshot Portal...")
        # Unique token for the request
        token = f"uai_{random.randint(10000, 99999)}"
        # sender is usually like :1.42 -> replace . and : with _
        sender = self.bus.get_unique_name().replace('.', '_').replace(':', '')
        request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

        # Subscribe to the Response signal
        self.signal_id = self.bus.signal_subscribe(
            "org.freedesktop.portal.Desktop",
            "org.freedesktop.portal.Request",
            "Response",
            request_path,
            None,
            Gio.DBusSignalFlags.NONE,
            self.on_portal_response,
            None
        )

        # Build method call
        msg = Gio.DBusMessage.new_method_call(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot",
            "Screenshot"
        )
        
        # Args: parent_window (string), options (vardict)
        options = {
            "interactive": GLib.Variant("b", True),
            "handle_token": GLib.Variant("s", token)
        }
        msg.set_body(GLib.Variant("(sa{sv})", ("", options)))
        
        self.bus.send_message_with_reply(msg, Gio.DBusSendMessageFlags.NONE, -1, None, None, None)
        
        # Wait for user to take screenshot
        self.loop.run()

    def on_portal_response(self, connection, sender_name, object_path, interface_name, signal_name, parameters, user_data):
        self.bus.signal_unsubscribe(self.signal_id)
        
        params = parameters.unpack()
        response_code = params[0]
        results = params[1]
        
        if response_code == 0:
            uri = results.get('uri', '')
            if uri.startswith('file://'):
                self.screenshot_path = uri[7:]
                print(f"[Vision] Screenshot successfully captured to {self.screenshot_path}")
        else:
            print("[Vision] User cancelled screenshot or portal failed.")
            
        self.loop.quit()

    def process_tesseract_ocr(self):
        """Runs Tesseract OCR with language detection (OSD) and extracts bounded TSV."""
        if not self.screenshot_path or not os.path.exists(self.screenshot_path):
            return None, "No image to process."
            
        print("[Vision] Running Tesseract OCR on Image...")
        try:
            # 1. Detect language using OSD (Orientation and Script Detection)
            # tesseract img.png stdout --psm 0
            osd_out = subprocess.check_output(['tesseract', self.screenshot_path, 'stdout', '--psm', '0'], stderr=subprocess.DEVNULL).decode('utf-8')
            detected_script = "Latin"
            for line in osd_out.split('\n'):
                if "Script:" in line:
                    detected_script = line.split("Script:")[1].strip()
                    break
            
            # Map script to langs (Simplified, default eng)
            lang = 'eng'
            if detected_script == 'Han': lang = 'chi_sim+chi_tra' # Example multiple language pass
            print(f"[Vision] OSD Detected Script: {detected_script} -> Using Language Model: {lang}")
            
            # 2. Extract Data (TSV format) to get bounding boxes
            tsv_out = subprocess.check_output(['tesseract', self.screenshot_path, 'stdout', '-l', lang, 'tsv'], stderr=subprocess.DEVNULL).decode('utf-8')
            
            # Parse TSV
            lines = tsv_out.split('\n')
            extracted_text = []
            bboxes = [] # list of (left, top, width, height, word)
            
            if len(lines) > 1:
                header = lines[0].split('\t')
                for line in lines[1:]:
                    cols = line.split('\t')
                    if len(cols) == len(header):
                        conf = int(cols[10])
                        text = cols[11].strip()
                        if conf > 30 and text:
                            x, y, w, h = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
                            bboxes.append((x, y, w, h, text))
                            extracted_text.append(text)
                            
            full_text = " ".join(extracted_text)
            print(f"[Vision] OCR Extracted {len(extracted_text)} words.")
            
            # 3. Draw Bounding Boxes using ImageMagick (or fallback)
            annotated_path = self.screenshot_path.replace(".png", "_annotated.png")
            draw_cmds = []
            for (x, y, w, h, text) in bboxes:
                draw_cmds.append(f"rectangle {x},{y} {x+w},{y+h}")
                
            if draw_cmds:
                try:
                    # Batch the draw commands into a single ImageMagick CLI invocation
                    draw_str = " ".join(draw_cmds)
                    subprocess.check_call([
                        'convert', self.screenshot_path,
                        '-fill', 'none', '-stroke', 'red', '-strokewidth', '2',
                        '-draw', draw_str,
                        annotated_path
                    ], stderr=subprocess.DEVNULL)
                    print(f"[Vision] Created annotated boxed image: {annotated_path}")
                    self.screenshot_path = annotated_path # update reference to the boxed one
                except Exception as e:
                    print(f"[Vision] Warning: ImageMagick 'convert' not found or failed for bounding box draw. {e}")

            return bboxes, full_text
            
        except FileNotFoundError:
            return None, "Tesseract not installed. Install via 'sudo apt install tesseract-ocr imagemagick'."
        except Exception as e:
            return None, f"OCR Error: {e}"

    def ask_multimodal_gemini(self, ocr_text, prompt_custom=""):
        if not self.api_key:
            return "Please configure your Gemini API Key first."
            
        print("[Vision] Uploading Context and Bounded Image to Gemini 1.5 Flash...")
        
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.api_key}"
        
        # Load image payload into base64
        img_b64 = ""
        with open(self.screenshot_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode('utf-8')
            
        user_prompt = "What insights can you derive from this screenshot? Here is the Tesseract OCR data we already parsed: \n\n" + ocr_text
        if prompt_custom:
            user_prompt = prompt_custom + "\n\n(OCR Background Context Data): " + ocr_text
            
        # Optional Context Capture
        context_str = ""
        ctx_file = os.path.expanduser("~/.ubuntu_ai_active_context")
        if os.path.exists(ctx_file):
            try:
                with open(ctx_file, 'r') as f:
                    data = json.load(f)
                    context_str = f"The user is focused on the app: {data.get('app_name', '')} ({data.get('wm_class', '')}). "
            except: pass
            
        payload = {
            "systemInstruction": {"parts": [{"text": f"You are an Advanced Spatial AI Assistant. Analyze screenshots, UI states, and OCR text bounding geometry. {context_str}"}]},
            "contents": [{
                "role": "user",
                "parts": [
                    {"text": user_prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": img_b64
                        }
                    }
                ]
            }]
        }
        
        req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
        
        try:
            with urllib.request.urlopen(req) as response:
                result = json.loads(response.read())
                return result['candidates'][0]['content']['parts'][0]['text']
        except urllib.error.HTTPError as e:
            return f"API Error {e.code}: {e.reason}"
        except Exception as e:
            return f"Network Error: {str(e)}"

def main():
    if '-h' in sys.argv or '--help' in sys.argv:
        print("Usage: ubuntu_ai_vision.py [optional custom prompt]")
        sys.exit(0)
        
    custom_prompt = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else ""
    
    vis = VisionAssistant()
    vis.trigger_xdg_portal()
    
    if vis.screenshot_path:
        bboxes, ocr_text = vis.process_tesseract_ocr()
        if ocr_text and "Tesseract not installed" not in ocr_text:
            print("\n---------- OCR PARSED TEXT ----------")
            print(ocr_text[:500] + "..." if len(ocr_text) > 500 else ocr_text)
            print("-------------------------------------\n")
            
        response = vis.ask_multimodal_gemini(ocr_text or "No text detected", custom_prompt)
        print(f"\n\033[96m[AI Response]:\033[0m\n{response}\n")

if __name__ == "__main__":
    main()
