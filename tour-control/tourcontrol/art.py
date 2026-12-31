"""Small vector controls. All foreground colors come from the current GTK style."""

from itertools import pairwise
from math import pi

import cairo


def ink(widget, cr, alpha=1):
    fg = widget.get_color()
    cr.set_source_rgba(fg.red, fg.green, fg.blue, fg.alpha * alpha)


def stroke(cr, *points):
    cr.move_to(*points[0])
    for point in points[1:]:
        cr.line_to(*point)
    cr.stroke()


def circle(cr, x, y, radius):
    cr.arc(x, y, radius, 0, 2 * pi)
    cr.fill()


def rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    for i, (px, py) in enumerate(
        ((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))
    ):
        cr.arc(px, py, r, (i - 1) * pi / 2, i * pi / 2)
    cr.close_path()


def pen(widget, cr, w, h, width):
    cr.translate(w / 2, h / 2)
    cr.set_line_width(width)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    ink(widget, cr)


def symbol(widget, cr, w, h, key):
    """20 px line icons for navigation and the dropout marker."""
    pen(widget, cr, w, h, 1.65)
    if key == 'noise':
        for i, v in enumerate((2.25, 5, 8, 3, 5)):
            stroke(cr, (i * 4 - 8, -v), (i * 4 - 8, v))
    elif key == 'eq':
        for x, y in ((-6, -3), (0, 3), (6, -1)):
            stroke(cr, (x, -8), (x, y - 2.1))
            cr.arc(x, y, 2.1, 0, 2 * pi)
            cr.stroke()
            stroke(cr, (x, y + 2.1), (x, 8))
    elif key == 'bt':
        stroke(cr, (-5, -5), (5, 5), (0, 9), (0, -9), (5, -5), (-5, 5))
    elif key == 'pulse':
        stroke(cr, (-9, 0), (-5, 0), (-2, -7), (2.2, 7), (5, 0), (9, 0))
    elif key == 'chip':
        cr.rectangle(-6, -6, 12, 12)
        cr.rectangle(-2, -2, 4, 4)
        cr.stroke()
        for pin in (-3, 3):
            for side in (-1, 1):
                stroke(cr, (pin, side * 6), (pin, side * 9))
                stroke(cr, (side * 6, pin), (side * 9, pin))
    elif key == 'flag':
        cr.scale(0.86, 0.86)
        stroke(cr, (-6.5, 8), (-6.5, -7))
        cr.move_to(-6.5, -6.5)
        cr.curve_to(-2, -10, 2, -3, 7, -6.5)
        cr.line_to(7, 2)
        cr.curve_to(2, 5, -2, -2, -6.5, 1.6)
        cr.stroke()


def mode_icon(widget, cr, w, h, mode):
    pen(widget, cr, w, h, 2)
    if mode == 0:  # Transverse strokes interrupted by the diagonal slash
        for x, y1, y2 in [
            (-12, -2, 2),
            (-8, -6, 5),
            (-4, -10, 0),
            (0, -5, -4),
            (0, 4, 5),
            (4, 0, 10),
            (8, -5, 6),
            (12, -2, 2),
        ]:
            stroke(cr, (x, y1), (x, y2))
        stroke(cr, (-11, 11), (11, -11))
    elif mode == 1:
        for i, v in enumerate((2.5, 7, 4)):
            stroke(cr, ((i - 1) * 4, -v), ((i - 1) * 4, v))
        for a in (0, pi):
            for r in (9, 13):
                cr.arc(0, 0, r, a - 0.60, a + 0.60)
                cr.stroke()
    elif mode == 2:
        cr.move_to(-6, 7)
        cr.line_to(-6, 12)
        cr.line_to(1, 7)
        cr.line_to(6, 7)
        cr.arc_negative(6, 1, 6, pi / 2, 0)
        cr.arc_negative(6, -4, 6, 0, -pi / 2)
        cr.arc_negative(-6, -4, 6, -pi / 2, -pi)
        cr.arc_negative(-6, 1, 6, pi, pi / 2)
        cr.close_path()
        cr.stroke()
        for x in (-5, 0, 5):
            circle(cr, x, -1.5, 1.15)
    else:
        cr.arc(0, 1.5, 10.2, -0.97, pi + 0.97)
        cr.stroke()
        stroke(cr, (0, -11), (0, 0))


def battery(widget, cr, w, h, percent):
    pen(widget, cr, w, h, 1.4)
    rounded(cr, -10.5, -5.5, 18.5, 11, 2.8)
    cr.stroke()
    stroke(cr, (10.5, -1.6), (10.5, 1.6))
    if percent:
        extent = 14.5 * percent / 100
        rounded(cr, -8.5, -3.5, extent, 7, min(1.3, extent / 2))
        cr.fill()


def eq_plot(widget, cr, w, h, sliders):
    """Join the real slider handles so the curve stays aligned at any width."""
    points = []
    for slider in sliders:
        ok, rect = slider.compute_bounds(widget)
        if not ok or not rect.get_width():
            return
        top, bottom = slider.get_slider_range()
        x = rect.get_x() + rect.get_width() / 2
        y = rect.get_y() + (top + bottom) / 2
        points.append((x, y))
    if not points:
        return
    mid = h / 2
    cr.set_line_width(1)
    for x, _ in points:
        cr.move_to(int(x) + 0.5, 8)
        cr.line_to(int(x) + 0.5, h - 8)
    ink(widget, cr, 0.09)
    cr.stroke()
    for y in (10, mid, h - 10):
        ink(widget, cr, 0.23 if y == mid else 0.09)
        cr.set_dash([] if y == mid else [2, 3])
        stroke(cr, (0, int(y) + 0.5), (w, int(y) + 0.5))
    cr.set_dash([])
    cr.move_to(0, points[0][1])
    cr.line_to(*points[0])
    for (x, y), (xx, yy) in pairwise(points):
        # A horizontal tangent keeps the guide within the adjacent slider values.
        m = (x + xx) / 2
        cr.curve_to(m, y, m, yy, xx, yy)
    cr.line_to(w, points[-1][1])
    fg = sliders[0].get_color()
    cr.set_source_rgba(fg.red, fg.green, fg.blue, 1)
    cr.set_line_width(2)
    cr.stroke_preserve()
    cr.line_to(w, mid)
    cr.line_to(0, mid)
    cr.close_path()
    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.115)
    cr.fill()
