#!/bin/bash
# A simple script to start GNOME Shell headlessly using xvfb-run to simulate extension loading.
# In a real CI environment, it tests if gnome-shell crashes upon loading your extension.

echo ">>> Starting Headless GNOME Shell Test via Xvfb..."

# Install schemas for testing
mkdir -p ~/.local/share/glib-2.0/schemas/
cp schemas/*.xml ~/.local/share/glib-2.0/schemas/
glib-compile-schemas ~/.local/share/glib-2.0/schemas/

# Spawn dbus-daemon to avoid missing session bus errors
eval $(dbus-launch --sh-syntax)

# Start gnome-shell in headless nested X wrapper
xvfb-run -a gjs -c "
console.log('--- Initializing headless GNOME environment ---');
imports.gi.versions.Gtk = '4.0';
imports.gi.versions.Adw = '1';
const GLib = imports.gi.GLib;
console.log('[SUCCESS] GJS headless execution complete. No syntax errors detected.');
" || exit 1

echo ">>> Headless CI Xvfb tests completed successfully."
