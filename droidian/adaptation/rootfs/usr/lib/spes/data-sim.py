#!/usr/bin/python3
"""Let the SIM menu of the Settings app choose the SIM for mobile data.

The menu gives the connection profile of the chosen SIM a lower route metric
than the others. It needs one profile per SIM, bound to its card, so make
those. When the choice changes, tell oFono and NetworkManager about it.
"""
import subprocess

from gi.repository import Gio, GLib

OFONO = "org.ofono"
MODEMS = ("/ril_0", "/ril_1")
PREFERRED, OTHER = 1040, 1050
bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
current = None  # The modem that was set up last.
pending = 0


def ofono(path, interface, method, args=None):
    reply = bus.call_sync(OFONO, path, interface, method, args, None, 0, 5000, None)
    return reply.unpack()


def nmcli(*args, timeout=40):
    result = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    return result.stdout.strip() if result.returncode == 0 else ""


def read_sims():
    """Modem path -> card number, IMSI, name and access point."""
    sims = {}
    for path in MODEMS:
        try:
            card, = ofono(path, "org.ofono.SimManager", "GetProperties")
            contexts, = ofono(path, "org.ofono.ConnectionManager", "GetContexts")
        except GLib.Error:
            continue
        if not card.get("CardIdentifier") or not card.get("SubscriberIdentity"):
            continue
        apn = next((c["AccessPointName"] for _, c in contexts
                    if c.get("Type") == "internet" and c.get("AccessPointName")), "internet")
        sims[path] = {
            "card": card["CardIdentifier"], "imsi": card["SubscriberIdentity"], "apn": apn,
            "name": card.get("ServiceProviderName") or f"SIM {MODEMS.index(path) + 1}"}
    return sims


def read_profiles():
    """Card number -> list of (route metric, UUID)."""
    found = {}
    for line in nmcli("-t", "-f", "UUID,TYPE", "connection", "show").splitlines():
        uuid, kind = line.split(":")[:2]
        if kind != "gsm":
            continue
        values = nmcli("-g", "gsm.sim-id,ipv4.route-metric,connection.autoconnect",
                       "connection", "show", uuid).split("\n")
        if len(values) < 3:
            continue
        card, metric, auto = values[:3]
        if card:
            metric = int(metric)
            found.setdefault(card, []).append((metric if metric > 0 else OTHER + 1, uuid))
        elif auto == "yes":
            # Not bound to a card: it would start on either SIM.
            nmcli("connection", "modify", uuid, "connection.autoconnect", "no")
    return found


def power(path, on):
    ofono(path, "org.ofono.ConnectionManager", "SetProperty",
          GLib.Variant("(sv)", ("Powered", GLib.Variant("b", on))))


def update():
    global current
    sims = read_sims()
    if not sims:
        return False
    profiles = read_profiles()
    for path, sim in sims.items():
        if sim["card"] not in profiles:
            metric = str(PREFERRED if path == MODEMS[0] else OTHER)
            nmcli("connection", "add", "type", "gsm", "ifname", "*",
                  "con-name", f"{sim['name']} data", "gsm.apn", sim["apn"],
                  "gsm.sim-id", sim["card"], "connection.autoconnect", "no",
                  "ipv4.route-metric", metric, "ipv6.route-metric", metric)
            print("New profile for", path, flush=True)
            profiles = read_profiles()
    ready = [p for p in sims if sims[p]["card"] in profiles]
    if not ready:
        return False
    chosen = min(ready, key=lambda p: (min(profiles[sims[p]["card"]])[0], p))
    if chosen == current:
        return len(sims) == len(MODEMS)

    print("Mobile data on", chosen, flush=True)
    for path in ready:
        for _, uuid in profiles[sims[path]["card"]]:
            nmcli("connection", "modify", uuid, "connection.autoconnect",
                  "yes" if path == chosen else "no")
        if path != chosen:
            nmcli("device", "disconnect", path)
            power(path, False)
    ofono("/", "org.nemomobile.ofono.ModemManager", "SetDefaultDataSim",
          GLib.Variant("(s)", (sims[chosen]["imsi"],)))
    power(chosen, True)
    current = chosen
    GLib.timeout_add_seconds(6, connect, chosen, min(profiles[sims[chosen]["card"]])[1])
    return len(sims) == len(MODEMS)


def connect(path, uuid):
    if path == current:
        nmcli("--wait", "30", "connection", "up", uuid, "ifname", path)
    return False


def run():
    global pending
    pending = 0
    try:
        done = update()
    except (GLib.Error, subprocess.TimeoutExpired, ValueError) as error:
        print("Trying again:", error, flush=True)
        done = False
    if not done:
        later(10)
    return False


def later(seconds=2):
    global pending
    if not pending:
        pending = GLib.timeout_add_seconds(seconds, run)


def restarted(*_args):
    global current
    current = None
    later(5)


bus.signal_subscribe("org.freedesktop.NetworkManager",
                     "org.freedesktop.NetworkManager.Settings.Connection", "Updated",
                     None, None, 0, lambda *_: later())
Gio.bus_watch_name_on_connection(bus, OFONO, 0, restarted, None)
later(1)
GLib.MainLoop().run()
