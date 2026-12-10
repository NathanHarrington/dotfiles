"""Draw the timer's film-inspired panels with Cairo and Pango."""

from dataclasses import dataclass
from math import cos, pi, sin, tau
from random import choice
from typing import Callable

import cairo
import gi

gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo


WIDTH, HEIGHT = 560, 208
SCALE = 2
DEFAULT_THEME = 'random'


@dataclass(frozen=True)
class Theme:
    frame: Callable[[cairo.Context, 'Theme'], None]
    top: str
    bottom: str
    text: str
    accent: str
    secondary: str
    clock_font: str
    center: int = 280
    segments: int = 1
    label_font: str = 'IBM Plex Mono Medium'


def rgb(color):
    return tuple(component / 255 for component in bytes.fromhex(color))


def paint(context, color, opacity=1):
    context.set_source_rgba(*rgb(color), opacity)


def path(context, points):
    context.move_to(*points[0])
    for point in points[1:]:
        context.line_to(*point)


def finish_frame(context, theme):
    context.close_path()
    gradient = cairo.LinearGradient(0, 12, 0, 196)
    gradient.add_color_stop_rgba(0, *rgb(theme.top), 0.97)
    gradient.add_color_stop_rgba(1, *rgb(theme.bottom), 0.96)
    context.set_source(gradient)
    context.fill_preserve()
    paint(context, theme.accent, 0.65)
    context.set_line_width(1)
    context.stroke()


def glass_frame(context, theme):
    path(context, [(11, 35), (36, 12), (510, 12), (549, 51), (549, 172),
                   (526, 196), (51, 196), (11, 157)])
    finish_frame(context, theme)

    paint(context, theme.accent, 0.24)
    context.set_line_width(1)
    path(context, [(25, 48), (25, 149), (59, 183), (511, 183), (536, 158)])
    path(context, [(48, 25), (503, 25), (533, 56), (533, 124)])
    context.stroke()

    for center in (83, 477):
        for radius, angle in ((40, 0.15), (31, -0.85), (22, 0.55)):
            context.new_sub_path()
            context.arc(center, 97, radius, angle * pi, (angle + 1.55) * pi)
        paint(context, theme.accent, 0.28)
        context.stroke()
        path(context, [(center - 13, 97), (center + 13, 97)])
        path(context, [(center, 84), (center, 110)])
        paint(context, theme.accent, 0.76)
        context.stroke()


def ink_frame(context, theme):
    context.move_to(58, 12)
    context.line_to(503, 12)
    context.curve_to(538, 12, 548, 43, 548, 74)
    context.line_to(548, 142)
    context.curve_to(548, 177, 528, 196, 503, 196)
    context.line_to(58, 196)
    context.curve_to(26, 196, 12, 171, 12, 138)
    context.line_to(12, 70)
    context.curve_to(12, 37, 26, 12, 58, 12)
    finish_frame(context, theme)

    center_x, center_y = 118, 104
    mist = cairo.RadialGradient(center_x - 8, center_y, 5, center_x, center_y, 100)
    mist.add_color_stop_rgba(0, *rgb(theme.accent), 0.42)
    mist.add_color_stop_rgba(0.56, *rgb(theme.accent), 0.27)
    mist.add_color_stop_rgba(1, *rgb(theme.accent), 0)
    context.set_source(mist)
    context.arc(center_x, center_y, 100, 0, tau)
    context.fill()

    # Layer uneven arcs into a broken wash around the center.
    for radius, start, end, width in ((59, 0.04, 1.38, 4), (60, 1.46, 2.38, 8),
                                      (56, 2.46, 3.96, 5), (58, 3.86, 5.08, 10),
                                      (61, 5.18, 5.9, 3), (65, 0.84, 2.07, 1)):
        paint(context, '0b1015', 0.78)
        context.set_line_width(width)
        context.arc(center_x, center_y, radius, start, end)
        context.stroke()
    for index in range(44):
        angle = index * 2.4
        radius = 57 + (index * 13 % 27)
        context.new_sub_path()
        context.arc(center_x + radius * cos(angle), center_y + radius * sin(angle),
                    0.35 + (index % 5) * 0.28, 0, tau)
    paint(context, '0b1015', 0.63)
    context.fill()


def leaf_frame(context, theme):
    context.move_to(16, 182)
    context.line_to(16, 64)
    context.curve_to(16, 28, 58, 23, 124, 23)
    context.curve_to(194, 23, 241, 18, 280, 7)
    context.curve_to(319, 18, 366, 23, 436, 23)
    context.curve_to(502, 23, 544, 28, 544, 64)
    context.line_to(544, 182)
    context.curve_to(544, 192, 535, 196, 520, 196)
    context.line_to(40, 196)
    context.curve_to(25, 196, 16, 192, 16, 182)
    finish_frame(context, theme)

    for origin, direction in ((0, 1), (WIDTH, -1)):
        context.save()
        context.translate(origin, 0)
        context.scale(direction, 1)
        context.move_to(145, 45)
        context.curve_to(44, 25, 24, 82, 61, 116)
        context.curve_to(95, 148, 55, 176, 41, 158)
        context.curve_to(31, 146, 52, 137, 56, 150)
        context.move_to(76, 105)
        context.curve_to(38, 70, 81, 49, 108, 53)
        paint(context, theme.accent, 0.74)
        context.set_line_width(1.2)
        context.stroke()
        for x, y in ((49, 75), (66, 59), (85, 52), (72, 127), (70, 143)):
            context.move_to(x, y)
            context.rel_curve_to(-7, -6, -8, -16, 2, -19)
            context.rel_curve_to(7, 7, 6, 14, -2, 19)
        paint(context, theme.accent, 0.56)
        context.fill()
        context.restore()


