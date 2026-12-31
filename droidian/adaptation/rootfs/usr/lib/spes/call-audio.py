#!/usr/bin/python3
"""Tell the audio driver about phone calls.

The modem reports calls to it through an AIDL service that the
audiosystem-passthrough of Droidian does not know. Without that the driver
never connects the voice of the modem, and calls are silent. Follow the calls
in oFono instead and pass the same message on through PulseAudio.
"""
import os

from gi.repository import Gio, GLib

OFONO = "org.ofono"
VOICE = {"/ril_0": 0x11C05000, "/ril_1": 0x11DC5000}  # Voice session of each SIM.
INACTIVE, ACTIVE, HOLD = 1, 2, 3
# Dialing too, for the ringing tone of the network.
STATES = {"active": ACTIVE, "dialing": ACTIVE, "alerting": ACTIVE, "held": HOLD}
PULSE = f"unix:path=/run/user/{os.getuid()}/pulse/dbus-socket"
system = Gio.bus_get_sync(Gio.BusType.SYSTEM)
calls = {}
sent = {modem: INACTIVE for modem in VOICE}


def send(modem, state, tries=5):
    """Pass a call state to the audio driver."""
    if sent[modem] != state:
        return False  # Something newer came up.
    text = f"vsid={VOICE[modem]};call_state={state}"
    try:
        pulse = Gio.DBusConnection.new_for_address_sync(
            PULSE, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT, None, None)
        pulse.call_sync(None, "/org/sailfishos/audiosystempassthrough",
                        "org.SailfishOS.AudioSystemPassthrough", "set_parameters",
                        GLib.Variant("(s)", (text,)), None, 0, 3000, None)
        pulse.close_sync(None)
        print(modem, "call state", state, flush=True)
    except GLib.Error as error:
        print("Not sent:", error.message, flush=True)
        if tries:
            GLib.timeout_add(400, send, modem, state, tries - 1)
    return False


def update():
    for modem in VOICE:
        states = [STATES.get(state, INACTIVE) for path, state in calls.items()
                  if path.startswith(modem + "/")]
        state = ACTIVE if ACTIVE in states else HOLD if HOLD in states else INACTIVE
        if state != sent[modem]:
            sent[modem] = state
            send(modem, state)


def on_signal(_bus, _sender, path, _interface, signal, args):
    values = args.unpack()
    if signal == "CallAdded":
        calls[values[0]] = values[1].get("State", "")
    elif signal == "CallRemoved":
        calls.pop(values[0], None)
    elif signal == "PropertyChanged" and values[0] == "State":
        calls[path] = values[1]
        if values[1] == "disconnected":
            calls.pop(path)
    else:
        return
    update()


def on_ofono_gone(*_args):
    calls.clear()
    update()


for interface in ("org.ofono.VoiceCallManager", "org.ofono.VoiceCall"):
    system.signal_subscribe(OFONO, interface, None, None, None, 0, on_signal)
Gio.bus_watch_name_on_connection(system, OFONO, 0, None, on_ofono_gone)
GLib.MainLoop().run()
