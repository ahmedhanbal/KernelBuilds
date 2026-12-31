#!/usr/bin/python3
"""Let "Data Connection" in the Settings app choose the SIM for mobile data.

Settings lists every SIM with mobile data turned on, and gives the profile of
the chosen one a lower route metric. NetworkManager would then connect both,
but the modem only does data on one SIM at a time. So keep the other SIM idle
and tell oFono which one to use.

Settings needs one profile per SIM, bound to its card. Make those.
"""
import subprocess
import xml.etree.ElementTree as ElementTree

from gi.repository import Gio, GLib

NM = "org.freedesktop.NetworkManager"
OFONO = "org.ofono"
MODEMS = ("/ril_0", "/ril_1")
PREFERRED, OTHER = 1040, 1050  # The values Settings uses.
PROVIDERS = "/usr/share/mobile-broadband-provider-info/serviceproviders.xml"
USER_REQUESTED = "39"
bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
current = None  # The modem that was set up last.
pending = 0


def ofono(path, interface, method, args=None):
    reply = bus.call_sync(OFONO, path, interface, method, args, None, 0, 5000, None)
    return reply.unpack()


def nmcli(*args, timeout=45):
    result = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    return result.stdout.strip() if result.returncode == 0 else ""


def access_point(imsi):
    """APN, user and password of the network that issued the card."""
    try:
        providers = ElementTree.parse(PROVIDERS).getroot().iter("provider")
    except (OSError, ElementTree.ParseError):
        return "internet", "", ""
    for provider in providers:
        if not any(imsi.startswith((n.get("mcc") or "?") + (n.get("mnc") or "?"))
                   for n in provider.iter("network-id")):
            continue
        for apn in provider.iter("apn"):
            uses = [use.get("type") for use in apn.iter("usage")]
            if not uses or "internet" in uses:
                return (apn.get("value"), apn.findtext("username") or "",
                        apn.findtext("password") or "")
    return "internet", "", ""


def read_sims():
    """Modem path -> card number, IMSI and name."""
    sims = {}
    for path in MODEMS:
        try:
            card, = ofono(path, "org.ofono.SimManager", "GetProperties")
            ofono(path, "org.ofono.ConnectionManager", "GetProperties")
        except GLib.Error:
            continue
        if card.get("CardIdentifier") and card.get("SubscriberIdentity"):
            sims[path] = {
                "card": card["CardIdentifier"], "imsi": card["SubscriberIdentity"],
                "name": card.get("ServiceProviderName") or f"SIM {MODEMS.index(path) + 1}"}
    return sims


def read_profiles():
    """Card number -> (off, route metric, UUID) of its best profile."""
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
            entry = (auto != "yes", metric if metric > 0 else OTHER + 1, uuid)
            found[card] = min(found.get(card, entry), entry)
        elif auto == "yes":
            # Not bound to a card: it would start on either SIM.
            nmcli("connection", "modify", uuid, "connection.autoconnect", "no")
    return found


def add_profile(path, sim):
    apn, user, password = access_point(sim["imsi"])
    metric = str(PREFERRED if path == MODEMS[0] else OTHER)
    login = ["gsm.username", user, "gsm.password", password] if user else []
    nmcli("connection", "add", "type", "gsm", "ifname", "*", "con-name", f"{sim['name']} data",
          "gsm.apn", apn, *login, "gsm.sim-id", sim["card"], "connection.autoconnect", "yes",
          "ipv4.route-metric", metric, "ipv6.route-metric", metric)
    print("New profile for", path, "with", apn, flush=True)


def device(path):
    """State and reason numbers of a modem in NetworkManager."""
    values = nmcli("-g", "GENERAL.STATE,GENERAL.REASON", "device", "show", path).split("\n")
    return [value.split(" ")[0] for value in values] if len(values) == 2 else ["0", "0"]


def keep_idle(path, listed):
    """Stop data on a modem. Settings must not see that as turned off."""
    state, reason = device(path)
    nmcli("device", "set", path, "autoconnect", "no")
    if int(state) >= 40 or (listed and reason == USER_REQUESTED):
        nmcli("device", "set", path, "managed", "no")
        nmcli("device", "set", path, "managed", "yes", "autoconnect", "no")


def power(path, on):
    ofono(path, "org.ofono.ConnectionManager", "SetProperty",
          GLib.Variant("(sv)", ("Powered", GLib.Variant("b", on))))


def update():
    global current
    sims = read_sims()
    if not sims:
        return False
    complete = len(sims) == len(MODEMS)
    profiles = read_profiles()
    for path, sim in sims.items():
        if sim["card"] not in profiles:
            nmcli("device", "set", path, "autoconnect", "no")
            add_profile(path, sim)
            profiles = read_profiles()
    ready = {p: profiles[s["card"]] for p, s in sims.items() if s["card"] in profiles}
    if not ready:
        return False
    chosen = min(ready, key=lambda path: (ready[path][:2], path))
    for path in ready:
        if path != chosen:
            keep_idle(path, listed=not ready[path][0])
            power(path, False)
    if chosen == current:
        return complete

    print("Mobile data on", chosen, flush=True)
    ofono("/", "org.nemomobile.ofono.ModemManager", "SetDefaultDataSim",
          GLib.Variant("(s)", (sims[chosen]["imsi"],)))
    power(chosen, True)
    nmcli("device", "set", chosen, "autoconnect", "yes")
    current = chosen
    if not ready[chosen][0]:
        GLib.timeout_add_seconds(6, connect, chosen, ready[chosen][2])
    return complete


def connect(path, uuid):
    if path == current:
        nmcli("--wait", "35", "connection", "up", uuid, "ifname", path)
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


def device_changed(_bus, _sender, _path, _interface, _signal, args):
    state = args.unpack()[0]
    if state == 40:  # A connection starts. Is it on the right SIM?
        later(1)


bus.signal_subscribe(NM, NM + ".Settings.Connection", "Updated", None, None, 0,
                     lambda *_: later())
# NetworkManager also makes profiles of its own, not bound to a card.
bus.signal_subscribe(NM, NM + ".Settings", "NewConnection", None, None, 0,
                     lambda *_: later(1))
bus.signal_subscribe(NM, NM + ".Device", "StateChanged", None, None, 0, device_changed)
# NetworkManager gets new devices when either of these starts again.
for service in (OFONO, "org.freedesktop.ModemManager1"):
    Gio.bus_watch_name_on_connection(bus, service, 0, restarted, None)
later(1)
GLib.MainLoop().run()