def equipment_frame(context, theme):
    path(context, [(13, 28), (29, 12), (416, 12), (440, 26), (534, 26), (548, 40),
                   (548, 183), (535, 196), (114, 196), (89, 182), (13, 182)])
    finish_frame(context, theme)

    path(context, [(405, 38), (526, 38), (536, 49), (536, 167), (521, 183), (405, 183)])
    context.close_path()
    paint(context, '1c2319', 0.72)
    context.fill()
    paint(context, theme.accent, 0.7)
    context.rectangle(23, 43, 5, 107)
    for x in range(425, 514, 13):
        path(context, [(x, 67), (x + 6, 67), (x - 4, 80), (x - 10, 80)])
        context.close_path()
    context.fill()
    paint(context, theme.secondary, 0.44)
    for y in range(104, 153, 12):
        path(context, [(430, y), (517, y)])
    context.stroke()


def circuit_frame(context, theme):
    path(context, [(13, 55), (57, 12), (182, 12), (202, 23), (358, 23), (379, 12),
                   (504, 12), (547, 55), (547, 153), (504, 196), (57, 196), (13, 153)])
    finish_frame(context, theme)

    for origin, direction in ((0, 1), (WIDTH, -1)):
        context.save()
        context.translate(origin, 0)
        context.scale(direction, 1)
        paint(context, theme.accent, 0.43)
        for index in range(4):
            x = 31 + index * 11
            y = 86 + index * 16
            path(context, [(x, y + 20), (x, y), (x + 34, y - 34), (131, y - 34)])
        context.set_line_width(1.4)
        context.stroke()
        paint(context, theme.text, 0.88)
        for y in range(52, 101, 16):
            context.new_sub_path()
            context.arc(131, y, 2.4, 0, tau)
        context.fill()
        context.restore()


THEMES = {
    'arrival': Theme(ink_frame, '303745', '171e29', 'f2efe9', 'aebfc5', 'c6cfdb',
                     'Serif', center=354, label_font='Sans Medium'),
    'oblivion': Theme(glass_frame, 'f1fcfb', 'cfe4e6', '102f39', '00767e', '375761',
                      'Sans Light'),
    'lord-of-the-rings': Theme(leaf_frame, '2c4132', '14251c', 'fff3d3', 'dfba72', 'e7d19e',
                               'Serif', label_font='Serif'),
    'edge-of-tomorrow': Theme(equipment_frame, '414a30', '252c20', 'fff1ce', 'e8ad55', 'ded8b6',
                               'IBM Plex Mono Bold', center=224, segments=16),
    'ultron': Theme(circuit_frame, '292955', '13172e', 'eef6ff', '84a5ff', 'c4d1fc',
                    'Sans Bold', segments=8),
}
THEME_OPTIONS = ('random', *THEMES)


def label(context, value, x, y, font, size, color, spacing=0):
    layout = PangoCairo.create_layout(context)
    description = Pango.FontDescription.from_string(font)
    description.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(description)
    attributes = Pango.AttrList()
    attributes.insert(Pango.attr_letter_spacing_new(round(spacing * Pango.SCALE)))
    layout.set_attributes(attributes)
    layout.set_text(value, -1)
    ink, _ = layout.get_pixel_extents()
    scale = min(1, 296 / ink.width)
    context.save()
    context.translate(x, y)
    context.scale(scale, scale)
    context.move_to(-ink.x - ink.width / 2, -ink.y - ink.height / 2)
    paint(context, color)
    PangoCairo.show_layout(context, layout)
    context.restore()


def draw_progress(context, theme, fraction):
    pitch = 244 / theme.segments
    width = pitch if theme.segments == 1 else pitch - 3
    for index in range(theme.segments):
        x = theme.center - 122 + index * pitch
        paint(context, theme.accent, 0.25)
        context.rectangle(x, 145, width, 3)
        context.fill()
        portion = min(1, fraction * theme.segments - index)
        if portion > 0:
            paint(context, theme.accent)
            context.rectangle(x, 145, width * portion, 3)
            context.fill()


def render_timer(theme_name, remaining, duration):
    if theme_name == 'random':
        theme_name = choice(tuple(THEMES))
    theme = THEMES[theme_name]
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH * SCALE, HEIGHT * SCALE)
    context = cairo.Context(surface)
    context.scale(SCALE, SCALE)
    context.set_line_join(cairo.LINE_JOIN_ROUND)
    context.set_line_cap(cairo.LINE_CAP_ROUND)
    theme.frame(context, theme)

    if remaining > 0:
        minutes, seconds = divmod(remaining, 60)
        heading, clock = 'TIME REMAINING', f'{minutes}:{seconds:02d}'
        hint, size = 'Super+Shift+T to reset', 64
    else:
        heading, clock = 'TIMER COMPLETE', 'Time’s up'
        hint, size = 'Super+Shift+T to restart', 48

    label(context, heading, theme.center, 48, theme.label_font, 12, theme.secondary, 2.3)
    label(context, clock, theme.center, 99, theme.clock_font, size, theme.text)
    draw_progress(context, theme, min(1, remaining / duration))
    label(context, hint, theme.center, 172, theme.label_font, 13, theme.secondary, 0.2)
    surface.flush()
    return surface
