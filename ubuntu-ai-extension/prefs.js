import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk';
import Gio from 'gi://Gio';
import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class UbuntuAIPrefs extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        // Set the window to an AdwPreferencesWindow explicitly
        window.set_default_size(500, 400);

        // Create a new preferences page
        const page = new Adw.PreferencesPage();
        window.add(page);

        // Create a group
        const group = new Adw.PreferencesGroup({
            title: 'General Settings',
            description: 'Configure the Ubuntu AI Assistant natively in GNOME.',
        });
        page.add(group);

        // Bind the exact Settings object
        const settings = this.getSettings('org.gnome.shell.extensions.ubuntu-ai');

        // Create a row for the API Key
        const apiRow = new Adw.ActionRow({
            title: 'Gemini API Key',
            subtitle: 'Securely binds your Google Gemini key.',
        });

        const apiEntry = new Gtk.PasswordEntry();
        settings.bind('api-key', apiEntry, 'text', Gio.SettingsBindFlags.DEFAULT);
        
        // Add entry to row as a suffix widget
        apiRow.add_suffix(apiEntry);
        apiRow.activatable_widget = apiEntry;
        group.add(apiRow);

        // Add a Switch row for Icon visibility
        const iconRow = new Adw.ActionRow({
            title: 'Show Top Panel Icon',
            subtitle: 'Toggle visibility of the Ubuntu AI logo in your GNOME shell bar.',
        });

        const iconSwitch = new Gtk.Switch({
            valign: Gtk.Align.CENTER,
            active: settings.get_boolean('show-icon')
        });
        
        settings.bind('show-icon', iconSwitch, 'active', Gio.SettingsBindFlags.DEFAULT);

        iconRow.add_suffix(iconSwitch);
        iconRow.activatable_widget = iconSwitch;
        group.add(iconRow);
    }
}
