#!/usr/bin/python3
"""Choose the SIM that sends SMS."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

SETTING = "/var/lib/spes/sms-sim"


def load():
    try:
        with open(SETTING, encoding="ascii") as handle:
            return "2" if handle.read().strip() == "2" else "1"
    except OSError:
        return "1"


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="spes.SmsSim")

    def do_activate(self):
        if self.props.active_window:
            self.props.active_window.present()
            return
        group = Adw.PreferencesGroup(
            title="Send SMS with", description="Received messages arrive on both SIMs.")
        first, current = None, load()
        for sim in ("1", "2"):
            button = Gtk.CheckButton(valign=Gtk.Align.CENTER, active=sim == current)
            button.set_group(first)
            first = first or button
            button.connect("toggled", self.save, sim)
            row = Adw.ActionRow(title=f"SIM {sim}", activatable_widget=button)
            row.add_prefix(button)
            group.add(row)
        page = Adw.PreferencesPage()
        page.add(group)
        self.toasts = Adw.ToastOverlay(child=page)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(Adw.HeaderBar())
        Adw.ApplicationWindow(application=self, title="SMS SIM", content=view,
                              default_width=360, default_height=400).present()

    def save(self, button, sim):
        if not button.get_active():
            return
        try:
            with open(SETTING, "w", encoding="ascii") as handle:
                handle.write(sim + "\n")
        except OSError as error:
            self.toasts.add_toast(Adw.Toast(title=f"Not saved: {error.strerror}"))


App().run()
