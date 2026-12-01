"""Notificações do sistema transitórias (só Linux), direto em org.freedesktop.Notifications.

O Gio.Notification não tem como pedir isso, e a notificação fica guardada na lista do
GNOME/KDE. Com o hint "transient" o servidor mostra só o pop-up e descarta a notificação
quando ele some, sem ir para a lista.
"""

from gi.repository import Gio, GLib

from . import APP_ID, APP_NAME, log

logger = log.get(__name__)

BUS_NAME = "org.freedesktop.Notifications"
OBJECT_PATH = "/org/freedesktop/Notifications"
IFACE = "org.freedesktop.Notifications"


class DesktopNotifier:
    def __init__(self, app):
        self.app = app
        self.bus = None
        self._actions = {}  # id do servidor -> (ação, alvo)
        self._keys = {}  # chave (ex.: "background") -> id do servidor, para substituir
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as e:
            logger.warning("Sem D-Bus de sessão para notificações: %s", e.message)
            return
        for signal, handler in (("ActionInvoked", self._on_action), ("NotificationClosed", self._on_closed)):
            self.bus.signal_subscribe(BUS_NAME, IFACE, signal, OBJECT_PATH, None,
                                      Gio.DBusSignalFlags.NONE, handler)

    def send(self, text, button=None, action=None, target=None, key=None):
        """Mostra um pop-up transitório. Se o servidor de notificações falhar, cai no
        Gio.Notification para o aviso não se perder."""
        if self.bus is None:
            self._fallback(text, button, action, target, key)
            return
        actions = ["default", button, "botao", button] if button and action else []
        hints = {
            "transient": GLib.Variant("b", True),
            "desktop-entry": GLib.Variant("s", self.app.get_application_id() or APP_ID),
        }
        params = GLib.Variant("(susssasa{sv}i)", (
            APP_NAME, self._keys.get(key, 0), APP_ID, APP_NAME, text, actions, hints, -1,
        ))

        def done(bus, res):
            try:
                (notification_id,) = bus.call_finish(res).unpack()
            except GLib.Error as e:
                logger.warning("Falha ao enviar notificação transitória: %s", e.message)
                self._fallback(text, button, action, target, key)
                return
            logger.debug("Notificação transitória %d enviada", notification_id)
            if key:
                self._keys[key] = notification_id
            if actions:
                self._actions[notification_id] = (action, target)

        self.bus.call(BUS_NAME, OBJECT_PATH, IFACE, "Notify", params, GLib.VariantType("(u)"),
                      Gio.DBusCallFlags.NONE, -1, None, done)

    def _fallback(self, text, button, action, target, key):
        notification = Gio.Notification.new(APP_NAME)
        notification.set_body(text)
        if button and action:
            notification.add_button_with_target(button, action, target)
            notification.set_default_action_and_target(action, target)
        self.app.send_notification(key, notification)

    def _on_action(self, _bus, _sender, _path, _iface, _signal, params):
        notification_id, _key = params.unpack()
        pending = self._actions.get(notification_id)
        if pending is None:
            return
        action, target = pending
        logger.debug("Ação da notificação %d: %s", notification_id, action)
        self.app.activate_action(action.removeprefix("app."), target)

    def _on_closed(self, _bus, _sender, _path, _iface, _signal, params):
        notification_id, _reason = params.unpack()
        self._actions.pop(notification_id, None)
        for key, value in list(self._keys.items()):
            if value == notification_id:
                del self._keys[key]
