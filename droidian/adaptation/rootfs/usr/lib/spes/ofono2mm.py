#!/usr/bin/python3
"""Start ofono2mm, but send SMS through the SIM chosen in the SMS SIM app.

Messages always gives its SMS to the first modem. ofono2mm passes them on to
oFono, so pick the modem there. Everything else stays as it is.
"""
import runpy
import sys

FOLDER = "/usr/lib/ofono2mm"
SETTING = "/var/lib/spes/sms-sim"
MANAGER = "org.ofono.MessageManager"
sys.path.insert(0, FOLDER)


def chosen_modem():
    try:
        with open(SETTING, encoding="ascii") as handle:
            return {"1": "/ril_0", "2": "/ril_1"}.get(handle.read().strip())
    except (OSError, UnicodeDecodeError):
        return None


class Sender:
    """The message manager of one modem, with a choice of SIM for sending."""

    def __init__(self, messaging, manager):
        self._messaging = messaging
        self._manager = manager

    def __getattr__(self, name):
        return getattr(self._manager, name)

    async def call_send_message(self, number, text):
        modem = chosen_modem()
        if modem and modem != self._messaging.modem_name:
            try:
                other = self._messaging.ofono_client["ofono_modem"][modem][MANAGER]
                path = await other.call_send_message(number, text)
                print("SMS sent through", modem, flush=True)
                return path
            except Exception as error:  # No second SIM, or no signal on it.
                print("Not sent through", modem, repr(error), flush=True)
                raise
        return await self._manager.call_send_message(number, text)


class Interfaces:
    """The interfaces of a modem, with Sender in place of its manager."""

    def __init__(self, messaging, interfaces):
        self._messaging = messaging
        self._interfaces = interfaces

    def __contains__(self, name):
        return name in self._interfaces

    def __getattr__(self, name):
        return getattr(self._interfaces, name)

    def __getitem__(self, name):
        interface = self._interfaces[name]
        return Sender(self._messaging, interface) if name == MANAGER else interface


def patch():
    from ofono2mm.mm_modem_messaging import MMModemMessagingInterface as Messaging
    original = Messaging.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.ofono_interfaces = Interfaces(self, self.ofono_interfaces)

    Messaging.__init__ = init


try:
    patch()
except Exception as error:  # Calls and data matter more than this.
    print("No choice of SIM for SMS:", repr(error), flush=True)
runpy.run_path(FOLDER + "/main.py", run_name="__main__")
