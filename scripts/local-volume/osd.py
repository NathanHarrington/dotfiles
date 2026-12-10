#!/usr/bin/env python3
"""Send confirmed levels to one persistent, smoothly animated Dunst meter."""

import configparser
import hashlib
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


FRAME_INTERVAL = 1 / 60
ANIMATION_SECONDS = 0.16
POPUP_SECONDS = 1
IDLE_SECONDS = 300
CONFIG = Path(__file__).with_name('dunstrc')
NOTIFICATIONS = 'org.freedesktop.Notifications'


class Motion:
    def __init__(self, level):
        self.start = self.target = level
        self.started = 0

    def value(self, now):
        progress = max(0, min(1, (now - self.started) / ANIMATION_SECONDS))
        eased = progress * progress * (3 - 2 * progress)
        return self.start + (self.target - self.start) * eased

    def retarget(self, level, now):
        self.start = self.value(now)
        self.target = max(0, min(100, level))
        self.started = now

    def moving(self, now):
        return self.start != self.target and now < self.started + ANIMATION_SECONDS


class Notifications:
    app_name = 'local-volume'

    def __init__(self, dunst):
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, Gio, GLib
        self.Gdk, self.Gio, self.GLib = Gdk, Gio, GLib
        self.connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.id = 0

        for _ in range(100):
            ready, = self.connection.call_sync(
                'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                'NameHasOwner', GLib.Variant('(s)', (NOTIFICATIONS,)), None,
                Gio.DBusCallFlags.NONE, 1000, None).unpack()
            if ready:
                return
            if dunst.poll() is not None:
                break
            time.sleep(0.02)
        raise RuntimeError('Dunst did not start')

    def show(self, surface, header, body, timeout):
        GLib, Gio = self.GLib, self.Gio
        width, height = surface.get_width(), surface.get_height()
        # Gdk converts Cairo's premultiplied ARGB to the straight RGBA required
        # by the notification protocol, preserving transparent outlined edges.
        pixels = self.Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height)
        # Construct the byte array in bulk. Building an "ay" through Python's
        # element-by-element Variant constructor takes seconds for this image.
        image = GLib.Variant.new_tuple(
            GLib.Variant('i', width), GLib.Variant('i', height),
            GLib.Variant('i', pixels.get_rowstride()), GLib.Variant('b', True),
            GLib.Variant('i', 8), GLib.Variant('i', 4),
            GLib.Variant.new_from_bytes(GLib.VariantType.new('ay'),
                                       GLib.Bytes.new(pixels.get_pixels()), True))
        hints = {
            'image-data': image,
            'transient': GLib.Variant('b', True),
        }
        reply = self.connection.call_sync(
            NOTIFICATIONS, '/org/freedesktop/Notifications', NOTIFICATIONS, 'Notify',
            GLib.Variant('(susssasa{sv}i)', (
                self.app_name, self.id, '', header, body, [], hints, timeout)),
            GLib.VariantType.new('(u)'), Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        self.id = reply.unpack()[0]


def serve(endpoint, notifications):
    from meter import LocalMeterFrames

    config = configparser.ConfigParser(interpolation=None)
    config.read(CONFIG)
    motion = None
    animating = False
    hide_at = 0

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        endpoint.unlink(missing_ok=True)
        listener.bind(str(endpoint))
        try:
            listener.listen()
            while True:
                listener.settimeout(FRAME_INTERVAL if animating else IDLE_SECONDS)
                try:
                    client, _ = listener.accept()
                except TimeoutError:
                    if not animating:
                        return
                    now = time.monotonic()
                    notifications.show(frames.frame(motion.value(now)), header, frames.body,
                                       max(1, math.ceil((hide_at - now) * 1000)))
                    animating = motion.moving(now)
                    continue

                with client:
                    client.settimeout(1)
                    try:
                        with client.makefile('r') as incoming:
                            level, mute, action = incoming.readline(128).split()
                        volume = int(level)
                    except (OSError, ValueError):
                        continue

                    frames = LocalMeterFrames(volume, mute, action, config['global'])
                    header = f'Local Volume: {volume}%' + (' (Muted)' if mute == 'yes' else '')
                    now = time.monotonic()
                    if motion is None or now >= hide_at:
                        motion = Motion(max(0, min(100, volume)))
                    motion.retarget(volume, now)
                    hide_at = now + POPUP_SECONDS
                    notifications.show(frames.frame(motion.value(now)), header, frames.body, 1000)
                    animating = motion.moving(now)
                    try:
                        client.sendall(b'\n')
                    except OSError:
                        pass  # A disconnected caller does not affect the meter.
        finally:
            endpoint.unlink(missing_ok=True)


def send(endpoint, request):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(3)
            client.connect(str(endpoint))
            client.sendall(request)
            return client.recv(1) == b'\n'
    except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError, BrokenPipeError):
        return False


def show(state_dir, volume, mute, action):
    # Each X display owns its popup, even when sharing a user session and audio output.
    display_id = hashlib.sha256(os.fsencode(os.environ['DISPLAY'])).hexdigest()[:12]
    endpoint = state_dir / f'{display_id}.sock'
    request = f'{volume} {mute} {action}\n'.encode()
    if send(endpoint, request):
        return

    # The private session keeps Dunst independent of desktop notifications and
    # ends with the renderer. The shell serializes startup and requests.
    log_path = endpoint.with_suffix('.log')
    with log_path.open('w') as log:
        process = subprocess.Popen(
            ['dbus-run-session', '--', sys.executable, __file__, '--serve', str(endpoint)],
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)

    deadline = time.monotonic() + 3
    while process.poll() is None and time.monotonic() < deadline:
        if send(endpoint, request):
            return
        time.sleep(0.02)
    raise RuntimeError(f'Volume popup did not start. See {log_path}')


def main():
    if sys.argv[1:2] == ['--serve']:
        with subprocess.Popen(['dunst', '--config', str(CONFIG)]) as dunst:
            try:
                serve(Path(sys.argv[2]), Notifications(dunst))
            finally:
                dunst.terminate()
    else:
        _, state_dir, volume, mute, action = sys.argv
        show(Path(state_dir), volume, mute, action)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Cannot display volume popup: {error}', file=sys.stderr)
        sys.exit(1)
