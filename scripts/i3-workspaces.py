#!/usr/bin/python3
"""Show a click-through workspace strip at the bottom of the screen while Mod4 is held."""

import json
import subprocess

import cairo
import gi

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk


def draw(widget, cr):
    cr.set_source_rgb(.04, .055, .045)
    cr.paint()
    cr.select_font_face('IBM Plex Mono', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size * .54)
    for i, workspace in enumerate(workspaces):
        x = i * size + gap
        if workspace['focused']:
            cr.set_source_rgb(.11, .47, .12)
        elif workspace['urgent']:
            cr.set_source_rgb(.65, .12, .12)
        else:
            cr.set_source_rgb(.125, .14, .13)
        cr.rectangle(x, gap, size - gap, size - gap)
        cr.fill()
        if workspace['focused']:
            cr.set_source_rgb(.45, 1, .25)
            cr.set_line_width(3)
            cr.rectangle(x + 1.5, gap + 1.5, size - gap - 3, size - gap - 3)
            cr.stroke()
            cr.set_source_rgb(1, 1, 1)
        else:
            cr.set_source_rgb(.75, .78, .75)
        label = str(workspace['num'])
        left, top, width, height, *_ = cr.text_extents(label)
        cr.move_to(x + (size - gap - width) / 2 - left,
                   gap + (size - gap - height) / 2 - top)
        cr.show_text(label)
    return True


def refresh():
    global workspaces, size, gap
    workspaces = json.loads(subprocess.check_output(['i3-msg', '-t', 'get_workspaces']))
    rect = next(w['rect'] for w in workspaces if w['focused'])
    size = min(90, rect['width'] * 9 // (20 * len(workspaces)), rect['height'] // 6)
    gap = size // 12
    width, height = size * len(workspaces) + gap, size + gap
    popup.resize(width, height)
    popup.move(rect['x'] + (rect['width'] - width) // 2,
               rect['y'] + rect['height'] - height)
    popup.show()
    popup.queue_draw()


def modifiers_changed(keymap):
    if not keymap.get_modifier_state() & Gdk.ModifierType.MOD4_MASK:
        popup.hide()
    elif not popup.get_visible():
        refresh()


def workspace_changed(channel, condition):
    if not channel.readline():
        Gtk.main_quit()
        return False
    if popup.get_visible():
        refresh()
    return True


popup = Gtk.Window(type=Gtk.WindowType.POPUP)
popup.set_title('i3 workspace overlay')
popup.set_accept_focus(False)
popup.connect('draw', draw)
popup.realize()
popup.get_window().set_pass_through(True)
keymap = Gdk.Keymap.get_for_display(popup.get_display())
keymap.connect('state-changed', modifiers_changed)

with subprocess.Popen(['i3-msg', '-m', '-t', 'subscribe', '["workspace"]'],
                      stdout=subprocess.PIPE) as events:
    channel = GLib.IOChannel.unix_new(events.stdout.fileno())
    GLib.io_add_watch(channel, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP,
                      workspace_changed)
    Gtk.main()
