"""Draw the local volume readout and its animated light rail."""

from datetime import datetime

import cairo
import gi

gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo


WIDTH, HEIGHT = 560, 208
RAIL_LEFT, RAIL_Y, RAIL_WIDTH = 64, 146, 432
SEGMENTS = 20
RED = (1.0, 0.24, 0.16)
WARM_WHITE = (1.0, 0.88, 0.80)

# Chamfered strokes share a 34×52 grid so the number stays centered as it changes.
DIGITS = {
    '0': (((6, 0), (28, 0), (34, 6), (34, 46), (28, 52), (6, 52), (0, 46), (0, 6), (6, 0)),),
    '1': (((6, 10), (16, 0), (19, 0), (19, 52)), ((6, 52), (31, 52))),
    '2': (((0, 6), (6, 0), (28, 0), (34, 6), (34, 20), (28, 26), (6, 26), (0, 32), (0, 52), (34, 52)),),
    '3': (((0, 0), (28, 0), (34, 6), (34, 20), (28, 26), (10, 26)),
          ((28, 26), (34, 32), (34, 46), (28, 52), (0, 52))),
    '4': (((0, 0), (0, 30), (34, 30)), ((26, 0), (26, 52))),
    '5': (((34, 0), (0, 0), (0, 26), (28, 26), (34, 32), (34, 46), (28, 52), (0, 52)),),
    '6': (((28, 0), (6, 0), (0, 6), (0, 46), (6, 52), (28, 52), (34, 46), (34, 32), (28, 26), (0, 26)),),
    '7': (((0, 0), (34, 0), (34, 6), (13, 32), (13, 52)),),
    '8': (((6, 26), (0, 20), (0, 6), (6, 0), (28, 0), (34, 6), (34, 20), (28, 26), (6, 26),
           (0, 32), (0, 46), (6, 52), (28, 52), (34, 46), (34, 32), (28, 26)),),
    '9': (((34, 26), (6, 26), (0, 20), (0, 6), (6, 0), (28, 0), (34, 6), (34, 46), (28, 52), (6, 52)),),
}


def trace(context, points):
    context.move_to(*points[0])
    for x, y in points[1:]:
        context.line_to(x, y)


def light_stroke(context, width, color, glow=RED):
    for spread, alpha in ((10, 0.025), (6, 0.055), (2.5, 0.16)):
        context.set_source_rgba(*glow, alpha)
        context.set_line_width(width + spread)
        context.stroke_preserve()
    context.set_source_rgb(*color)
    context.set_line_width(width)
    context.stroke()


def label(context, text, x, y, size, spacing, color):
    layout = PangoCairo.create_layout(context)
    layout.set_font_description(Pango.FontDescription.from_string(f'IBM Plex Mono Medium {size}px'))
    attributes = Pango.AttrList()
    attributes.insert(Pango.attr_letter_spacing_new(round(spacing * Pango.SCALE)))
    layout.set_attributes(attributes)
    layout.set_text(text, -1)
    ink, _ = layout.get_pixel_extents()
    context.move_to(x - ink.x - ink.width / 2, y - ink.y - ink.height / 2)
    context.set_source_rgb(*color)
    PangoCairo.show_layout(context, layout)


def draw_number(context, volume):
    digits = str(volume)
    number_width = len(digits) * 44 + 18
    scale = min(1, 264 / number_width)
    context.save()
    context.translate((WIDTH - number_width * scale) / 2, 86 - 26 * scale)
    context.scale(scale, scale)
    for index, digit in enumerate(digits):
        for stroke in DIGITS[digit]:
            trace(context, [(x + index * 44, y) for x, y in stroke])
    light_stroke(context, 3.5, WARM_WHITE)
    percent_x = len(digits) * 44
    trace(context, ((percent_x, 49), (percent_x + 18, 27)))
    context.rectangle(percent_x, 27, 3.5, 3.5)
    context.rectangle(percent_x + 14.5, 45.5, 3.5, 3.5)
    light_stroke(context, 1.65, (1, 0.52, 0.41))
    context.restore()


def segment_path(context, level, y, height):
    pitch = RAIL_WIDTH / SEGMENTS
    filled = max(0, min(100, level)) * SEGMENTS / 100
    for index in range(SEGMENTS):
        fraction = min(1, filled - index)
        if fraction <= 0:
            break
        context.rectangle(RAIL_LEFT + index * pitch + 1.5, y, (pitch - 3) * fraction, height)


