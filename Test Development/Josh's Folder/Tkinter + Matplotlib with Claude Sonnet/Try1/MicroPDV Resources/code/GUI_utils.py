"""GUI helpers: theme and DPI handling, themed widgets and logo/icon assets.

GUI.py arranges these pieces into screens. Everything visual here is driven by the
"visuals" and "gui" sections of settings.json (colors, fonts, sizes), never hard coded.
"""
from __future__ import annotations

import base64
import io
import sys
import textwrap
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from types import SimpleNamespace

import numpy as np
from matplotlib import image as mpimg
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyBboxPatch

import settings_utils as su


# ----------------------------------------------------------------------------- theme
class ThemeError(ValueError):
    """Raised when settings.json refers to a color or style that does not exist."""


@dataclass(frozen=True)
class ButtonStyle:
    fill: str
    text: str
    border: str
    hover_fill: str
    hover_text: str
    pressed_fill: str


class Theme:
    """Resolves colors, fonts and DPI-scaled sizes from the "visuals" settings section."""

    def __init__(self, root: tk.Misc, visuals: dict):
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96.0
        colors = visuals["colors"]
        self.palette = dict(colors["palette"])
        self._roles = {role: self._lookup(name, f"role '{role}'") for role, name in colors["roles"].items()}
        self._styles = {}
        for style_name, spec in visuals["button_styles"].items():
            try:
                self._styles[style_name] = ButtonStyle(
                    **{key: self._lookup(name, f"button style '{style_name}'") for key, name in spec.items()}
                )
            except TypeError as exc:
                raise ThemeError(f"Button style '{style_name}' has wrong keys: {exc}") from exc
        self._metrics = dict(visuals["metrics"])
        self._fonts = self._build_fonts(visuals["fonts"])

    def _lookup(self, palette_name: str, owner: str) -> str:
        try:
            return self.palette[palette_name]
        except KeyError:
            raise ThemeError(f"{owner} uses unknown palette color '{palette_name}'") from None

    def _build_fonts(self, spec: dict) -> dict[str, tkfont.Font]:
        installed = set(tkfont.families(self.root))
        fonts = {}
        for name, style in spec["styles"].items():
            family = style.get("family", spec["family"])
            if family not in installed:
                family = spec["fallback_family"]
            fonts[name] = tkfont.Font(root=self.root, family=family, size=style["size"], weight=style.get("weight", "normal"))
        return fonts

    def color(self, role: str) -> str:
        try:
            return self._roles[role]
        except KeyError:
            raise ThemeError(f"Unknown color role '{role}'") from None

    def style(self, name: str) -> ButtonStyle:
        try:
            return self._styles[name]
        except KeyError:
            raise ThemeError(f"Unknown button style '{name}'") from None

    def font(self, name: str) -> tkfont.Font:
        try:
            return self._fonts[name]
        except KeyError:
            raise ThemeError(f"Unknown font style '{name}'") from None

    def px(self, value: float) -> int:
        """Scale a design-pixel size to the screen's DPI."""
        return max(1, int(round(value * self.scale)))

    def metric(self, name: str) -> int:
        return self.px(self._metrics[name])


