import re
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import GLib, Gtk

from oomox_gui.color import convert_gdk_to_theme_color
from oomox_gui.config import DEFAULT_ENCODING
from oomox_gui.i18n import translate
from oomox_gui.plugin_api import OomoxImportPlugin

if TYPE_CHECKING:
    from typing import Final

    from oomox_gui.theme_file import ThemeT


COLOR_NAMES: "Final" = {
    "BG": ("theme_bg_color", "bg_color"),
    "FG": ("theme_fg_color", "fg_color"),
    "TXT_BG": ("theme_base_color", "base_color"),
    "TXT_FG": ("theme_text_color", "text_color"),
    "SEL_BG": ("theme_selected_bg_color", "selected_bg_color"),
    "SEL_FG": ("theme_selected_fg_color", "selected_fg_color"),
    "HDR_BG": ("titlebar_bg_focused", "headerbar_bg_color"),
    "HDR_FG": ("titlebar_fg_focused", "headerbar_fg_color"),
    "BTN_BG": ("button_bg_color",),
    "BTN_FG": ("button_fg_color",),
    "HDR_BTN_BG": ("header_button_bg_color",),
    "HDR_BTN_FG": ("header_button_fg_color",),
    "MENU_BG": ("menu_bg_color",),
    "MENU_FG": ("menu_fg_color",),
    "WM_BORDER_FOCUS": ("wm_border_focused",),
    "WM_BORDER_UNFOCUS": ("wm_border_unfocused",),
}


def _widget_rules(css: str) -> str:
    # Only pass flat rules for solid colors to GTK. In particular, never
    # follow imports or load background images from a selected file.
    rules = []
    for block in css.split("}"):
        head, _, body = block.rpartition("{")
        selector = head.rpartition(";")[2].strip()
        if not selector or "@" in selector:
            continue
        declarations = []
        for declaration in body.split(";"):
            key, _, value = declaration.partition(":")
            key = key.strip()
            if key == "background":
                if "url(" in value or "gradient(" in value:
                    continue
                key = "background-color"
            if key in {"color", "background-color"} and re.fullmatch(r"[\w\s@#(),.%-]+", value):
                declarations.append(f"{key}: {value};")
        if declarations:
            rules.append(f"{selector} {{ {' '.join(declarations)} }}")
    return "\n".join(rules)


def _sample_widgets(colorscheme: "ThemeT", palette: str, rules: str) -> None:
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(f"{palette}\n{rules}".encode(DEFAULT_ENCODING))
    except GLib.Error:
        return

    # Mask the desktop theme so an unset property stays distinguishable
    # from one supplied by the selected stylesheet.
    reset = Gtk.CssProvider()
    reset.load_from_data(b"* { color: transparent; background-color: transparent; }")
    window = Gtk.Window()
    try:
        header = Gtk.HeaderBar()
        window.set_titlebar(header)
        header_button = Gtk.Button()
        header.add(header_button)
        box = Gtk.Box()
        window.add(box)
        entry = Gtk.Entry()
        button = Gtk.Button()
        row = Gtk.ListBoxRow()
        box.add(entry)
        box.add(button)
        rows = Gtk.ListBox()
        rows.add(row)
        box.add(rows)

        for widget, prefix in (
            (window, ""), (header, "HDR_"), (header_button, "HDR_BTN_"),
            (entry, "TXT_"), (button, "BTN_"), (row, "SEL_"),
        ):
            context = widget.get_style_context()
            context.add_provider(reset, Gtk.STYLE_PROVIDER_PRIORITY_USER - 1)
            context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            state = Gtk.StateFlags.SELECTED if widget is row else Gtk.StateFlags.NORMAL
            for suffix, color in (
                ("BG", context.get_background_color(state)),
                ("FG", context.get_color(state)),
            ):
                if color.alpha > 0:
                    colorscheme.setdefault(prefix + suffix, convert_gdk_to_theme_color(color))
    finally:
        window.destroy()


class Plugin(OomoxImportPlugin):

    name = "import_gtk"
    display_name = "GTK 3"
    import_text = translate("Colors from GTK 3 CSS")
    import_as_colorscheme = True

    def read_colorscheme_from_path(self, preset_path: str) -> "ThemeT":
        stylesheet = Path(preset_path).read_text(encoding=DEFAULT_ENCODING)
        css = re.sub(r"/\*.*?\*/", "", stylesheet, flags=re.DOTALL)

        # Let GTK resolve aliases and color expressions without loading
        # @import rules, images or unrelated widget styles.
        definitions = re.findall(r"@define-color\s+([\w-]+)\s+([^;{}]+);", css)
        rules = _widget_rules(css)
        # An unresolved reference would otherwise pick up the desktop's
        # definition of the same name, e.g. when colors.css is missing.
        declared = {name for name, _value in definitions}
        references = set(re.findall(r"@([\w-]+)", rules))
        for _, value in definitions:
            references.update(re.findall(r"@([\w-]+)", value))
        definitions.extend((name, "transparent") for name in references - declared)
        palette = "\n".join(f"@define-color {name} {value};" for name, value in definitions)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(palette.encode(DEFAULT_ENCODING))
        except GLib.Error:
            return {}

        context = Gtk.StyleContext()
        context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        colorscheme: ThemeT = {}
        for key, names in COLOR_NAMES.items():
            for name in names:
                if name in declared:
                    found, color = context.lookup_color(name)
                    if found and color.alpha > 0:
                        colorscheme[key] = convert_gdk_to_theme_color(color)
                        break
        if rules:
            _sample_widgets(colorscheme, palette, rules)
        if not {"BG", "FG"}.issubset(colorscheme):
            return {}
        # Header colors fall back to menu colors before the menu is parsed.
        colorscheme.setdefault("MENU_BG", colorscheme["BG"])
        colorscheme.setdefault("MENU_FG", colorscheme["FG"])
        return colorscheme
