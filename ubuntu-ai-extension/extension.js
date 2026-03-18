import St from 'gi://St';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

export default class UbuntuAIExtension extends Extension {
    constructor(metadata) {
        super(metadata);
        this._indicator = null;
        this._settings = null;
        this._settingsSignalId = null;
    }

    enable() {
        console.debug(`[Ubuntu AI] Enabling extension: ${this.uuid}`);

        this._settings = this.getSettings('org.gnome.shell.extensions.ubuntu-ai');

        this._createIndicator();

        // Listen for setting changes
        this._settingsSignalId = this._settings.connect('changed::show-icon', () => {
            if (this._settings.get_boolean('show-icon')) {
                if (!this._indicator) this._createIndicator();
            } else {
                if (this._indicator) {
                    this._indicator.destroy();
                    this._indicator = null;
                }
            }
        });

        // App Context Capture
        this._focusSignalId = global.display.connect('notify::focus-window', this._onWindowFocusChanged.bind(this));
    }

    disable() {
        console.debug(`[Ubuntu AI] Disabling extension: ${this.uuid}`);
        
        if (this._focusSignalId) {
            global.display.disconnect(this._focusSignalId);
            this._focusSignalId = null;
        }

        if (this._daemonProcess) {
            this._daemonProcess.force_exit();
            this._daemonProcess = null;
        }
        
        if (this._settingsSignalId) {
            this._settings.disconnect(this._settingsSignalId);
            this._settingsSignalId = null;
        }
        this._settings = null;

        if (this._indicator) {
            this._indicator.destroy();
            this._indicator = null;
        }
    }

    _onWindowFocusChanged() {
        const window = global.display.focus_window;
        if (!window) return;

        const tracker = Shell.WindowTracker.get_default();
        const app = tracker.get_window_app(window);
        
        const context = {
            title: window.get_title() || '',
            wm_class: window.get_wm_class() || '',
            app_name: app ? (app.get_name() || '') : '',
            app_description: app ? (app.get_description() || '') : ''
        };

        const path = GLib.get_home_dir() + '/.ubuntu_ai_active_context';
        try {
            const file = Gio.File.new_for_path(path);
            const contents = new TextEncoder().encode(JSON.stringify(context));
            file.replace_contents_bytes_async(
                new GLib.Bytes(contents),
                null,
                false,
                Gio.FileCreateFlags.REPLACE_DESTINATION,
                null,
                null
            );
        } catch (e) {
            console.error(`[Ubuntu AI] Error saving context: ${e}`);
        }
    }

