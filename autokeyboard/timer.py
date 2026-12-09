"""Own one countdown per desktop session and display it in a private Dunst instance."""

from configparser import ConfigParser, Error as ConfigError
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
EXPIRY_TITLE = 'Timer is up'
EXPIRY_BODY = 'Mod+Shift+T to restart'
FADE_SECONDS = 0.16
FADE_FRAME_MS = 16


class TimerPopup:
    def __init__(self, on_closed, on_disconnect):
        self.id = 0
        self.config = Path(__file__).with_name('timer-dunstrc')
        # Keep layout, timeouts, and notification replacement local to the timer.
        self.process = subprocess.Popen(
            ['dbus-run-session', '--', 'sh', '-c',
             'printf "%s\\n" "$DBUS_SESSION_BUS_ADDRESS"; exec dunst --config "$1"',
             'timer-osd', str(self.config)],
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

    def fade_colors(self):
        config = ConfigParser(interpolation=None)
        config.read(self.config)
        colors = {}
        for hint, setting in (('bgcolor', 'background'), ('fgcolor', 'foreground'),
                              ('frcolor', 'frame_color')):
            color = config.get('urgency_normal', setting).strip('"')
            if len(color) in (4, 5):
                color = '#' + ''.join(digit * 2 for digit in color[1:])
            colors[hint] = (color[:7], int(color[7:] or 'ff', 16))
        return colors

    def show(self, title, body, timeout_ms, colors=None):
        hints = {'transient': GLib.Variant('b', True)}
        for key, color in (colors or {}).items():
            hints[key] = GLib.Variant('s', color)
        (self.id,) = self.call(NOTIFICATIONS, NOTIFICATION_PATH, NOTIFICATIONS,
                               'Notify', '(susssasa{sv}i)',
                               ('timer', self.id, '', title, body, [], hints, timeout_ms))

    def close(self):
        if self.id:
            self.call(NOTIFICATIONS, NOTIFICATION_PATH, NOTIFICATIONS,
                      'CloseNotification', '(u)', (self.id,))
            self.id = 0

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
        self.fade_source = 0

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

            if self.fade_source:
                return 0

            popup_visible = self.popup.id and self.popup.visible()
            expired_popup = self.deadline is None and popup_visible
            if self.deadline is None or popup_visible:
                if self.alarm:
                    GLib.source_remove(self.alarm)
                self.deadline = time.monotonic() + duration
                self.alarm = GLib.timeout_add(duration * 1000, self.expire)

            if expired_popup:
                self.dismiss_expiry()
            else:
                remaining = math.ceil(self.deadline - time.monotonic())
                if remaining > 0:
                    minutes, seconds = divmod(remaining, 60)
                    self.popup.show(f'{minutes}:{seconds:02d} left', 'Mod+Shift+T to reset', STATUS_TIMEOUT_MS)
        except (OSError, GLib.Error, RuntimeError) as error:
            command.printerr_literal(f'Cannot display timer: {error}\n')
            self.quit()
            return 1
        return 0

    def dismiss_expiry(self):
        try:
            colors = self.popup.fade_colors()
        except (ConfigError, ValueError):
            self.popup.close()
        else:
            self.fade_source = GLib.timeout_add(FADE_FRAME_MS, self.fade_expiry,
                                                time.monotonic(), colors)

    def fade_expiry(self, started, colors):
        opacity = 1 - (time.monotonic() - started) / FADE_SECONDS
        try:
            if opacity > 0 and self.popup.id:
                frame = {name: f'{rgb}{round(alpha * opacity):02x}'
                         for name, (rgb, alpha) in colors.items()}
                self.popup.show(EXPIRY_TITLE, EXPIRY_BODY, 0, frame)
                return GLib.SOURCE_CONTINUE
            self.popup.close()
        except GLib.Error as error:
            print(f'Cannot dismiss timer expiry: {error}', file=sys.stderr)
            self.quit()
        self.fade_source = 0
        return GLib.SOURCE_REMOVE

    def expire(self):
        self.alarm = 0
        self.deadline = None
        try:
            self.popup.show(EXPIRY_TITLE, EXPIRY_BODY, 0)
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
        if self.fade_source:
            GLib.source_remove(self.fade_source)
        if self.popup is not None:
            self.popup.stop()
        Gio.Application.do_shutdown(self)


if __name__ == '__main__':
    sys.exit(Timer().run(sys.argv))
