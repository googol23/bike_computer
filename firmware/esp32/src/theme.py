"""Central GUI palettes in logical RGB565. Select a theme before boot."""

import settings

# Dark and debug share a palette; debug additionally shows reference swatches.
DARK = {
    "background": 0x0000,
    "text": 0xFFFF,
    "button_fill": 0x4B4F,
    "button_pressed_fill": 0x0396,
    "button_text": 0xFFFF,
    "button_disabled_fill": 0x3188,
    "button_disabled_text": 0xFFFF,
    "selected_row": 0x4208,
    "route_line": 0xFFFF,
    "route_position": 0xFF00,
    "elevation_line": 0xFFFF,
    "elevation_position": 0xFFFF,
    "map_scale": 0xFFFF,
    "navigation_arrow": 0xFFFF,
    "navigation_arrow_edge": 0x5ACB,
}

LIGHT = {
    "background": 0xFFFF,
    "text": 0x0000,
    "button_fill": 0xD6FC,
    "button_pressed_fill": 0x6CBF,
    "button_text": 0x0000,
    "button_disabled_fill": 0x9CF3,
    "button_disabled_text": 0x0000,
    "selected_row": 0xBDD7,
    "route_line": 0x2104,
    "route_position": 0xA240,
    "elevation_line": 0x2104,
    "elevation_position": 0xA240,
    "map_scale": 0x2104,
    "navigation_arrow": 0x0000,
    "navigation_arrow_edge": 0xA514,
}

PALETTES = {"dark": DARK, "light": LIGHT, "debug": DARK}
HR_ZONE_SEGMENTS = (0x8410, 0x041F, 0x07E0, 0xFD20, 0xF800)
REFERENCE_SWATCHES = (0xF800, 0x07E0, 0x001F, 0xFFFF)  # Red, green, blue, white.

# Color keys encoded in the existing navigation sprite assets, not UI colors.
ARROW_COLOR_ROLES = {
    0x0000: "background",
    0xFFFF: "navigation_arrow",
    0x5ACB: "navigation_arrow_edge",
}


def selected_mode():
    return getattr(settings, "UI_THEME", "dark")


def palette_for(mode):
    return PALETTES.get(mode, DARK)


COLORS = palette_for(selected_mode())


def button_palette(mode):
    palette = palette_for(mode)
    return (palette["button_fill"], palette["button_text"],
            palette["button_disabled_fill"], palette["button_disabled_text"])