def enable_high_dpi() -> None:
    """Ask Windows for crisp (non-blurry) rendering. Must run before the first Tk window is created."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass  # purely cosmetic; never block start-up


def center_window(window: tk.Misc, width: int, height: int, parent: tk.Misc | None = None) -> tuple[int, int]:
    """Size a window (shrunk to fit the screen) and center it on the screen or over a parent.

    Returns the (width, height) that was applied.
    """
    window.update_idletasks()
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    ratio = min(1.0, screen_w * 0.94 / width, screen_h * 0.86 / height)
    width, height = int(width * ratio), int(height * ratio)
    if parent is not None:
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    else:
        x, y = (screen_w - width) // 2, (screen_h - height) // 2
    x = max(0, min(x, screen_w - width))
    y = max(0, min(y, screen_h - height))
    window.geometry(f"{width}x{height}+{x}+{y}")
    return width, height


# ----------------------------------------------------------------------------- drawing helpers
def draw_rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, radius, **options) -> int:
    r = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **options)


# (number of triangles, direction) for each jog icon
JOG_ICONS = {"fast_back": (2, -1), "back": (1, -1), "forward": (1, 1), "fast_forward": (2, 1)}


def draw_jog_icon(canvas: tk.Canvas, name: str, cx: float, cy: float, size: float, color: str) -> None:
    count, direction = JOG_ICONS[name]
    tri_w, tri_h = size * 0.55, size * 0.85
    left = cx - count * tri_w / 2
    for i in range(count):
        x = left + i * tri_w
        if direction > 0:
            points = [x, cy - tri_h / 2, x, cy + tri_h / 2, x + tri_w, cy]
        else:
            points = [x + tri_w, cy - tri_h / 2, x + tri_w, cy + tri_h / 2, x, cy]
        canvas.create_polygon(points, fill=color, outline=color, width=1)


class HoverRegion:
    """Reports whether the mouse is inside a container or any of its children (no enter/leave flicker)."""

    def __init__(self, container: tk.Misc, on_change, children=()):
        self._container = container
        self._on_change = on_change
        self._inside = False
        for widget in (container, *children):
            widget.bind("<Enter>", self._entered, add="+")
            widget.bind("<Leave>", self._left, add="+")

    def _entered(self, _event) -> None:
        self._set(True)

    def _left(self, _event) -> None:
        try:
            self._container.after_idle(self._recheck)
        except tk.TclError:
            pass  # window already destroyed

    def _recheck(self) -> None:
        if not self._container.winfo_exists():
            return
        x, y = self._container.winfo_pointerxy()
        left, top = self._container.winfo_rootx(), self._container.winfo_rooty()
        inside = left <= x < left + self._container.winfo_width() and top <= y < top + self._container.winfo_height()
        self._set(inside)

    def _set(self, inside: bool) -> None:
        if inside != self._inside:
            self._inside = inside
            self._on_change(inside)


# ----------------------------------------------------------------------------- buttons
class RoundedButton(tk.Canvas):
    """Canvas-drawn button with hover, pressed, disabled and keyboard-focus states."""

    def __init__(self, parent, theme: Theme, text: str = "", icon: str | None = None, style: str = "primary",
                 command=None, font: str = "button", width: int = 0, height: int = 0, background: str | None = None):
        options = {}
        if width:
            options["width"] = theme.px(width)
        if height:
            options["height"] = theme.px(height)
        super().__init__(parent, bg=background or theme.color("background"), highlightthickness=0, bd=0,
                         takefocus=1, cursor="hand2", **options)
        self.theme = theme
        self._text = text
        self._icon = icon
        self._base_style = self._style = style
        self._font = theme.font(font)
        self._command = command
        self._enabled = True
        self._hover = self._pressed = self._focused = False
        self._flash_id = None
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        for key in ("<space>", "<Return>", "<KP_Enter>"):
            self.bind(key, lambda _e: self.invoke())

    # -- public API
    def invoke(self) -> None:
        if self._enabled and self._command is not None:
            self._command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._hover = self._pressed = False
        self.configure(cursor="hand2" if enabled else "arrow")
        self._redraw()

    def set_text(self, text: str) -> None:
        self._text = text
        self._redraw()

    def set_style(self, style: str) -> None:
        self._base_style = self._style = style
        self._redraw()

    def flash(self, style: str, duration_ms: int) -> None:
        """Temporarily show another style (for example success/danger after a test)."""
        if self._flash_id is not None:
            self.after_cancel(self._flash_id)
        self._style = style
        self._redraw()
        self._flash_id = self.after(duration_ms, self._end_flash)

    @property
    def enabled(self) -> bool:
        return self._enabled

    # -- events
    def _end_flash(self) -> None:
        self._flash_id = None
        if self.winfo_exists():
            self._style = self._base_style
            self._redraw()

    def _on_enter(self, _event) -> None:
        if self._enabled:
            self._hover = True
            self._redraw()

    def _on_leave(self, _event) -> None:
        self._hover = False
        self._redraw()

    def _on_press(self, _event) -> None:
        if self._enabled:
            self._pressed = True
            self._redraw()

    def _on_release(self, event) -> None:
        was_pressed, self._pressed = self._pressed, False
        self._redraw()
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        if was_pressed and inside:
            self.invoke()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._redraw()

    # -- drawing
    def _redraw(self) -> None:
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 4 or height < 4:
            return
        theme, style = self.theme, self.theme.style(self._style)
        border_width = theme.metric("border_width")
        if not self._enabled:
            fill, text = theme.color("button_disabled_fill"), theme.color("button_disabled_text")
            border = theme.color("border_disabled")
        else:
            held = self._pressed and self._hover
            fill = style.pressed_fill if held else style.hover_fill if self._hover else style.fill
            text = style.hover_text if self._hover and not held else style.text
            border = theme.color("focus_ring") if self._focused else style.border
        inset = border_width / 2
        draw_rounded_rect(self, inset, inset, width - inset, height - inset, theme.metric("corner_radius"),
                          fill=fill, outline=border, width=border_width)
        nudge = 1 if self._pressed and self._hover else 0
        cx, cy = width / 2, height / 2 + nudge
        if self._icon:
            draw_jog_icon(self, self._icon, cx, cy, min(width, height) * 0.42, text)
        else:
            self.create_text(cx, cy, text=self._text, fill=text, font=self._font)


class ThemedCheckbox(tk.Canvas):
    """Checkbox bound to a tk.BooleanVar (several checkboxes can share one variable)."""

    def __init__(self, parent, theme: Theme, text: str, variable: tk.BooleanVar, background: str | None = None):
        font = theme.font("body")
        self._box = theme.px(24)
        self._pad = theme.px(4)
        self._gap = theme.px(10)
        width = 2 * self._pad + self._box + self._gap + font.measure(text)
        self._h = 2 * self._pad + max(self._box, font.metrics("linespace"))
        super().__init__(parent, width=width, height=self._h, bg=background or theme.color("background"),
                         highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        self.theme = theme
        self._text = text
        self._font = font
        self._variable = variable
        self._hover = self._focused = False
        self._trace = variable.trace_add("write", lambda *_: self._redraw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<space>", lambda _e: self.toggle())
        self.bind("<Destroy>", self._on_destroy)
        self._redraw()

    def toggle(self) -> None:
        self._variable.set(not self._variable.get())

    def _on_click(self, event) -> None:
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.toggle()

    def _on_destroy(self, event) -> None:
        if event.widget is self:
            try:
                self._variable.trace_remove("write", self._trace)
            except tk.TclError:
                pass

    def _set_hover(self, hover: bool) -> None:
        self._hover = hover
        self._redraw()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        t, box = self.theme, self._box
        checked = bool(self._variable.get())
        outline = t.color("focus_ring") if self._focused else t.color("text") if self._hover else t.color("border")
        left, top = self._pad, (self._h - box) / 2
        draw_rounded_rect(self, left + 1, top + 1, left + box - 1, top + box - 1, t.px(5),
                          fill=t.color("checkbox_fill" if checked else "field_background"),
                          outline=outline, width=t.metric("border_width"))
        if checked:
            self.create_line(left + box * 0.24, top + box * 0.52, left + box * 0.43, top + box * 0.72,
                             left + box * 0.78, top + box * 0.28, fill=t.color("checkbox_check"),
                             width=t.px(3), capstyle="round", joinstyle="round")
        self.create_text(left + box + self._gap, self._h / 2, text=self._text, anchor="w",
                         fill=t.color("text"), font=self._font)


# ----------------------------------------------------------------------------- slider
class CanvasSlider(tk.Canvas):
    """Horizontal slider with a circular knob, zero mark and signed fill.

    ``on_change(value)`` fires while the value is being changed (drag, wheel, keys);
    ``command(value)`` fires once the change is committed (mouse release, or shortly
    after the last wheel/key step), which is when the hardware should move.
    """

    def __init__(self, parent, theme: Theme, minimum: float, maximum: float, value: float = 0.0,
                 decimals: int = 1, step: float = 1.0, command=None, on_change=None,
                 commit_delay_ms: int = 250, settle_s: float = 0.35, width: int = 160, height: int = 56,
                 background: str | None = None):
        super().__init__(parent, width=theme.px(width), height=theme.px(height),
                         bg=background or theme.color("background"),
                         highlightthickness=0, bd=0, takefocus=1, cursor="sb_h_double_arrow")
        self.theme = theme
        self._min, self._max = float(minimum), float(maximum)
        self._decimals = decimals
        self._step = step
        self._command = command
        self._on_change = on_change
        self._commit_delay_ms = commit_delay_ms
        self._settle_s = settle_s
        self._value = self._committed = self._clamp(value)
        self._enabled = True
        self._dragging = False
        self._focused = False
        self._commit_id = None
        self._hold_until = 0.0
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_motion)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", lambda e: self._nudge((1 if e.delta > 0 else -1) * max(1, abs(e.delta) // 120)))
        self.bind("<Button-4>", lambda _e: self._nudge(1))
        self.bind("<Button-5>", lambda _e: self._nudge(-1))
        for key, steps in (("<Right>", 1), ("<Up>", 1), ("<Left>", -1), ("<Down>", -1)):
            self.bind(key, lambda _e, n=steps: self._nudge(n))
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))

    # -- public API
    @property
    def value(self) -> float:
        return self._value

    @property
    def interacting(self) -> bool:
        """True while the user is dragging or a wheel/key change has not been committed yet."""
        return self._dragging or self._commit_id is not None

    def set_value(self, value: float) -> None:
        """Show a position reported by the hardware (does not fire callbacks)."""
        if self.interacting or time.monotonic() < self._hold_until:
            return
        value = self._clamp(value)
        if value != self._value or value != self._committed:
            self._value = self._committed = value
            self._redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self._dragging = False
            self._cancel_commit()
        self.configure(cursor="sb_h_double_arrow" if enabled else "arrow")
        self._redraw()

    # -- value helpers
    def _clamp(self, value: float) -> float:
        return min(max(float(value), self._min), self._max)

    def _geometry(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 40 or height < 10:
            return None
        pad, knob = self.theme.px(6), self.theme.px(15)
        return {"w": width, "h": height, "pad": pad, "knob": knob, "x0": pad + knob, "x1": width - pad - knob,
                "cy": height / 2, "track": self.theme.px(16)}

    def _value_to_x(self, value: float, g) -> float:
        return g["x0"] + (value - self._min) / (self._max - self._min) * (g["x1"] - g["x0"])

    def _x_to_value(self, x: float, g) -> float:
        fraction = (min(max(x, g["x0"]), g["x1"]) - g["x0"]) / (g["x1"] - g["x0"])
        return self._min + fraction * (self._max - self._min)

    # -- events
    def _on_press(self, event) -> None:
        if self._enabled:
            self._dragging = True
            self._drag_to(event.x)

    def _on_motion(self, event) -> None:
        if self._enabled and self._dragging:
            self._drag_to(event.x)

    def _on_release(self, _event) -> None:
        if self._dragging:
            self._dragging = False
            self._commit()
            self._redraw()

    def _drag_to(self, x: float) -> None:
        g = self._geometry()
        if g:
            self._set_live(round(self._clamp(self._x_to_value(x, g)), self._decimals))

    def _nudge(self, steps: int) -> None:
        if not self._enabled:
            return
        self._set_live(round(self._clamp(self._value + steps * self._step), self._decimals))
        self._cancel_commit()
        self._commit_id = self.after(self._commit_delay_ms, self._commit)

    def _set_live(self, value: float) -> None:
        if value != self._value:
            self._value = value
            self._redraw()
            if self._on_change:
                self._on_change(value)

    def _cancel_commit(self) -> None:
        if self._commit_id is not None:
            self.after_cancel(self._commit_id)
            self._commit_id = None

    def _commit(self) -> None:
        self._cancel_commit()
        if self._value == self._committed:
            return
        self._committed = self._value
        self._hold_until = time.monotonic() + self._settle_s
        if self._command:
            self._command(self._value)

    def _on_enter(self, _event) -> None:
        if self._enabled:
            self.focus_set()  # lets the mouse wheel and arrow keys act on the slider under the pointer

    def _on_leave(self, _event) -> None:
        try:
            if self.focus_get() is self:
                self.winfo_toplevel().focus_set()
        except (KeyError, tk.TclError):
            pass

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._redraw()

    # -- drawing
    def _redraw(self) -> None:
        self.delete("all")
        g = self._geometry()
        if g is None:
            return
        t, enabled = self.theme, self._enabled
        border_width = t.metric("border_width")
        cy, half = g["cy"], g["track"] / 2
        draw_rounded_rect(self, g["pad"], cy - half, g["w"] - g["pad"], cy + half, half,
                          fill=t.color("slider_track"), outline=t.color("border" if enabled else "border_disabled"),
                          width=border_width)
        base_x = self._value_to_x(min(max(0.0, self._min), self._max), g)
        knob_x = self._value_to_x(self._value, g)
        left, right = sorted((base_x, knob_x))
        if right - left > 1:
            inset = border_width + t.px(2)
            self.create_rectangle(left, cy - half + inset, right, cy + half - inset, outline="",
                                  fill=t.color("slider_fill" if enabled else "text_disabled"))
        if self._min < 0.0 < self._max:
            self.create_line(base_x, cy - half - t.px(4), base_x, cy + half + t.px(4),
                             fill=t.color("slider_zero_mark"), width=border_width)
        if not enabled:
            knob_fill, knob_outline = t.color("text_disabled"), t.color("border_disabled")
        else:
            knob_fill = t.color("slider_fill" if self._dragging else "slider_knob")
            knob_outline = t.color("focus_ring" if self._focused else "slider_knob_border")
        r = g["knob"]
        self.create_oval(knob_x - r, cy - r, knob_x + r, cy + r, fill=knob_fill, outline=knob_outline, width=t.px(3))


class AxisRow:
    """One row of the control grid: slider, axis name with cur_pos readout, and four jog buttons.

    The widgets are placed in ``parent``'s grid (columns 0-5) so all rows line up.
    Hovering anywhere over the slider cell highlights the area around the slider.
    """

    JOG_BUTTONS = (("fast_back", -1, "coarse"), ("back", -1, "fine"), ("forward", 1, "fine"), ("fast_forward", 1, "coarse"))

    def __init__(self, parent, row: int, theme: Theme, axis, on_slide, on_jog, commit_delay_ms: int, settle_s: float):
        self.axis = axis
        self._theme = theme
        self._enabled = True
        self._last_text = None
        background = theme.color("background")
        border_width = theme.metric("border_width")

        self.cell = tk.Frame(parent, bg=background, highlightthickness=border_width,
                             highlightbackground=background, highlightcolor=background)
        self.cell.grid(row=row, column=0, sticky="nsew", padx=(0, theme.metric("gap")), pady=theme.px(4))
        self.slider = CanvasSlider(self.cell, theme, axis.minimum, axis.maximum, 0.0, decimals=axis.decimals,
                                   step=axis.fine_step, command=lambda value: on_slide(axis, value),
                                   on_change=self._preview, commit_delay_ms=commit_delay_ms, settle_s=settle_s)
        self.slider.pack(fill="both", expand=True, padx=theme.px(8), pady=theme.px(6))
        self.hover = HoverRegion(self.cell, self._on_hover, children=(self.slider,))

        info = tk.Frame(parent, bg=background)
        info.grid(row=row, column=1, padx=theme.px(8))
        self.name_label = tk.Label(info, text=axis.label, font=theme.font("axis_label"),
                                   fg=theme.color("text"), bg=background)
        self.name_label.pack()
        width = max(len(axis.format_value(axis.minimum)), len(axis.format_value(axis.maximum))) + 2
        self.readout = tk.Label(info, text=axis.format_value(None), width=width, font=theme.font("readout"),
                                fg=theme.color("field_text"), bg=theme.color("field_background"),
                                highlightthickness=border_width, highlightbackground=theme.color("border"),
                                highlightcolor=theme.color("border"), pady=theme.px(3))
        self.readout.pack(pady=(theme.px(2), 0))

        self.jog_buttons: list[RoundedButton] = []
        for offset, (icon, sign, kind) in enumerate(self.JOG_BUTTONS):
            delta = sign * (axis.coarse_step if kind == "coarse" else axis.fine_step)
            button = RoundedButton(parent, theme, icon=icon, style="jog", width=44, height=44,
                                   command=lambda d=delta, k=kind: on_jog(axis, d, k))
            button.grid(row=row, column=2 + offset, padx=theme.px(3))
            self.jog_buttons.append(button)

    def show_position(self, value: float | None) -> None:
        """Show the position reported by the controller (cur_pos readout and slider knob)."""
        if self.slider.interacting:
            return
        self._set_readout(self.axis.format_value(value))
        if value is not None:
            self.slider.set_value(value)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.slider.set_enabled(enabled)
        for button in self.jog_buttons:
            button.set_enabled(enabled)
        self.readout.configure(fg=self._theme.color("field_text" if enabled else "text_disabled"))
        self._on_hover(False)

    def _preview(self, value: float) -> None:
        self._set_readout(self.axis.format_value(value))

    def _set_readout(self, text: str) -> None:
        if text != self._last_text:
            self._last_text = text
            self.readout.configure(text=text)

    def _on_hover(self, inside: bool) -> None:
        t = self._theme
        active = inside and self._enabled
        background = t.color("slider_hover_background" if active else "background")
        edge = t.color("border" if active else "background")
        self.cell.configure(bg=background, highlightbackground=edge, highlightcolor=edge)
        self.slider.configure(bg=background)


# ----------------------------------------------------------------------------- camera
class CameraView(tk.Frame):
    """Matplotlib-backed camera display. Shows a black frame until a driver delivers images."""

    def __init__(self, parent, theme: Theme, placeholder_text: str, blank_size: tuple[int, int], font_size: float):
        background = theme.color("camera_background")
        super().__init__(parent, bg=background, highlightthickness=theme.metric("border_width"),
                         highlightbackground=theme.color("border"), highlightcolor=theme.color("border"))
        self.figure = Figure(figsize=(4, 3), dpi=100, facecolor=background)
        self.axes = self.figure.add_axes([0, 0, 1, 1])
        self.axes.set_axis_off()
        height, width = blank_size
        self._image = self.axes.imshow(np.zeros((height, width, 3), dtype=np.uint8), interpolation="nearest")
        self._caption = self.axes.text(0.5, 0.5, placeholder_text, transform=self.axes.transAxes, ha="center",
                                       va="center", color=theme.color("camera_text"), fontsize=font_size)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        widget = self.canvas.get_tk_widget()
        self._request = (theme.px(320), theme.px(240))
        widget.configure(width=self._request[0], height=self._request[1], bg=background, highlightthickness=0)
        widget.pack(fill="both", expand=True)
        widget.bind("<Map>", self._sync_figure_size, add="+")

    def _sync_figure_size(self, _event=None) -> None:
        """Keep the figure matched to the widget on high-DPI screens.

        Matplotlib rescales the figure DPI when the widget is first mapped, inflating both the figure
        and the widget's requested size, and relies on a resize event that never arrives when a layout
        (grid) fixes the widget size. Restore the request and force the resize.
        """
        widget = self.canvas.get_tk_widget()
        widget.configure(width=self._request[0], height=self._request[1])
        width, height = widget.winfo_width(), widget.winfo_height()
        figure_width, figure_height = self.figure.bbox.size
        if width > 1 and height > 1 and (abs(figure_width - width) > 1 or abs(figure_height - height) > 1):
            self.canvas.resize(SimpleNamespace(width=width, height=height))

    def update_frame(self, frame) -> None:
        """Display a new frame (HxW or HxWx3). None means "no frame yet" and leaves the view unchanged."""
        if frame is None:
            return
        data = np.asarray(frame)
        if data.ndim not in (2, 3):
            return
        height, width = data.shape[:2]
        if data.ndim == 2:
            self._image.set_cmap("gray")
        self._image.set_data(data)
        self._image.set_extent((-0.5, width - 0.5, height - 0.5, -0.5))
        self._image.autoscale()
        self.axes.set_xlim(-0.5, width - 0.5)
        self.axes.set_ylim(height - 0.5, -0.5)
        self._caption.set_visible(False)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------------- popups
class PopupWindow(tk.Toplevel):
    """Themed secondary window, centered over the main window and closed with Escape."""

    def __init__(self, root: tk.Misc, theme: Theme, title: str, width: int, height: int, on_close=None):
        background = theme.color("background")
        super().__init__(root, bg=background)
        self.withdraw()
        self.theme = theme
        self._on_close = on_close
        self.title(title)
        self.transient(root)
        self.resizable(False, False)
        border_width = theme.metric("border_width")
        self.body = tk.Frame(self, bg=background, highlightthickness=border_width,
                             highlightbackground=theme.color("border"), highlightcolor=theme.color("border"))
        self.body.pack(fill="both", expand=True, padx=theme.metric("screen_margin"), pady=theme.metric("screen_margin"))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())
        center_window(self, theme.px(width), theme.px(height), parent=root)

    def show(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_set()

    def close(self) -> None:
        if self.winfo_exists():
            self.destroy()
        if self._on_close:
            self._on_close()


class ConfirmPopup(PopupWindow):
    """Yes/No question; ``on_yes`` runs only if the user confirms."""

    def __init__(self, root, theme: Theme, title: str, message: str, yes_text: str, no_text: str,
                 on_yes, width: int, height: int, on_close=None):
        super().__init__(root, theme, title, width, height, on_close=on_close)
        background = theme.color("background")
        self._on_yes = on_yes
        tk.Label(self.body, text=message, font=theme.font("heading"), fg=theme.color("text"), bg=background,
                 wraplength=theme.px(width - 100), justify="center").pack(expand=True, padx=theme.px(24), pady=theme.px(16))
        buttons = tk.Frame(self.body, bg=background)
        buttons.pack(pady=(0, theme.px(24)))
        self.yes_button = RoundedButton(buttons, theme, text=yes_text, style="danger", width=120, height=44,
                                        command=self._confirm)
        self.yes_button.pack(side="left", padx=theme.px(10))
        self.no_button = RoundedButton(buttons, theme, text=no_text, style="secondary", width=120, height=44,
                                       command=self.close)
        self.no_button.pack(side="left", padx=theme.px(10))

    def _confirm(self) -> None:
        self.close()
        self._on_yes()


# ----------------------------------------------------------------------------- logos and icon
def _draw_alignment_mark(ax, cx: float, cy: float, radius: float, palette: dict) -> None:
    """Simple fiber-alignment motif: a ring with crosshairs and a center dot."""
    ax.add_patch(Circle((cx, cy), radius, fill=False, edgecolor=palette["info_light"], linewidth=4))
    reach = radius * 1.35
    ax.plot([cx - reach, cx + reach], [cy, cy], color=palette["info_light"], linewidth=3, solid_capstyle="round")
    ax.plot([cx, cx], [cy - reach, cy + reach], color=palette["info_light"], linewidth=3, solid_capstyle="round")
    ax.add_patch(Circle((cx, cy), radius * 0.16, color=palette["white"]))


def create_placeholder_logo(path, title: str, subtitle: str, palette: dict, size=(1200, 300), dpi: int = 200) -> None:
    """Render a simple stand-in logo PNG. Replace the file with the real logo any time."""
    width, height = size
    figure = Figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=palette["navy"])
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.set_axis_off()
    margin = height * 0.05
    ax.add_patch(FancyBboxPatch((margin, margin), width - 2 * margin, height - 2 * margin,
                                boxstyle=f"round,pad=0,rounding_size={height * 0.12}", fill=False,
                                edgecolor=palette["info_light"], linewidth=3))
    _draw_alignment_mark(ax, height * 0.55, height / 2, height * 0.27, palette)
    text_x = height * 1.1
    heading = ax.text(text_x, height * 0.6, textwrap.fill(title, width=22), color=palette["white"], fontsize=24,
                      fontweight="bold", ha="left", va="center", linespacing=1.15)
    renderer = canvas.get_renderer()
    while heading.get_window_extent(renderer).width > width - text_x - 2 * margin and heading.get_fontsize() > 8:
        heading.set_fontsize(heading.get_fontsize() - 1)
    ax.text(text_x, height * 0.17, subtitle, color=palette["info_light"], fontsize=12, ha="left", va="center")
    figure.savefig(str(path), dpi=dpi, facecolor=palette["navy"])


def create_placeholder_icon(path, palette: dict, size: int = 128, dpi: int = 100) -> None:
    """Render the window icon: the alignment motif on navy."""
    figure = Figure(figsize=(size / dpi, size / dpi), dpi=dpi, facecolor=palette["navy"])
    FigureCanvasAgg(figure)
    ax = figure.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, size)
    ax.set_ylim(0, size)
    ax.set_axis_off()
    _draw_alignment_mark(ax, size / 2, size / 2, size * 0.28, palette)
    figure.savefig(str(path), dpi=dpi, facecolor=palette["navy"])


def ensure_visual_assets(settings, reporter) -> None:
    """Create placeholder logos and icon in GUI Visuals for any file that does not exist yet.

    Existing files are never overwritten, so dropping in the real logos just works.
    """
    palette = settings.get("visuals.colors.palette")
    su.VISUALS_DIR.mkdir(parents=True, exist_ok=True)
    for key, logo in settings.get("visuals.logos").items():
        path = su.visual_path(logo["file"])
        if not path.exists():
            create_placeholder_logo(path, logo["title"], "LOGO PLACEHOLDER", palette)
            reporter.report(f"Created placeholder logo for '{key}': {path.name}", "GUI")
    icon = su.visual_path(settings.get("visuals.icon"))
    if not icon.exists():
        create_placeholder_icon(icon, palette)
        reporter.report(f"Created placeholder app icon: {icon.name}", "GUI")


def load_logo_photo(master: tk.Misc, path, max_width: int, max_height: int, background: str) -> tk.PhotoImage | None:
    """Load an image file scaled to fit the given box, smoothly resampled with Matplotlib.

    Returns None if the file is missing or unreadable (the caller shows the logo title instead).
    """
    try:
        image = mpimg.imread(str(path))
    except (OSError, ValueError, SyntaxError):
        return None
    height, width = image.shape[:2]
    scale = min(max_width / width, max_height / height)
    out_w, out_h = max(1, round(width * scale)), max(1, round(height * scale))
    dpi = 100
    figure = Figure(figsize=(out_w / dpi, out_h / dpi), dpi=dpi, facecolor=background)
    FigureCanvasAgg(figure)
    ax = figure.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.imshow(image, interpolation="lanczos", aspect="auto", cmap="gray" if image.ndim == 2 else None)
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=dpi, facecolor=background)
    return tk.PhotoImage(master=master, data=base64.b64encode(buffer.getvalue()))