    _createIndicator() {
        if (!this._settings.get_boolean('show-icon')) return;

        // Construct standard GNOME PanelMenu Button
        this._indicator = new PanelMenu.Button(0.0, 'Ubuntu AI', false);
        
        // Use a generic system AI/chat icon
        const icon = new St.Icon({
            icon_name: 'dialog-information-symbolic',
            style_class: 'system-status-icon',
        });
        this._indicator.add_child(icon);

        // Daemon Launch
        const toggleDaemonItem = new PopupMenu.PopupMenuItem('Start Notification AI Daemon');
        this._daemonProcess = null;

        toggleDaemonItem.connect('activate', () => {
            if (this._daemonProcess) {
                // Kill daemon if running
                this._daemonProcess.force_exit();
                this._daemonProcess = null;
                toggleDaemonItem.label.text = 'Start Notification AI Daemon';
                Main.notify('Ubuntu AI', 'Notification Digest Daemon Stopped.');
            } else {
                // Launch Python daemon in background
                try {
                    const daemonPath = GLib.get_home_dir() + '/ubuntu_ai_assistant/ubuntu_ai_daemon.py';
                    this._daemonProcess = new Gio.Subprocess({
                        argv: ['python3', daemonPath],
                        flags: Gio.SubprocessFlags.NONE
                    });
                    this._daemonProcess.init(null);
                    toggleDaemonItem.label.text = 'Stop AI Daemon';
                    Main.notify('Ubuntu AI', 'Daemon Started! AI will summarize desktop notifications.');
                } catch (e) {
                    console.error(`[Ubuntu AI] Failed to start daemon: ${e.message}`);
                    Main.notifyError('Ubuntu AI', 'Failed to start the DBus daemon.');
                }
            }
        });
        this._indicator.menu.addMenuItem(toggleDaemonItem);

        // Spacer
        this._indicator.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Open Terminal Mode
        const openTerminalItem = new PopupMenu.PopupMenuItem('Launch Interactive CLI');
        openTerminalItem.connect('activate', () => {
            try {
                // Using standard gnome-terminal execution
                const process = new Gio.Subprocess({
                    argv: ['gnome-terminal', '--', 'bash', '-c', 'cd ~/ubuntu_ai_assistant && ./ubuntu_ai.py; exec bash'],
                    flags: Gio.SubprocessFlags.NONE
                });
                process.init(null);
            } catch (e) {
                console.error(`[Ubuntu AI] Error launching terminal: ${e.message}`);
            }
        });
        this._indicator.menu.addMenuItem(openTerminalItem);
        
        // Open GTK GUI
        const openGuiItem = new PopupMenu.PopupMenuItem('Open Desktop App');
        openGuiItem.connect('activate', () => {
             try {
                 const guiPath = GLib.get_home_dir() + '/ubuntu_ai_assistant/ubuntu_ai_gui.py';
                 const process = new Gio.Subprocess({
                     argv: ['python3', guiPath],
                     flags: Gio.SubprocessFlags.NONE
                 });
                 process.init(null);
             } catch (e) {
                 console.error(`[Ubuntu AI] Error launching GUI: ${e.message}`);
             }
        });
        this._indicator.menu.addMenuItem(openGuiItem);
        
        // Open Vision/Screenshot
        const openVisionItem = new PopupMenu.PopupMenuItem('Take Vision AI Screenshot');
        openVisionItem.connect('activate', () => {
             try {
                 Main.notify('Ubuntu AI', 'Select an area to capture... AI will parse text and graphics.');
                 const process = new Gio.Subprocess({
                     argv: ['gnome-terminal', '--', 'bash', '-c', 'cd ~/ubuntu_ai_assistant && ./ubuntu_ai_vision.py; exec bash'],
                     flags: Gio.SubprocessFlags.NONE
                 });
                 process.init(null);
             } catch (e) {
                 console.error(`[Ubuntu AI] Error launching Vision tool: ${e.message}`);
             }
        });
        this._indicator.menu.addMenuItem(openVisionItem);

        // AI Package Manager
        const openAptItem = new PopupMenu.PopupMenuItem('Open AI Package Manager');
        openAptItem.connect('activate', () => {
             try {
                 const process = new Gio.Subprocess({
                     argv: ['gnome-terminal', '--', 'bash', '-c', 'cd ~/ubuntu_ai_assistant && python3 ./ubuntu_ai_apt.py; echo "Type your request (e.g. install vlc):"; read query; python3 ./ubuntu_ai_apt.py "$query"; exec bash'],
                     flags: Gio.SubprocessFlags.NONE
                 });
                 process.init(null);
             } catch (e) {
                 console.error(`[Ubuntu AI] Error launching APT tool: ${e.message}`);
             }
        });
        this._indicator.menu.addMenuItem(openAptItem);

        // Install APT Hook (Sudo required)
        const installHookItem = new PopupMenu.PopupMenuItem('Setup APT Monitoring Hook');
        installHookItem.connect('activate', () => {
             try {
                 const process = new Gio.Subprocess({
                     argv: ['gnome-terminal', '--', 'bash', '-c', 'cd ~/ubuntu_ai_assistant && python3 ./ubuntu_ai_apt.py --install-hook; exec bash'],
                     flags: Gio.SubprocessFlags.NONE
                 });
                 process.init(null);
             } catch (set_e) {
                 console.error(`[Ubuntu AI] Error installing APT hook: ${set_e.message}`);
             }
        });
        this._indicator.menu.addMenuItem(installHookItem);

        // Workflow Recommendations
        const openProfilerItem = new PopupMenu.PopupMenuItem('Analyze Workflow Profiler');
        openProfilerItem.connect('activate', () => {
             try {
                 Main.notify('Ubuntu AI', 'Analyzing your apps and history for custom recommendations...');
                 const process = new Gio.Subprocess({
                     argv: ['gnome-terminal', '--', 'bash', '-c', 'cd ~/ubuntu_ai_assistant && ./ubuntu_ai_profiler.py; exec bash'],
                     flags: Gio.SubprocessFlags.NONE
                 });
                 process.init(null);
             } catch (e) {
                 console.error(`[Ubuntu AI] Error launching Profiler tool: ${e.message}`);
             }
        });
        this._indicator.menu.addMenuItem(openProfilerItem);

        // Spacer
        this._indicator.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Open Preferences
        const settingsItem = new PopupMenu.PopupMenuItem('Settings');
        settingsItem.connect('activate', () => {
            this.openPreferences();
        });
        this._indicator.menu.addMenuItem(settingsItem);

        // Mount the Indicator right side, alongside regular system icons
        Main.panel.addToStatusArea(this.uuid, this._indicator, 0, 'right');
    }
}
