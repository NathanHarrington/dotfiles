#!/usr/bin/env python3
"""Send confirmed levels to one persistent, smoothly animated Dunst meter."""

import configparser
import fcntl
import json
import math
import os
from pathlib import Path
import selectors
import socket
import subprocess
import sys
import time


FRAME_INTERVAL = 1 / 60
ANIMATION_SECONDS = 0.16
POPUP_SECONDS = 1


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

    def __init__(self, address):
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, Gio, GLib
        self.Gdk, self.Gio, self.GLib = Gdk, Gio, GLib
        self.connection = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
            Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        self.id = 0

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
            'x-dunst-stack-tag': GLib.Variant('s', self.app_name),
            'bgcolor': GLib.Variant('s', '#00000000'),
            'frcolor': GLib.Variant('s', '#00000000'),
            'fgcolor': GLib.Variant('s', '#f5f5f5ff'),
        }
        reply = self.connection.call_sync(
            'org.freedesktop.Notifications', '/org/freedesktop/Notifications',
            'org.freedesktop.Notifications', 'Notify',
            GLib.Variant('(susssasa{sv}i)', (
                self.app_name, self.id, '', header, body, [], hints, timeout)),
            GLib.VariantType.new('(u)'), Gio.DBusCallFlags.NONE, 1000, None)
        self.id = reply.unpack()[0]


def serve(config_path, state_dir):
    from meter import LocalMeterFrames

    config = configparser.ConfigParser(interpolation=None)
    config.read(config_path)
    endpoint = state_dir / 'meter.sock'
    endpoint.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(endpoint))
    listener.listen()
    selector = selectors.DefaultSelector()
    selector.register(listener, selectors.EVENT_READ)
    motion = None
    notifications = None
    address = None
    next_frame = None
    hide_at = 0
    try:
        while True:
            timeout = 300 if next_frame is None else max(0, next_frame - time.monotonic())
            events = selector.select(timeout)
            if not events and next_frame is None:
                return  # No work or CPU use between bursts; retire after five minutes.
            for _key, _mask in events:
                with listener.accept()[0] as client:
                    client.settimeout(1)
                    try:
                        with client.makefile('r') as incoming:
                            request = json.loads(incoming.readline(65536))
                        volume, mute, action = request['volume'], request['mute'], request['action']
                        if request['address'] != address:
                            notifications = Notifications(request['address'])
                            address = request['address']
                        frames = LocalMeterFrames(volume, mute, action, config['global'])
                        header = f'Local Volume: {volume}%' + (' (Muted)' if mute == 'yes' else '')
                        now = time.monotonic()
                        if motion is None or now >= hide_at:
                            # Show the confirmed level immediately on appearance;
                            # animate subsequent presses from the visible bar.
                            motion = Motion(max(0, min(100, volume)))
                        motion.retarget(volume, now)
                        hide_at = now + POPUP_SECONDS
                        notifications.show(frames.frame(motion.value(now)), header, frames.body, 1000)
                        next_frame = now + FRAME_INTERVAL if motion.moving(now) else None
                        client.sendall(b'OK\n')
                    except Exception as error:
                        print(f'Cannot animate volume popup: {error}', file=sys.stderr, flush=True)
                        next_frame = None
                        client.sendall(f'ERROR: {error}\n'.encode())
            now = time.monotonic()
            if next_frame is not None and now >= next_frame:
                try:
                    notifications.show(frames.frame(motion.value(now)), header, frames.body,
                                       max(1, math.ceil((hide_at - now) * 1000)))
                    next_frame = now + FRAME_INTERVAL if motion.moving(now) else None
                except Exception as error:
                    print(f'Cannot animate volume popup: {error}', file=sys.stderr, flush=True)
                    next_frame = None
    finally:
        selector.close()
        listener.close()
        endpoint.unlink(missing_ok=True)


def send(config_path, state_dir, volume, mute, action):
    request = json.dumps(dict(volume=volume, mute=mute, action=action,
                              address=os.environ['DBUS_SESSION_BUS_ADDRESS'])).encode() + b'\n'
    endpoint = str(state_dir / 'meter.sock')
    # Also serialize standalone clients, so only one renderer can bind the socket.
    with (state_dir / 'animation.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(3)
        try:
            client.connect(endpoint)
        except (FileNotFoundError, ConnectionRefusedError):
            with (state_dir / 'animation.log').open('a') as log:
                process = subprocess.Popen(
                    [sys.executable, str(Path(__file__).resolve()), '--serve',
                     str(config_path), str(state_dir)],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    close_fds=True, start_new_session=True)
            (state_dir / 'animation.pid').write_text(str(process.pid) + '\n')
            deadline = time.monotonic() + 3
            while True:
                try:
                    client.connect(endpoint)
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(f'Cannot start volume animation; see {state_dir}/animation.log')
                    time.sleep(0.01)
        with client:
            client.sendall(request)
            reply = client.recv(65536).decode().strip()
            if reply != 'OK':
                raise RuntimeError(reply or 'Volume animation disconnected')


def main():
    if sys.argv[1:2] == ['--serve']:
        _, _, config, state_dir = sys.argv
        serve(Path(config), Path(state_dir))
    else:
        _, config, state_dir, volume, mute, action = sys.argv
        send(Path(config), Path(state_dir), int(volume), mute, action)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Cannot display volume popup: {error}', file=sys.stderr)
        sys.exit(1)
