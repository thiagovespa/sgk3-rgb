#!/usr/bin/env python3
"""sgk3-gui - interface gráfica (GTK4 + libadwaita) para o Sharkoon SKILLER MECH SGK3.

Usa o sgk3.py para falar com o teclado. Tudo que é aplicado fica gravado na
memória do teclado.
"""
from __future__ import annotations

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango, PangoCairo  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sgk3  # noqa: E402

APP_ID = "io.github.thiagovespa.sgk3"
FAIL = object()  # resultado de operação que falhou

# --------------------------------------------------------------- layout ABNT2
# (nome interno, legenda, x, y, largura, altura) em unidades de tecla.
LAYOUT: list[tuple[str, str, float, float, float, float]] = []


def _row(y, items, x=0.0):
    for it in items:
        name, label, w = (it + (1.0,))[:3] if len(it) == 2 else it
        if name is not None:
            LAYOUT.append((name, label, x, y, w, 1.0))
        x += w
    return x


_row(0, [("esc", "Esc"), (None, "", 1.0)] + [(f"f{i}", f"F{i}") for i in range(1, 5)]
     + [(None, "", 0.5)] + [(f"f{i}", f"F{i}") for i in range(5, 9)]
     + [(None, "", 0.5)] + [(f"f{i}", f"F{i}") for i in range(9, 13)]
     + [(None, "", 0.25), ("prtsc", "PrtSc"), ("scrlk", "ScrLk"), ("pause", "Pause")])
_row(1.5, [("grave", "'"), ("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5"),
           ("6", "6"), ("7", "7"), ("8", "8"), ("9", "9"), ("0", "0"), ("minus", "-"),
           ("equal", "="), ("backspace", "⌫", 2.0), (None, "", 0.25), ("ins", "Ins"),
           ("home", "Home"), ("pgup", "PgUp"), (None, "", 0.25), ("numlock", "Num"),
           ("kp/", "/"), ("kp*", "*"), ("kp-", "-")])
_row(2.5, [("tab", "Tab", 1.5)] + [(c, c.upper()) for c in "qwertyuiop"]
     + [("lbracket", "´"), ("rbracket", "[")])
_row(3.5, [("caps", "Caps", 1.75)] + [(c, c.upper()) for c in "asdfghjkl"]
     + [("semicolon", "Ç"), ("quote", "~"), ("iso_hash", "]")])
_row(4.5, [("lshift", "Shift", 1.25), ("iso_backslash", "\\")] + [(c, c.upper()) for c in "zxcvbnm"]
     + [("comma", ","), ("dot", "."), ("slash", ";"), ("abnt_slash", "/"), ("rshift", "Shift", 1.75)])
_row(5.5, [("lctrl", "Ctrl", 1.25), ("lwin", "Win", 1.25), ("lalt", "Alt", 1.25),
           ("space", "", 6.25), ("ralt", "AltGr", 1.25), ("fn", "Fn", 1.25),
           ("menu", "Menu", 1.25), ("rctrl", "Ctrl", 1.25)])
LAYOUT.append(("enter", "Enter", 13.75, 2.5, 1.25, 2.0))
for _n, _l, _x, _y in [("del", "Del", 15.25, 2.5), ("end", "End", 16.25, 2.5),
                       ("pgdn", "PgDn", 17.25, 2.5), ("up", "↑", 16.25, 4.5),
                       ("left", "←", 15.25, 5.5), ("down", "↓", 16.25, 5.5),
                       ("right", "→", 17.25, 5.5), ("kp7", "7", 18.5, 2.5),
                       ("kp8", "8", 19.5, 2.5), ("kp9", "9", 20.5, 2.5),
                       ("kp4", "4", 18.5, 3.5), ("kp5", "5", 19.5, 3.5),
                       ("kp6", "6", 20.5, 3.5), ("kp1", "1", 18.5, 4.5),
                       ("kp2", "2", 19.5, 4.5), ("kp3", "3", 20.5, 4.5),
                       ("kp.", ",", 20.5, 5.5)]:
    LAYOUT.append((_n, _l, _x, _y, 1.0, 1.0))
