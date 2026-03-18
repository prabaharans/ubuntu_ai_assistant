#!/usr/bin/env python3

import sys
import os
import json
import threading
import urllib.request
import urllib.error
import re

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, GLib, Gio, GObject, Pango, Gdk

# ─── Accessibility Manager ────────────────────────────────────────
class A11yManager:
    """Observes GNOME system settings and exposes helpers for:
       - color-scheme (dark / light)
       - high-contrast mode
       - text-scaling-factor
    """
    def __init__(self, app):
        self.app = app
        self._iface_settings = Gio.Settings.new('org.gnome.desktop.interface')
        self._a11y_settings  = Gio.Settings.new('org.gnome.desktop.a11y.interface')

        # Live-watch for changes
        self._iface_settings.connect('changed::color-scheme',       self._on_color_scheme_changed)
        self._iface_settings.connect('changed::text-scaling-factor', self._on_font_scale_changed)
        self._a11y_settings.connect ('changed::high-contrast',       self._on_high_contrast_changed)

        # Apply initial state
        self._apply_color_scheme()
        self._apply_font_scale()
        self._apply_high_contrast()

    # ── Color Scheme ──────────────────────────────────────────────
    def _on_color_scheme_changed(self, settings, key):
        self._apply_color_scheme()

    def _apply_color_scheme(self):
        style_mgr = Adw.StyleManager.get_default()
        scheme_str = self._iface_settings.get_string('color-scheme')
        # 'prefer-dark'  → FORCE_DARK
        # 'prefer-light' → FORCE_LIGHT
        # 'default'      → DEFAULT  (follows system)
        mapping = {
            'prefer-dark':  Adw.ColorScheme.FORCE_DARK,
            'prefer-light': Adw.ColorScheme.FORCE_LIGHT,
            'default':      Adw.ColorScheme.DEFAULT,
        }
        style_mgr.set_color_scheme(mapping.get(scheme_str, Adw.ColorScheme.DEFAULT))

    # ── High-Contrast ─────────────────────────────────────────────
    def _on_high_contrast_changed(self, settings, key):
        self._apply_high_contrast()

    def _apply_high_contrast(self):
        hc = self._a11y_settings.get_boolean('high-contrast')
        style_mgr = Adw.StyleManager.get_default()
        if hc:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)  # HC is always light
        # When HC changes, Adwaita internally enables the HighContrast theme
        # We additionally toggle a CSS class on every top-level window
        for win in Gtk.Window.list_toplevels():
            if hc:
                win.add_css_class('high-contrast-override')
            else:
                win.remove_css_class('high-contrast-override')

    # ── Font Scale ────────────────────────────────────────────────
    def _on_font_scale_changed(self, settings, key):
        self._apply_font_scale()

    def _apply_font_scale(self):
        scale = self._iface_settings.get_double('text-scaling-factor')
        # GTK4 honours the scale automatically via the X resource / Wayland seat, but we
        # also store it so MessageRow can pass it to Pango for explicit sizing.
        self.text_scale = scale

    # ── Public helper ─────────────────────────────────────────────
    @property
    def is_dark(self):
        return Adw.StyleManager.get_default().get_dark()

    @property
    def is_high_contrast(self):
        return self._a11y_settings.get_boolean('high-contrast')

    @property
    def text_scale(self):
        return self._iface_settings.get_double('text-scaling-factor')

# ─── Configuration ───────────────────────────────────────────────
CONFIG_FILE = os.path.expanduser("~/.ubuntu_ai_config")

def load_api_key():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f).get('gemini_api_key', '')
        except:
            pass
    return ''

# ─── Models ──────────────────────────────────────────────────────
class ChatMessage(GObject.Object):
    __gtype_name__ = 'ChatMessage'
    
    role = GObject.Property(type=str)
    content = GObject.Property(type=str)
    
    def __init__(self, role, content):
        super().__init__()
        self.role = role
        self.content = content

# ─── Markdown Utilities ──────────────────────────────────────────
def markdown_to_pango(text):
    text = GLib.markup_escape_text(text)
    # Bold
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    # Italic
    text = re.sub(r'\*(.+?)\*', r'<i>\1</i>', text)
    # Inline code
    text = re.sub(r'`([^`]+)`', r'<tt>\1</tt>', text)
    # Simple list formatting (replace bullets with dash for simplicity)
    text = re.sub(r'^\s*[\*\-]\s+(.+)', r'• \1', text, flags=re.MULTILINE)
    return text