def draw_panel(context):
    trace(context, ((52, 15), (508, 15), (542, 49), (542, 159),
                    (508, 193), (52, 193), (18, 159), (18, 49)))
    context.close_path()
    panel = cairo.LinearGradient(0, 15, 0, 193)
    panel.add_color_stop_rgba(0, 0.08, 0.024, 0.038, 0.60)
    panel.add_color_stop_rgba(0.56, 0.025, 0.018, 0.025, 0.50)
    panel.add_color_stop_rgba(1, 0.09, 0.024, 0.032, 0.60)
    context.set_source(panel)
    context.fill_preserve()
    context.set_source_rgb(0.39, 0.12, 0.15)
    context.set_line_width(1)
    context.stroke()

    for mirrored in (False, True):
        context.save()
        if mirrored:
            context.translate(WIDTH, 0)
            context.scale(-1, 1)
        trace(context, ((112, 23), (57, 23), (27, 53), (27, 77)))
        trace(context, ((27, 122), (27, 155), (57, 185), (112, 185)))
        light_stroke(context, 1.5, (1, 0.38, 0.29))
        trace(context, ((78, 32), (61, 32), (37, 56), (37, 65)))
        trace(context, ((37, 143), (37, 152), (61, 176), (78, 176)))
        context.set_source_rgb(0.55, 0.15, 0.15)
        context.set_line_width(1)
        context.stroke()
        context.restore()

    context.rectangle(RAIL_LEFT - 6, RAIL_Y - 4, RAIL_WIDTH + 12, 20)
    context.set_source_rgb(0.28, 0.079, 0.092)
    context.set_line_width(1)
    context.stroke()
    segment_path(context, 100, RAIL_Y, 12)
    context.set_source_rgb(0.25, 0.084, 0.10)
    context.fill()
    for percent in (0, 25, 50, 75, 100):
        x = RAIL_LEFT + RAIL_WIDTH * percent / 100
        trace(context, ((x, 169), (x, 173)))
    context.set_source_rgb(0.55, 0.21, 0.21)
    context.set_line_width(1)
    context.stroke()


class LocalMeterFrames:
    def __init__(self, volume, mute, action, settings):
        self.width = int(settings['width'])
        self.height = int(settings['height'].strip('()').split(',')[-1])
        self.panel = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.width, self.height)
        self.muted = mute == 'yes'
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        mute_status = 'Muted' if self.muted else 'Unmuted'
        summary = {'up': 'Volume up', 'down': 'Volume down', 'mute': mute_status}[action]
        self.body = f'{summary}\n{timestamp}'

        context = cairo.Context(self.panel)
        context.scale(self.width / WIDTH, self.height / HEIGHT)
        context.set_line_join(cairo.LINE_JOIN_ROUND)
        draw_panel(context)
        label(context, 'LOCAL OUTPUT / VOLUME', 280, 38, 12, 2.7, (1, 0.62, 0.54))
        draw_number(context, volume)
        if action != 'mute':
            label(context, '+1%' if action == 'up' else '−1%', 455, 86, 15, 1, WARM_WHITE)
        if self.muted or action == 'mute':
            status = mute_status.upper()
            label(context, status, 280, 129, 12, 2, (1, 0.52, 0.41))
        elif volume > 100:
            label(context, 'BOOST', 280, 129, 12, 2, (1, 0.52, 0.41))
        label(context, timestamp, 280, 181, 18, 1.4, WARM_WHITE)

    def frame(self, level):
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.width, self.height)
        context = cairo.Context(surface)
        context.set_source_surface(self.panel)
        context.paint()
        context.scale(self.width / WIDTH, self.height / HEIGHT)

        segment_path(context, level, RAIL_Y - 2, 16)
        context.set_source_rgba(*RED, 0.08 if self.muted else 0.20)
        context.fill()
        segment_path(context, level, RAIL_Y, 12)
        beam = cairo.LinearGradient(0, RAIL_Y, 0, RAIL_Y + 12)
        if self.muted:
            beam.add_color_stop_rgb(0, 0.69, 0.34, 0.36)
            beam.add_color_stop_rgb(1, 0.42, 0.12, 0.18)
        else:
            beam.add_color_stop_rgb(0, 1, 0.80, 0.67)
            beam.add_color_stop_rgb(0.22, 1, 0.43, 0.28)
            beam.add_color_stop_rgb(1, 0.86, 0.115, 0.095)
        context.set_source(beam)
        context.fill()
        surface.flush()
        return surface
