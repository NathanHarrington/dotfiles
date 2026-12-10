"""Own one countdown per desktop session and display it in a private Dunst instance."""

import math
from pathlib import Path
import os
import signal
import subprocess
import sys
import time

import cairo
import gi

gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, Gio, GLib

from timer_panel import DEFAULT_THEME, THEME_OPTIONS, render_timer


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

    def show(self, surface, title, body, timeout_ms):
        width, height = surface.get_width(), surface.get_height()
        # Dunst takes straight RGBA. Pack the pixels in bulk for the expiry fade.
        pixels = Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height)
        image = GLib.Variant.new_tuple(
            GLib.Variant('i', width), GLib.Variant('i', height),
            GLib.Variant('i', pixels.get_rowstride()), GLib.Variant('b', True),
            GLib.Variant('i', 8), GLib.Variant('i', 4),
            GLib.Variant.new_from_bytes(GLib.VariantType.new('ay'),
                                       GLib.Bytes.new(pixels.get_pixels()), True))
        hints = {'transient': GLib.Variant('b', True), 'image-data': image}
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
        self.duration = 0
        self.theme = DEFAULT_THEME
        self.alarm = 0
        self.expiry_frame = None
        self.fade_source = 0

    def do_startup(self):
        Gio.Application.do_startup(self)
        for signum in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signum, self.quit)

    def do_command_line(self, command):
        arguments = command.get_arguments()[1:]
        try:
            duration = int(arguments[0])
            theme = arguments[1] if len(arguments) > 1 else DEFAULT_THEME
            if duration <= 0 or theme not in THEME_OPTIONS or len(arguments) > 2:
                raise ValueError
        except (IndexError, ValueError):
            command.printerr_literal(f'Usage: timer.py SECONDS [{"|".join(THEME_OPTIONS)}]\n')
            return 2

        try:
            if self.popup is None:
                self.popup = TimerPopup(self.popup_closed, lambda *_: self.quit())
                self.hold()

            if self.fade_source:
                return 0

            self.theme = theme
            popup_visible = self.popup.id and self.popup.visible()
            expired_popup = self.deadline is None and popup_visible
            if self.deadline is None or popup_visible:
                if self.alarm:
                    GLib.source_remove(self.alarm)
                self.duration = duration
                self.deadline = time.monotonic() + duration
                self.alarm = GLib.timeout_add(duration * 1000, self.expire)

            if expired_popup:
                self.fade_source = GLib.timeout_add(FADE_FRAME_MS, self.fade_expiry, time.monotonic())
            else:
                remaining = math.ceil(self.deadline - time.monotonic())
                if remaining > 0:
                    minutes, seconds = divmod(remaining, 60)
                    frame = render_timer(self.theme, remaining, self.duration)
                    self.popup.show(frame, f'{minutes}:{seconds:02d} left',
                                    'Mod+Shift+T to reset', STATUS_TIMEOUT_MS)
        except (OSError, GLib.Error, RuntimeError) as error:
            command.printerr_literal(f'Cannot display timer: {error}\n')
            self.quit()
            return 1
        return 0

    def fade_expiry(self, started):
        opacity = 1 - (time.monotonic() - started) / FADE_SECONDS
        try:
            if opacity > 0 and self.popup.id:
                frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.expiry_frame.get_width(),
                                           self.expiry_frame.get_height())
                context = cairo.Context(frame)
                context.set_source_surface(self.expiry_frame)
                context.paint_with_alpha(opacity)
                self.popup.show(frame, EXPIRY_TITLE, EXPIRY_BODY, 0)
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
            self.expiry_frame = render_timer(self.theme, 0, self.duration)
            self.popup.show(self.expiry_frame, EXPIRY_TITLE, EXPIRY_BODY, 0)
        except GLib.Error as error:
            print(f'Cannot display timer expiry: {error}', file=sys.stderr)
            self.quit()
        return GLib.SOURCE_REMOVE

    def popup_closed(self, _connection, _sender, _path, _interface, _signal, parameters):
        notification_id, _reason = parameters.unpack()
        if notification_id == self.popup.id:
            self.popup.id = 0
            self.expiry_frame = None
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