def parse_markdown_blocks(text):
    blocks = []
    # Split text into code blocks and normal text
    parts = re.split(r'```(\w*)\n(.*?)```', text, flags=re.DOTALL)
    
    blocks.append({'type': 'text', 'content': parts[0].strip()})
    for i in range(1, len(parts), 3):
        lang = parts[i]
        code = parts[i+1]
        text_after = parts[i+2]
        
        blocks.append({'type': 'code', 'language': lang or 'bash', 'content': code.strip()})
        blocks.append({'type': 'text', 'content': text_after.strip()})
        
    return [b for b in blocks if b['content']]

# ─── UI Components ───────────────────────────────────────────────
class MessageRow(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.add_css_class("message-row")
        self.set_margin_top(12)
        self.set_margin_bottom(12)
        self.set_margin_start(16)
        self.set_margin_end(16)

    def bind(self, message):
        # Clear existing children
        while child := self.get_first_child():
            self.remove(child)
            
        is_user = message.role == 'user'
        
        # Header
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.set_margin_bottom(4)
        
        avatar = Gtk.Image(icon_name="user-info-symbolic" if is_user else "applications-system-symbolic")
        avatar.add_css_class("avatar")
        # AT-SPI2: announce avatar role
        avatar.update_property(
            [Gtk.AccessibleProperty.LABEL],
            ["User avatar" if is_user else "Ubuntu AI avatar"]
        )

        name_lbl = Gtk.Label(label="You" if is_user else "Ubuntu AI", xalign=0)
        name_lbl.add_css_class("heading")
        name_lbl.add_css_class("accent" if not is_user else "dim-label")
        
        header.append(avatar)
        header.append(name_lbl)
        self.append(header)
        
        # Content Bubble
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bubble.add_css_class("bubble")
        bubble.add_css_class("user-bubble" if is_user else "ai-bubble")
        
        blocks = parse_markdown_blocks(message.content)
        for block in blocks:
            if block['type'] == 'text':
                lbl = Gtk.Label(xalign=0, wrap=True, selectable=True)
                lbl.set_markup(markdown_to_pango(block['content']))
                bubble.append(lbl)
            elif block['type'] == 'code':
                # Code block container
                code_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                code_box.add_css_class("code-block")
                
                # Header with copy button
                c_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
                c_header.add_css_class("code-header")
                lang_lbl = Gtk.Label(label=block['language'], xalign=0)
                lang_lbl.add_css_class("dim-label")
                lang_lbl.set_hexpand(True)
                
                # Copy button
                copy_btn = Gtk.Button(icon_name="edit-copy-symbolic")
                copy_btn.set_valign(Gtk.Align.CENTER)
                copy_btn.add_css_class("flat")
                copy_btn.add_css_class("circular")
                copy_btn.set_tooltip_text("Copy code to clipboard")
                # AT-SPI2 label for the copy button
                copy_btn.update_property(
                    [Gtk.AccessibleProperty.LABEL],
                    [f"Copy {block['language']} code block"]
                )
                
                def on_copy_clicked(btn, content=block['content']):
                    cb = btn.get_clipboard()
                    cb.set(content)
                    btn.set_icon_name("object-select-symbolic")
                    GLib.timeout_add(2000, lambda: btn.set_icon_name("edit-copy-symbolic") or GLib.SOURCE_REMOVE)

                copy_btn.connect("clicked", on_copy_clicked)
                
                c_header.append(lang_lbl)
                c_header.append(copy_btn)
                code_box.append(c_header)
                
                # Code content
                code_lbl = Gtk.Label(label=block['content'], xalign=0, wrap=True, selectable=True)
                code_lbl.add_css_class("code-content")
                # basic highlight: we rely on monospace CSS
                code_box.append(code_lbl)
                
                bubble.append(code_box)
                
        self.append(bubble)

class UbuntuAIApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id='org.ubuntu.AI')
        self.history = []
        self.api_key = load_api_key()
        self.a11y = None   # set in do_startup after GLib is ready

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.a11y = A11yManager(self)
        self.setup_css()

    def do_activate(self):
        win = self.props.active_window
        if not win:
            win = Adw.ApplicationWindow(application=self)
            win.set_title("Ubuntu AI")
            win.set_default_size(900, 600)
            
            # Use AdwNavigationSplitView
            split_view = Adw.NavigationSplitView()
            win.set_content(split_view)
            
            # --- Sidebar (Chat History / Topics) ---
            sidebar_page = Adw.NavigationPage.new(self.create_sidebar(), "Chats")
            sidebar_page.set_title("Conversations")
            split_view.set_sidebar(sidebar_page)
            
            # --- Content (Chat View) ---
            content_page = Adw.NavigationPage.new(self.create_chat_view(), "Chat")
            content_page.set_title("Ubuntu AI Assistant")
            split_view.set_content(content_page)

        win.present()

    def create_sidebar(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar_view.add_top_bar(header)
        
        listbox = Gtk.ListBox()
        listbox.add_css_class("navigation-sidebar")
        # AT-SPI2: announce the sidebar's purpose
        listbox.update_property(
            [Gtk.AccessibleProperty.LABEL],
            ["Conversation list"]
        )
        
        row = Adw.ActionRow(title="Current Session", icon_name="chat-bubbles-symbolic")
        listbox.append(row)
        
        # Preferences button
        prefs_btn = Gtk.Button(icon_name="emblem-system-symbolic")
        prefs_btn.set_tooltip_text("Open Preferences")
        prefs_btn.update_property(
            [Gtk.AccessibleProperty.LABEL],
            ["Open Preferences"]
        )
        prefs_btn.connect("clicked", self.on_preferences_clicked)
        header.pack_start(prefs_btn)

        toolbar_view.set_content(listbox)
        box.append(toolbar_view)
        return box

    def create_chat_view(self):
        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar_view.add_top_bar(header)

        # GtkListView + Factory for fast, massive message rendering
        self.list_store = Gio.ListStore(item_type=ChatMessage)
        self.selection_model = Gtk.NoSelection(model=self.list_store)
        
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.on_factory_setup)
        factory.connect("bind", self.on_factory_bind)
        
        self.list_view = Gtk.ListView(model=self.selection_model, factory=factory)
        self.list_view.set_valign(Gtk.Align.END)
        
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_child(self.list_view)
        scrolled_window.set_vexpand(True)
        # Auto-scroll adjustment
        self.vadj = scrolled_window.get_vadjustment()
        self.vadj.connect("changed", lambda adj: adj.set_value(adj.get_upper() - adj.get_page_size()))

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        main_box.append(scrolled_window)

        # Input Area
        entry_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        entry_box.set_margin_top(12)
        entry_box.set_margin_bottom(12)
        entry_box.set_margin_start(16)
        entry_box.set_margin_end(16)
        entry_box.add_css_class("input-area")
        
        self.entry = Gtk.Entry(placeholder_text="Ask Ubuntu AI...", hexpand=True)
        self.entry.connect("activate", self.on_send_activated)
        # AT-SPI2: give the entry a meaningful label
        self.entry.update_property(
            [Gtk.AccessibleProperty.LABEL],
            ["Message input. Type your question and press Enter or the Send button."]
        )
        
        self.send_btn = Gtk.Button(icon_name="send-symbolic")
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.add_css_class("circular")
        self.send_btn.set_tooltip_text("Send message")
        self.send_btn.update_property(
            [Gtk.AccessibleProperty.LABEL],
            ["Send message"]
        )
        self.send_btn.connect("clicked", self.on_send_activated)

        entry_box.append(self.entry)
        entry_box.append(self.send_btn)
        
        main_box.append(entry_box)
        toolbar_view.set_content(main_box)
        
        # Give initial greeting
        self.add_message("assistant", "Hello! I am Ubuntu AI, fully natively integrated inside GNOME. How can I help you optimize your system today?")
        
        return toolbar_view

    def on_factory_setup(self, factory, list_item):
        row = MessageRow()
        list_item.set_child(row)

    def on_factory_bind(self, factory, list_item):
        row = list_item.get_child()
        message = list_item.get_item()
        row.bind(message)
        
    def add_message(self, role, content):
        msg = ChatMessage(role, content)
        self.list_store.append(msg)
        return msg

    def on_send_activated(self, widget):
        prompt = self.entry.get_text().strip()
        if not prompt: return
        
        self.entry.set_text("")
        self.entry.set_sensitive(False)
        self.send_btn.set_sensitive(False)
        
        self.add_message("user", prompt)
        self.history.append({"role": "user", "parts": [{"text": prompt}]})
        
        # Create an empty message to stream into
        self.current_ai_msg = self.add_message("assistant", "")
        
        # Map to GtkListView index
        self.current_msg_idx = self.list_store.get_n_items() - 1

        # Run stream thread
        threading.Thread(target=self.stream_gemini_api, args=(prompt,), daemon=True).start()

    def read_active_context(self):
        ctx_file = os.path.expanduser("~/.ubuntu_ai_active_context")
        if os.path.exists(ctx_file):
            try:
                with open(ctx_file, 'r') as f:
                    data = json.load(f)
                app_name = data.get('app_name', '')
                wm_class = data.get('wm_class', '').lower()
                title = data.get('title', '')
                
                mode = "General Assistant"
                if any(k in wm_class for k in ['code', 'terminal', 'pty', 'alacritty', 'kitty', 'konsole']):
                    mode = "Coding & Development Mode"
                elif any(k in wm_class for k in ['browser', 'firefox', 'chrome', 'edge', 'chromium']):
                    mode = "Web Research Mode"
                elif any(k in wm_class for k in ['writer', 'gedit', 'word', 'obsidian', 'nano']):
                    mode = "Writing Mode"
                    
                return f"\n[Active Screen Context: User is primarily focusing on {app_name} '{title}'. Adopt Mode: {mode}.]"
            except Exception:
                pass
        return ""

    def stream_gemini_api(self, prompt):
        if not self.api_key:
            GLib.idle_add(self.on_stream_chunk, "[Offline Mode] Please enter a Gemini API key in preferences to use the GNOME Chat interface limitlessly.")
            GLib.idle_add(self.on_stream_complete)
            return

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:streamGenerateContent?alt=sse&key={self.api_key}"
        
        import platform
        sys_context = f"[System: OS={platform.system()}, Release={platform.release()}]{self.read_active_context()}"
        
        payload = {
            "systemInstruction": {"parts": [{"text": "You are Ubuntu AI, a helpful Linux Assistant inside a GNOME GTK App. Format code clearly. " + sys_context}]},
            "contents": self.history,
            "generationConfig": {"temperature": 0.3}
        }
        
        req = urllib.request.Request(
            url, 
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'}
        )
        
        try:
            with urllib.request.urlopen(req) as response:
                while True:
                    line = response.readline()
                    if not line:
                        break
                    line = line.decode('utf-8').strip()
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data_json = json.loads(data_str)
                            chunk_text = data_json['candidates'][0]['content']['parts'][0]['text']
                            GLib.idle_add(self.on_stream_chunk, chunk_text)
                        except (json.JSONDecodeError, KeyError):
                            continue
        except urllib.error.HTTPError as e:
            msg = f"\n\n**API Error:** {e.code} - {e.reason}"
            GLib.idle_add(self.on_stream_chunk, msg)
        except Exception as e:
            GLib.idle_add(self.on_stream_chunk, f"\n\n**Error:** {str(e)}")
            
        GLib.idle_add(self.on_stream_complete)

    def on_stream_chunk(self, chunk):
        # Accumulate content streaming via GLib idle_add thread safety
        new_content = self.current_ai_msg.content + chunk
        self.current_ai_msg.content = new_content
        
        # We must trigger GtkListView to re-render the row by notifying the model
        # For simplicity, we can replace the item in the ListStore
        self.list_store.splice(self.current_msg_idx, 1, [self.current_ai_msg])
        return GLib.SOURCE_REMOVE

    def on_stream_complete(self):
        self.history.append({"role": "model", "parts": [{"text": self.current_ai_msg.content}]})
        self.entry.set_sensitive(True)
        self.send_btn.set_sensitive(True)
        self.entry.grab_focus()
        return GLib.SOURCE_REMOVE

    def on_preferences_clicked(self, btn):
        prefs = Adw.PreferencesWindow()
        prefs.set_transient_for(self.props.active_window)
        
        page = Adw.PreferencesPage(
            title="Settings",
            icon_name="emblem-system-symbolic"
        )
        
        # ── AI Group ──────────────────────────────────────────────
        ai_group = Adw.PreferencesGroup(title="Gemini AI", description="Configure the AI backend")
        
        api_row = Adw.ActionRow(title="API Key", subtitle="Required for AI capabilities")
        entry = Gtk.PasswordEntry()
        entry.set_text(self.api_key)
        entry.set_tooltip_text("Enter your Gemini API key")
        entry.update_property([Gtk.AccessibleProperty.LABEL], ["Gemini API Key input"])
        entry.connect("changed", lambda e: self.save_key(e.get_text()))
        api_row.add_suffix(entry)
        api_row.set_activatable_widget(entry)
        ai_group.add(api_row)
        page.add(ai_group)
        
        # ── Accessibility Group ───────────────────────────────────
        a11y_group = Adw.PreferencesGroup(
            title="Accessibility",
            description="Visual settings — changes take effect immediately"
        )
        
        # Color scheme row
        scheme_row = Adw.ActionRow(
            title="Color Scheme",
            subtitle="Override GNOME color-scheme preference"
        )
        scheme_combo = Gtk.DropDown.new_from_strings(["System Default", "Force Light", "Force Dark"])
        scheme_combo.set_valign(Gtk.Align.CENTER)
        scheme_combo.update_property([Gtk.AccessibleProperty.LABEL], ["Color scheme selector"])
        
        current = Adw.StyleManager.get_default().get_color_scheme()
        mapping = {
            Adw.ColorScheme.DEFAULT:     0,
            Adw.ColorScheme.FORCE_LIGHT: 1,
            Adw.ColorScheme.FORCE_DARK:  2,
        }
        scheme_combo.set_selected(mapping.get(current, 0))
        
        def on_scheme_selected(dd, _pspec):
            choices = [Adw.ColorScheme.DEFAULT, Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK]
            Adw.StyleManager.get_default().set_color_scheme(choices[dd.get_selected()])
        scheme_combo.connect('notify::selected', on_scheme_selected)
        scheme_row.add_suffix(scheme_combo)
        a11y_group.add(scheme_row)
        
        # High contrast row
        hc_row = Adw.ActionRow(
            title="High Contrast",
            subtitle="Increases color contrast for better readability"
        )
        hc_switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        hc_switch.set_active(self.a11y.is_high_contrast if self.a11y else False)
        hc_switch.update_property([Gtk.AccessibleProperty.LABEL], ["Toggle high contrast mode"])
        
        def on_hc_toggled(sw, _state):
            if sw.get_active():
                Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
                for win in Gtk.Window.list_toplevels():
                    win.add_css_class('high-contrast-override')
            else:
                Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
                for win in Gtk.Window.list_toplevels():
                    win.remove_css_class('high-contrast-override')
        hc_switch.connect('state-set', on_hc_toggled)
        hc_row.add_suffix(hc_switch)
        hc_row.set_activatable_widget(hc_switch)
        a11y_group.add(hc_row)
        page.add(a11y_group)
        
        prefs.add(page)
        prefs.present()
        
    def save_key(self, text):
        self.api_key = text
        try:
            config = {}
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
            config['gemini_api_key'] = text
            with open(CONFIG_FILE, 'w') as f:
                json.dump(config, f)
        except:
            pass

    def setup_css(self):
        css = """
        /* ── Base bubbles ───────────────────────────────── */
        .message-row { }
        .bubble {
            border-radius: 12px;
            padding: 12px;
        }
        .user-bubble {
            background-color: alpha(@theme_selected_bg_color, 0.1);
            border: 1px solid alpha(@theme_selected_bg_color, 0.2);
            margin-left: 24px;
        }
        .ai-bubble {
            background-color: @card_bg_color;
            border: 1px solid @borders;
            margin-right: 24px;
        }

        /* ── Code Blocks ────────────────────────────────── */
        .code-block {
            background-color: @window_bg_color;
            border-radius: 8px;
            border: 1px solid @borders;
            margin-top: 8px;
            margin-bottom: 8px;
        }
        .code-header {
            background-color: alpha(@borders, 0.3);
            padding: 4px 8px;
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
            border-bottom: 1px solid @borders;
        }
        .code-content {
            font-family: monospace;
            padding: 8px;
            color: @success_color;
        }

        /* ── High Contrast Override ─────────────────────── */
        .high-contrast-override .bubble,
        .high-contrast-override .code-block {
            border-width: 2px;
            border-style: solid;
        }
        .high-contrast-override .user-bubble {
            background-color: @theme_selected_bg_color;
            color: @theme_selected_fg_color;
            border-color: @theme_fg_color;
        }
        .high-contrast-override .ai-bubble {
            background-color: @window_bg_color;
            color: @window_fg_color;
            border-color: @theme_fg_color;
        }
        .high-contrast-override .code-content {
            color: @window_fg_color;
            font-weight: bold;
        }
        .high-contrast-override .code-header {
            background-color: @theme_bg_color;
            border-bottom-color: @theme_fg_color;
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_string(css)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

if __name__ == '__main__':
    app = UbuntuAIApp()
    sys.exit(app.run(sys.argv))
