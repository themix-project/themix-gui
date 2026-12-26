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
        palette = "\n".join(f"@define-color {name} {value};" for name, value in definitions)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(palette.encode(DEFAULT_ENCODING))
        except GLib.Error:
            return {}

        context = Gtk.StyleContext()
        context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        # The context also knows the desktop theme's own named colors.
        declared = {name for name, _value in definitions}
        colorscheme: ThemeT = {}
        for key, names in COLOR_NAMES.items():
            for name in names:
                if name in declared:
                    found, color = context.lookup_color(name)
                    if found:
                        colorscheme[key] = convert_gdk_to_theme_color(color)
                        break
        if not {"BG", "FG"}.issubset(colorscheme):
            return {}
        # Header colors fall back to menu colors before the menu is parsed.
        colorscheme.setdefault("MENU_BG", colorscheme["BG"])
        colorscheme.setdefault("MENU_FG", colorscheme["FG"])
        return colorscheme