LAYOUT += [("kp+", "+", 21.5, 2.5, 1.0, 2.0), ("kpenter", "Ent", 21.5, 4.5, 1.0, 2.0),
           ("kp0", "0", 18.5, 5.5, 2.0, 1.0)]
KB_WIDTH, KB_HEIGHT = 22.5, 6.5
LABEL = {n: (l or n) for n, l, *_ in LAYOUT}
LABEL["space"] = "Espaço"


def has_led(name: str) -> bool:
    return name in sgk3.KEYMAP


def remappable(name: str) -> bool:
    try:
        sgk3.matrix_position(name)
        return True
    except ValueError:
        return False


REMAP_KEYS = [n for n, *_ in LAYOUT if remappable(n)]

CONSUMER_PT = {"volup": "Volume +", "voldown": "Volume −", "mute": "Mudo",
               "playpause": "Play/Pause", "next": "Próxima faixa",
               "prev": "Faixa anterior", "stop": "Parar", "mediaplayer": "Player de mídia",
               "mail": "E-mail", "calc": "Calculadora", "mypc": "Meu computador",
               "www": "Navegador", "search": "Pesquisar"}


def key_choice_label(name: str) -> str:
    return f"{LABEL.get(name, name)}   ({name})"


# ------------------------------------------------------------- desenho
class KeyboardView(Gtk.DrawingArea):
    """Desenho do teclado. mode='color' mostra cores; 'select' marca uma tecla."""

    def __init__(self, on_click, mode="color"):
        super().__init__()
        self.on_click = on_click
        self.mode = mode
        self.colors: dict[str, tuple[int, int, int]] = {}
        self.selected: str | None = None
        self.set_hexpand(True)
        self.set_content_height(240)
        self.set_size_request(640, 200)
        self.set_draw_func(self._draw)
        click = Gtk.GestureClick()
        click.connect("pressed", self._pressed)
        self.add_controller(click)

    def _geom(self, w, h):
        unit = min(w / KB_WIDTH, h / KB_HEIGHT)
        ox = (w - unit * KB_WIDTH) / 2
        oy = (h - unit * KB_HEIGHT) / 2
        return unit, ox, oy

    def _enabled(self, name):
        return has_led(name) if self.mode == "color" else remappable(name)

    def _pressed(self, _g, _n, x, y):
        unit, ox, oy = self._geom(self.get_width(), self.get_height())
        for name, _l, kx, ky, kw, kh in LAYOUT:
            if (ox + kx * unit <= x <= ox + (kx + kw) * unit
                    and oy + ky * unit <= y <= oy + (ky + kh) * unit):
                if self._enabled(name):
                    self.on_click(name)
                return

    def _draw(self, _area, cr, w, h):
        unit, ox, oy = self._geom(w, h)
        dark = Adw.StyleManager.get_default().get_dark()
        pad = unit * 0.06
        for name, label, kx, ky, kw, kh in LAYOUT:
            x, y = ox + kx * unit + pad, oy + ky * unit + pad
            rw, rh = kw * unit - 2 * pad, kh * unit - 2 * pad
            enabled = self._enabled(name)
            if self.mode == "color" and enabled:
                r, g, b = (c / 255 for c in self.colors.get(name, (0, 0, 0)))
                if r + g + b < 0.08:
                    r = g = b = 0.17
            else:
                base = 0.28 if dark else 0.86
                r = g = b = base if enabled else (0.2 if dark else 0.93)
            self._rounded(cr, x, y, rw, rh, unit * 0.12)
            cr.set_source_rgb(r, g, b)
            cr.fill_preserve()
            if name == self.selected:
                cr.set_source_rgb(0.21, 0.52, 0.89)
                cr.set_line_width(max(2.0, unit * 0.08))
            else:
                cr.set_source_rgba(0, 0, 0, 0.35 if not dark else 0.6)
                cr.set_line_width(1.0)
            cr.stroke()
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            alpha = 1.0 if enabled else 0.35
            if lum > 0.55:
                cr.set_source_rgba(0, 0, 0, alpha)
            else:
                cr.set_source_rgba(1, 1, 1, alpha)
            layout = PangoCairo.create_layout(cr)
            fd = Pango.FontDescription.from_string("Sans")
            fd.set_absolute_size(unit * (0.30 if len(label) <= 2 else 0.22) * Pango.SCALE)
            layout.set_font_description(fd)
            layout.set_text(label, -1)
            tw, th = layout.get_pixel_size()
            cr.move_to(x + (rw - tw) / 2, y + (rh - th) / 2)
            PangoCairo.show_layout(cr, layout)

    @staticmethod
    def _rounded(cr, x, y, w, h, r):
        import math
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()


