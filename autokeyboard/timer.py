"""Own one countdown per desktop session and display it in a private Dunst instance."""

import math
from pathlib import Path
import os
import signal
import subprocess
import sys
import time

from gi.repository import Gio, GLib


NOTIFICATIONS = 'org.freedesktop.Notifications'
NOTIFICATION_PATH = '/org/freedesktop/Notifications'
STATUS_TIMEOUT_MS = 3000


class TimerPopup:
    def __init__(self, on_closed, on_disconnect):
        self.id = 0
        config = Path(__file__).with_name('timer-dunstrc')
        # Keep layout, timeouts, and notification replacement local to the timer.
        self.process = subprocess.Popen(
            ['dbus-run-session', '--', 'sh', '-c',
             'printf "%s\\n" "$DBUS_SESSION_BUS_ADDRESS"; exec dunst --config "$1"',
             'timer-osd', str(config)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            with self.process.stdout as output:
                address = output.readline().strip()
            self.connection = Gio.DBusConnection.new_for_address_sync(
                address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
            self.connection.set_exit_on_close(False)

            for _ in range(100):
                (ready,) = self.call('org.freedesktop.DBus', '/org/freedesktop/DBus',
                                     'org.freedesktop.DBus', 'NameHasOwner', '(s)', (NOTIFICATIONS,))
                if ready:
                    break
                if self.process.poll() is not None:
                    raise RuntimeError('Dunst exited during startup')
                time.sleep(0.02)
            else:
                raise RuntimeError('Dunst did not start')

            self.connection.connect('closed', on_disconnect)
            self.connection.signal_subscribe(
                NOTIFICATIONS, NOTIFICATIONS, 'NotificationClosed', NOTIFICATION_PATH,
                None, Gio.DBusSignalFlags.NONE, on_closed)
        except (OSError, GLib.Error, RuntimeError):
            self.stop()
            raise

    def call(self, name, path, interface, method, signature, values):
        return self.connection.call_sync(
            name, path, interface, method, GLib.Variant(signature, values), None,
            Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()

    def visible(self):
        (displayed,) = self.call(NOTIFICATIONS, NOTIFICATION_PATH,
                                 'org.freedesktop.DBus.Properties', 'Get', '(ss)',
                                 ('org.dunstproject.cmd0', 'displayedLength'))
        return displayed > 0

    def show(self, title, body, timeout_ms):
        hints = {'transient': GLib.Variant('b', True)}
        (self.id,) = self.call(NOTIFICATIONS, NOTIFICATION_PATH, NOTIFICATIONS,
                               'Notify', '(susssasa{sv}i)',
                               ('timer', self.id, '', title, body, [], hints, timeout_ms))

    def stop(self):
        if self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            self.process.wait()


class Timer(Gio.Application):
    def __init__(self):
        super().__init__(application_id='org.nharrington.dotfiles.Timer',
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.popup = None
        self.deadline = None
        self.alarm = 0

    def do_startup(self):
        Gio.Application.do_startup(self)
        for signum in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signum, self.quit)

    def do_command_line(self, command):
        duration = int(command.get_arguments()[1])
        try:
            if self.popup is None:
                self.popup = TimerPopup(self.popup_closed, lambda *_: self.quit())
                self.hold()

            if self.deadline is None or self.popup.visible():
                if self.alarm:
                    GLib.source_remove(self.alarm)
                self.deadline = time.monotonic() + duration
                self.alarm = GLib.timeout_add(duration * 1000, self.expire)

            remaining = math.ceil(self.deadline - time.monotonic())
            if remaining > 0:
                minutes, seconds = divmod(remaining, 60)
                self.popup.show(f'{minutes}:{seconds:02d} left', 'Mod+Shift+T to reset', STATUS_TIMEOUT_MS)
        except (OSError, GLib.Error, RuntimeError) as error:
            command.printerr_literal(f'Cannot display timer: {error}\n')
            self.quit()
            return 1
        return 0

    def expire(self):
        self.alarm = 0
        self.deadline = None
        try:
            self.popup.show('Timer is up', 'Mod+Shift+T to restart', 0)
        except GLib.Error as error:
            print(f'Cannot display timer expiry: {error}', file=sys.stderr)
            self.quit()
        return GLib.SOURCE_REMOVE

    def popup_closed(self, _connection, _sender, _path, _interface, _signal, parameters):
        notification_id, _reason = parameters.unpack()
        if notification_id == self.popup.id:
            self.popup.id = 0
            if self.deadline is None:
                self.quit()

    def do_shutdown(self):
        if self.alarm:
            GLib.source_remove(self.alarm)
        if self.popup is not None:
            self.popup.stop()
        Gio.Application.do_shutdown(self)


if __name__ == '__main__':
    sys.exit(Timer().run(sys.argv))