# ------------------------------------------------------------- utilidades
def rgba_to_tuple(rgba: Gdk.RGBA) -> tuple[int, int, int]:
    return tuple(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue))


def tuple_to_rgba(t) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.red, rgba.green, rgba.blue, rgba.alpha = t[0] / 255, t[1] / 255, t[2] / 255, 1.0
    return rgba


def combo(title, items, search=False):
    row = Adw.ComboRow(title=title)
    row.set_model(Gtk.StringList.new(items))
    if search:
        row.set_enable_search(True)
        row.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
    return row


def button(label, cb, style=None):
    b = Gtk.Button(label=label)
    if style:
        b.add_css_class(style)
    b.connect("clicked", lambda *_: cb())
    return b


# ------------------------------------------------------------- janela
class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="SGK3", default_width=1100, default_height=720)
        self.profile = 0
        self.active = 0

        self.toasts = Adw.ToastOverlay()
        self.stack = Adw.ViewStack()
        self.toasts.set_child(self.stack)

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.ViewSwitcher(stack=self.stack,
                                                 policy=Adw.ViewSwitcherPolicy.WIDE))
        self.profile_dd = Gtk.DropDown.new_from_strings(["Perfil 1", "Perfil 2", "Perfil 3"])
        self.profile_dd.set_tooltip_text("Perfil que está sendo editado")
        self.profile_dd.connect("notify::selected", self._profile_changed)
        header.pack_start(self.profile_dd)
        self.activate_btn = button("Usar este perfil", self._make_active)
        self.activate_btn.set_tooltip_text("Torna o perfil editado o perfil ativo do teclado")
        header.pack_start(self.activate_btn)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.toasts)
        self.set_content(view)

        self.stack.add_titled_with_icon(self._lighting_page(), "light", "Iluminação",
                                        "display-brightness-symbolic")
        self.stack.add_titled_with_icon(self._colors_page(), "colors", "Cores por tecla",
                                        "applications-graphics-symbolic")
        self.stack.add_titled_with_icon(self._macros_page(), "macros", "Macros",
                                        "media-record-symbolic")
        self.stack.add_titled_with_icon(self._remap_page(), "remap", "Teclas",
                                        "input-keyboard-symbolic")
        self.stack.add_titled_with_icon(self._gamer_page(), "gamer", "Gamer",
                                        "input-gaming-symbolic")
        self.stack.connect("notify::visible-child-name", lambda *_: self.reload())
        GLib.idle_add(self._initial_load)

    # ---------------------------------------------------------- dispositivo
    def toast(self, msg):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(msg), timeout=4))

    def dev(self, fn):
        """Roda fn(kb); em caso de erro mostra o aviso e devolve FAIL."""
        try:
            with sgk3.SGK3() as kb:
                return fn(kb)
        except (sgk3.DeviceError, ValueError, OSError) as e:
            self.toast(f"Erro: {e}")
            return FAIL

    def _initial_load(self):
        active = self.dev(lambda kb: kb.active_profile())
        if active is not FAIL:
            self.active = active
            self.profile = active
            self.profile_dd.set_selected(active)
            self._update_profile_ui()
            self.reload()
        return False

    def _profile_changed(self, *_):
        self.profile = self.profile_dd.get_selected()
        self._update_profile_ui()
        self.reload()

    def _update_profile_ui(self):
        is_active = self.profile == self.active
        self.activate_btn.set_sensitive(not is_active)
        self.activate_btn.set_label("Perfil ativo" if is_active else "Usar este perfil")

    def _make_active(self):
        if self.dev(lambda kb: kb.set_active_profile(self.profile)) is not FAIL:
            self.active = self.profile
            self._update_profile_ui()
            self.toast(f"Perfil {self.profile + 1} ativado")

    def reload(self):
        page = self.stack.get_visible_child_name()
        {"light": self._load_lighting, "colors": self._load_colors,
         "macros": self._load_macros, "remap": self._load_remap,
         "gamer": self._load_gamer}.get(page, lambda: None)()

    # ---------------------------------------------------------- iluminação
    def _lighting_page(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Efeito",
                                 description="As mudanças só vão para o teclado ao clicar em Aplicar.")
        self.mode_ids = sorted(sgk3.MODES)
        self.mode_row = combo("Efeito", [sgk3.MODES[i][1] for i in self.mode_ids])
        g.add(self.mode_row)
        self.random_row = Adw.SwitchRow(title="Cores aleatórias / arco-íris")
        g.add(self.random_row)
        self.color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
        self.color_btn.set_valign(Gtk.Align.CENTER)
        self.color_row = Adw.ActionRow(title="Cor")
        self.color_row.add_suffix(self.color_btn)
        self.random_row.bind_property("active", self.color_row, "sensitive",
                                      GObject.BindingFlags.INVERT_BOOLEAN | GObject.BindingFlags.SYNC_CREATE)
        g.add(self.color_row)
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 5, 1)
        self.bright.set_size_request(240, -1)
        self.bright.set_draw_value(True)
        self.bright.set_digits(0)
        for i in range(6):
            self.bright.add_mark(i, Gtk.PositionType.BOTTOM, None)
        row = Adw.ActionRow(title="Brilho", subtitle="0 apaga, 5 é o máximo")
        row.add_suffix(self.bright)
        g.add(row)
        self.speed_row = Adw.SpinRow.new_with_range(0, 30, 1)
        self.speed_row.set_title("Velocidade")
        self.speed_row.set_subtitle("0 é o mais rápido; cada nível deixa o efeito mais lento")
        g.add(self.speed_row)
        self.dir_row = combo("Direção", ["Normal", "Invertida"])
        g.add(self.dir_row)
        page.add(g)

        g2 = Adw.PreferencesGroup()
        box = Gtk.Box(spacing=12, halign=Gtk.Align.END)
        box.append(button("Recarregar", self._load_lighting))
        box.append(button("Aplicar", self._apply_lighting, "suggested-action"))
        g2.add(box)
        page.add(g2)
        return page

    def _load_lighting(self):
        b = self.dev(lambda kb: kb.read_profile(self.profile))
        if b is FAIL:
            return
        mode = b[sgk3.F_MODE]
        if mode in self.mode_ids:
            self.mode_row.set_selected(self.mode_ids.index(mode))
        self.random_row.set_active(bool(b[sgk3.F_RANDOM]))
        self.color_btn.set_rgba(tuple_to_rgba(b[sgk3.F_COLOR:sgk3.F_COLOR + 3]))
        self.bright.set_value(min(b[sgk3.F_BRIGHTNESS], 5))
        self.speed_row.set_value(b[sgk3.F_SPEED])
        self.dir_row.set_selected(0 if b[sgk3.F_DIRECTION] == 0 else 1)

    def _apply_lighting(self):
        fields = {
            sgk3.F_MODE: bytes([self.mode_ids[self.mode_row.get_selected()]]),
            sgk3.F_BRIGHTNESS: bytes([int(self.bright.get_value())]),
            sgk3.F_SPEED: bytes([int(self.speed_row.get_value())]),
            sgk3.F_DIRECTION: b"\x00" if self.dir_row.get_selected() == 0 else b"\xff",
            sgk3.F_RANDOM: b"\x01" if self.random_row.get_active() else b"\x00",
        }
        if not self.random_row.get_active():
            fields[sgk3.F_COLOR] = bytes(rgba_to_tuple(self.color_btn.get_rgba()))
        if self.dev(lambda kb: kb.set_fields(self.profile, fields)) is not FAIL:
            self.toast(f"Iluminação gravada no perfil {self.profile + 1}")

    # ---------------------------------------------------------- cores por tecla
    def _colors_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        info = Gtk.Label(wrap=True, xalign=0,
                         label="Escolha a cor do pincel e clique nas teclas. Aplicar grava as cores "
                               "no teclado e ativa o efeito personalizado neste perfil. Cada "
                               "aplicação grava na memória flash: evite usar isso para animações.")
        info.add_css_class("dim-label")
        box.append(info)
        bar = Gtk.Box(spacing=8)
        self.brush = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
        self.brush.set_rgba(tuple_to_rgba((255, 0, 0)))
        bar.append(Gtk.Label(label="Pincel"))
        bar.append(self.brush)
        bar.append(button("Preencher todas", self._fill_all))
        bar.append(button("Apagar todas", lambda: self._fill_all((0, 0, 0))))
        spacer = Gtk.Box(hexpand=True)
        bar.append(spacer)
        bar.append(button("Ler do teclado", self._load_colors))
        bar.append(button("Aplicar ao teclado", self._apply_colors, "suggested-action"))
        box.append(bar)
        self.kb_colors = KeyboardView(self._paint, mode="color")
        self.kb_colors.set_vexpand(True)
        frame = Gtk.Frame(child=self.kb_colors)
        box.append(frame)
        return box

    def _paint(self, name):
        self.kb_colors.colors[name] = rgba_to_tuple(self.brush.get_rgba())
        self.kb_colors.queue_draw()

    def _fill_all(self, color=None):
        c = color or rgba_to_tuple(self.brush.get_rgba())
        for name, *_ in LAYOUT:
            if has_led(name):
                self.kb_colors.colors[name] = c
        self.kb_colors.queue_draw()

    def _load_colors(self):
        leds = self.dev(lambda kb: kb.read_colors(self.profile))
        if leds is FAIL:
            return
        self.kb_colors.colors = {n: tuple(leds[sgk3.KEYMAP[n]]) for n, *_ in LAYOUT if has_led(n)}
        self.kb_colors.queue_draw()

    def _apply_colors(self):
        def do(kb):
            leds = kb.read_colors(self.profile)  # preserva LEDs sem tecla no desenho
            for n, c in self.kb_colors.colors.items():
                leds[sgk3.KEYMAP[n]] = c
            kb.write_colors(self.profile, leds)
            kb.set_fields(self.profile, {sgk3.F_MODE: bytes([sgk3.MODE_BY_NAME["custom"]])})
        if self.dev(do) is not FAIL:
            self.toast(f"Cores gravadas; perfil {self.profile + 1} em modo personalizado")

    # ---------------------------------------------------------- macros
    def _macros_page(self):
        page = Adw.PreferencesPage()
        self.macro_group = Adw.PreferencesGroup(title="Macros deste perfil")
        self.macro_rows: list[Gtk.Widget] = []
        page.add(self.macro_group)

        g = Adw.PreferencesGroup(title="Nova macro",
                                 description="Se a tecla já tiver macro, ela é substituída.")
        self.macro_key = combo("Tecla que dispara", [key_choice_label(n) for n in REMAP_KEYS], True)
        g.add(self.macro_key)
        self.macro_kind = combo("Tipo", ["Texto (layout ABNT2)", "Sequência de teclas"])
        g.add(self.macro_kind)
        self.macro_text = Adw.EntryRow(title="Texto, ou sequência como: ctrl+c ctrl+v enter")
        g.add(self.macro_text)
        self.macro_repeat = Adw.SpinRow.new_with_range(1, 255, 1)
        self.macro_repeat.set_title("Repetições")
        g.add(self.macro_repeat)
        self.macro_delay = Adw.SpinRow.new_with_range(10, 5000, 10)
        self.macro_delay.set_title("Atraso por ação (ms)")
        self.macro_delay.set_value(10)
        g.add(self.macro_delay)
        box = Gtk.Box(halign=Gtk.Align.END, margin_top=12)
        box.append(button("Gravar macro", self._save_macro, "suggested-action"))
        g.add(box)
        page.add(g)
        return page

    def _load_macros(self):
        for r in self.macro_rows:
            self.macro_group.remove(r)
        self.macro_rows = []
        data = self.dev(lambda kb: (sgk3.list_macros(kb), kb.macro_capacity()))
        if data is FAIL:
            return
        macros, cap = data
        used = len(sgk3.build_macro_blob(macros)) if macros else 0
        self.macro_group.set_description(f"Memória de macros: {used} de {cap} bytes usados "
                                         "(compartilhada entre os 3 perfis)")
        for i, m in enumerate(macros):
            for p, key in m["keys"]:
                if p != self.profile:
                    continue
                presses = [a for a in m["actions"] if a[0] & sgk3.ACT_PRESS]
                summary = ", ".join(sgk3.describe_action(*a).split(" (")[0].replace("aperta ", "")
                                    for a in presses[:12])
                if len(presses) > 12:
                    summary += ", …"
                row = Adw.ActionRow(title=f"{LABEL.get(key, key)}  →  macro {i}",
                                    subtitle=f"{summary}  ·  repete {m['repeat']}×",
                                    use_markup=False)
                rm = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Tirar a macro desta tecla")
                rm.add_css_class("flat")
                rm.connect("clicked", lambda _b, k=key: self._clear_macro(k))
                row.add_suffix(rm)
                self.macro_group.add(row)
                self.macro_rows.append(row)
        if not self.macro_rows:
            row = Adw.ActionRow(title="Nenhuma macro neste perfil")
            self.macro_group.add(row)
            self.macro_rows.append(row)

    def _save_macro(self):
        key = REMAP_KEYS[self.macro_key.get_selected()]
        text = self.macro_text.get_text()
        delay = int(self.macro_delay.get_value())
        try:
            if self.macro_kind.get_selected() == 0:
                acts = sgk3.text_events(text, delay)
            else:
                acts = [a for c in text.split() for a in sgk3.parse_combo(c, delay)]
        except ValueError as e:
            self.toast(f"Erro: {e}")
            return
        r = self.dev(lambda kb: sgk3.macro_set(kb, self.profile, key, acts,
                                              int(self.macro_repeat.get_value())))
        if r is not FAIL:
            self.toast(f"Macro gravada na tecla {LABEL.get(key, key)}")
            self.macro_text.set_text("")
            self._load_macros()

    def _clear_macro(self, key):
        if self.dev(lambda kb: sgk3.macro_clear(kb, self.profile, key)) is not FAIL:
            self.toast(f"Macro removida da tecla {LABEL.get(key, key)}")
        self._load_macros()

    # ---------------------------------------------------------- remapeamento
    def _remap_page(self):
        page = Adw.PreferencesPage()
        self.remap_group = Adw.PreferencesGroup(title="Teclas alteradas neste perfil")
        self.remap_rows: list[Gtk.Widget] = []
        page.add(self.remap_group)

        g = Adw.PreferencesGroup(title="Alterar uma tecla",
                                 description="Clique numa tecla no desenho ou escolha na lista.")
        self.kb_select = KeyboardView(self._select_key, mode="select")
        self.kb_select.set_content_height(200)
        g.add(Gtk.Frame(child=self.kb_select, margin_bottom=12))
        self.remap_key = combo("Tecla", [key_choice_label(n) for n in REMAP_KEYS], True)
        self.remap_key.connect("notify::selected", self._remap_key_changed)
        g.add(self.remap_key)
        self.targets = ([("Desativar a tecla", "none")]
                        + [(f"Multimídia: {v}", k) for k, v in CONSUMER_PT.items()]
                        + [(key_choice_label(n), n) for n in REMAP_KEYS])
        self.remap_target = combo("Passa a funcionar como", [t[0] for t in self.targets], True)
        g.add(self.remap_target)
        box = Gtk.Box(halign=Gtk.Align.END, spacing=12, margin_top=12)
        box.append(button("Restaurar mapa de fábrica", self._confirm_reset_all, "destructive-action"))
        box.append(button("Aplicar", self._apply_remap, "suggested-action"))
        g.add(box)
        page.add(g)
        self._remap_key_changed()
        return page

    def _select_key(self, name):
        if name in REMAP_KEYS:
            self.remap_key.set_selected(REMAP_KEYS.index(name))

    def _remap_key_changed(self, *_):
        self.kb_select.selected = REMAP_KEYS[self.remap_key.get_selected()]
        self.kb_select.queue_draw()

    def _load_remap(self):
        for r in self.remap_rows:
            self.remap_group.remove(r)
        self.remap_rows = []
        diffs = self.dev(lambda kb: sgk3.remap_diffs(kb, self.profile))
        if diffs is FAIL:
            return
        for key, what in diffs:
            is_macro = what.startswith("macro")
            label = CONSUMER_PT.get(what, LABEL.get(what, what))
            row = Adw.ActionRow(title=f"{LABEL.get(key, key)}  →  {label}",
                                subtitle="(edite na aba Macros)" if is_macro else "",
                                use_markup=False)
            if not is_macro:
                rb = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Voltar ao padrão")
                rb.add_css_class("flat")
                rb.connect("clicked", lambda _b, k=key: self._reset_key(k))
                row.add_suffix(rb)
            self.remap_group.add(row)
            self.remap_rows.append(row)
        if not self.remap_rows:
            row = Adw.ActionRow(title="Todas as teclas estão como de fábrica")
            self.remap_group.add(row)
            self.remap_rows.append(row)

    def _apply_remap(self):
        key = REMAP_KEYS[self.remap_key.get_selected()]
        target = self.targets[self.remap_target.get_selected()][1]
        if self.dev(lambda kb: sgk3.remap_set(kb, self.profile, key, target)) is not FAIL:
            self.toast(f"{LABEL.get(key, key)} alterada")
        self._load_remap()

    def _reset_key(self, key):
        if self.dev(lambda kb: sgk3.remap_reset(kb, self.profile, key)) is not FAIL:
            self.toast(f"{LABEL.get(key, key)} voltou ao padrão")
        self._load_remap()

    def _confirm_reset_all(self):
        d = Adw.AlertDialog(heading="Restaurar o mapa de fábrica?",
                            body=f"Todas as teclas do perfil {self.profile + 1} voltam ao padrão. "
                                 "Teclas com macro precisam ter a macro removida antes.")
        d.add_response("cancel", "Cancelar")
        d.add_response("reset", "Restaurar")
        d.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "reset" and self._reset_all())
        d.present(self)

    def _reset_all(self):
        if self.dev(lambda kb: sgk3.remap_reset(kb, self.profile, None)) is not FAIL:
            self.toast(f"Perfil {self.profile + 1} com o mapa de fábrica")
        self._load_remap()


    # ---------------------------------------------------------- modo gamer
    def _gamer_page(self):
        page = Adw.PreferencesPage()
        gp = sgk3.GAMER_PROFILE + 1
        g0 = Adw.PreferencesGroup(title="Jogar agora")
        self.gamer_status = Adw.ActionRow(title="")
        self.gamer_toggle = Gtk.Button(valign=Gtk.Align.CENTER)
        self.gamer_toggle.add_css_class("pill")
        self.gamer_toggle.connect("clicked", lambda *_: self._gamer_toggle())
        self.gamer_status.add_suffix(self.gamer_toggle)
        g0.add(self.gamer_status)
        page.add(g0)

        g = Adw.PreferencesGroup(
            title=f"Configuração do perfil gamer (Perfil {gp})",
            description="WASD e setas em destaque, teclas de ação em outra cor e o resto numa terceira cor. "
                        "As teclas desativadas e as macros valem só neste perfil.")
        self.g_high = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                            rgba=tuple_to_rgba((255, 0, 0)), valign=Gtk.Align.CENTER)
        self.g_act = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                           rgba=tuple_to_rgba((255, 80, 0)), valign=Gtk.Align.CENTER)
        self.g_rest = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                            rgba=tuple_to_rgba((0, 255, 0)), valign=Gtk.Align.CENTER)
        for title, sub, w in [("WASD e setas", "", self.g_high),
                              ("Teclas de ação", "Q E R F G Z X C V, Tab, Shift, Ctrl, Alt, "
                                                 "Espaço, 1–5, Esc", self.g_act),
                              ("Demais teclas", "Preto apaga", self.g_rest)]:
            row = Adw.ActionRow(title=title, subtitle=sub)
            row.add_suffix(w)
            g.add(row)
        self.g_win = Adw.SwitchRow(title="Desativar a tecla Windows", active=True)
        self.g_menu = Adw.SwitchRow(title="Desativar a tecla Menu", active=True)
        g.add(self.g_win)
        g.add(self.g_menu)
        page.add(g)

        gm = Adw.PreferencesGroup(
            title="Macros sugeridas",
            description="A tecla do chat varia de jogo para jogo; aqui é Enter.")
        self.g_macros = {}
        for name, (key, desc, *_r) in sgk3.GAMER_MACROS.items():
            row = Adw.SwitchRow(title=f"{LABEL.get(key, key)}: {desc}", use_markup=False)
            gm.add(row)
            self.g_macros[name] = row
        box = Gtk.Box(halign=Gtk.Align.END, spacing=12, margin_top=12)
        box.append(button("Desfazer teclas e macros", self._gamer_undo))
        box.append(button(f"Configurar Perfil {gp}", self._gamer_apply, "suggested-action"))
        gm.add(box)
        page.add(gm)
        return page

    def _load_gamer(self):
        active = self.dev(lambda kb: kb.active_profile())
        if active is FAIL:
            return
        self.active = active
        self._update_profile_ui()
        gp = sgk3.GAMER_PROFILE
        playing = active == gp
        self.gamer_status.set_title("Modo gamer ativo" if playing else "Modo gamer desligado")
        self.gamer_status.set_subtitle(f"Perfil ativo: {active + 1}")
        self.gamer_toggle.set_label("Voltar ao Perfil 1" if playing else f"Jogar (Perfil {gp + 1})")
        self.gamer_toggle.remove_css_class("suggested-action")
        if not playing:
            self.gamer_toggle.add_css_class("suggested-action")
        keymap = self.dev(lambda kb: kb.read_keymap(gp))
        if keymap is FAIL:
            return
        def entry(k):
            pos = sgk3.matrix_position(k)
            return bytes(keymap[pos * 3:pos * 3 + 3])
        off = b"\x02\x00\x00"
        macro_on = {n: sgk3._is_macro(entry(k)) for n, (k, *_r) in sgk3.GAMER_MACROS.items()}
        configured = entry("lwin") == off or entry("menu") == off or any(macro_on.values())
        if configured:  # mostra o que está no teclado; senão, mantém o padrão sugerido
            self.g_win.set_active(entry("lwin") == off)
            self.g_menu.set_active(entry("menu") == off)
            for name, on in macro_on.items():
                self.g_macros[name].set_active(on)

    def _gamer_toggle(self):
        target = 0 if self.active == sgk3.GAMER_PROFILE else sgk3.GAMER_PROFILE
        if self.dev(lambda kb: kb.set_active_profile(target)) is not FAIL:
            self.toast(f"Perfil {target + 1} ativo")
        self._load_gamer()

    def _gamer_apply(self):
        disable = [k for k, row in (("lwin", self.g_win), ("menu", self.g_menu)) if row.get_active()]
        macros = [n for n, row in self.g_macros.items() if row.get_active()]
        r = self.dev(lambda kb: sgk3.gamer_apply(
            kb, sgk3.GAMER_PROFILE, rgba_to_tuple(self.g_high.get_rgba()),
            rgba_to_tuple(self.g_act.get_rgba()), rgba_to_tuple(self.g_rest.get_rgba()),
            disable, macros))
        if r is not FAIL:
            self.toast(f"Perfil {sgk3.GAMER_PROFILE + 1} configurado para jogar")
        self._load_gamer()

    def _gamer_undo(self):
        if self.dev(lambda kb: sgk3.gamer_undo(kb, sgk3.GAMER_PROFILE)) is not FAIL:
            self.toast("Teclas e macros do modo gamer desfeitas")
        self._load_gamer()


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        win = self.get_active_window() or Window(self)
        win.present()


def main():
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
