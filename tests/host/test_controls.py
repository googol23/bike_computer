"""CPython checks for touch controls without a display or recorder hardware."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

import settings
from events import EventType
from theme import COLORS, LIGHT, REFERENCE_SWATCHES, button_palette
from gpx.route_recorder import RouteRecorder
from hud import Hud
from widgets.buttom import Buttom
from widgets.buttom_bar import ButtomBar
from widgets.navigation import NavigationWidget
from widgets.route_list import RouteListWidget
from widgets.route_recorder import RouteRecorderWidget


class FakeDisplay:
    def __init__(self):
        self.rects = []
        self.labels = []
        self.text_backgrounds = []

    def fill_rect(self, *args):
        self.rects.append(args)

    def text_width(self, text, font_size=30):
        return len(text) * font_size // 2

    def text(self, x, y, w, h, text, color, **kwargs):
        self.labels.append((x, y, w, h, text, color))
        self.text_backgrounds.append(kwargs.get("bg"))


class FakeRecorder:
    def __init__(self):
        self.state = RouteRecorder.READY
        self.has_points = False
        self.calls = []

    def start(self):
        self.calls.append("start")
        if self.state != RouteRecorder.READY:
            return False
        self.state = RouteRecorder.RECORDING
        return True

    def pause(self):
        self.calls.append("pause")
        self.state = RouteRecorder.PAUSED
        return True

    def resume(self):
        self.calls.append("resume")
        self.state = RouteRecorder.RECORDING
        return True

    def stop(self):
        self.calls.append("stop")
        self.state = RouteRecorder.STOPPED
        return True

    def save(self):
        self.calls.append("save")
        self.state = RouteRecorder.SAVED
        return True


class ControlTests(unittest.TestCase):
    def test_button_only_dispatches_single_tap(self):
        pushed = []
        button = Buttom("tap", 20, 30, 80, 40, on_push=lambda: pushed.append(True))
        for event in (
            None,
            EventType.DOUBLE_TAP,
            EventType.LONG_PRESS,
            EventType.SWIPE,
        ):
            button.handle_touch((30, 40), event)
        button.handle_touch(None, EventType.SINGLE_TAP)
        button.handle_touch((19, 40), EventType.SINGLE_TAP)
        self.assertEqual(pushed, [])
        button.handle_touch((30, 40), EventType.SINGLE_TAP)
        self.assertEqual(pushed, [True])

    def test_rounded_button_preserves_corners_label_and_hit_target(self):
        pushed = Mock()
        button = Buttom("round", 5, 10, 100, 56, on_push=pushed, text="Ride")
        for enabled, color in ((True, 0x4B4F), (False, 0x3188)):
            button.enabled = enabled
            display = FakeDisplay()
            button.render(display)
            painted = {
                (px, py)
                for x, y, w, h, fill in display.rects
                for px in range(x, x + w)
                for py in range(y, y + h)
                if fill == color
            }
            for corner in ((5, 10), (104, 10), (5, 65), (104, 65)):
                self.assertNotIn(corner, painted)
            for edge in ((5, 38), (104, 38), (55, 10), (55, 65)):
                self.assertIn(edge, painted)
            self.assertEqual(painted, {(109 - x, 75 - y) for x, y in painted})
            x, y, w, h, label, _ = display.labels[0]
            self.assertEqual(label, "Ride")
            self.assertTrue(all((px, py) in painted for px in range(x, x + w)
                                for py in range(y, y + h)))
            button.handle_touch((5, 10), EventType.SINGLE_TAP)
        pushed.assert_called_once()

    def test_button_theme_reference_order_and_light_text(self):
        for mode in ("dark", "light", "debug", "unknown"):
            with patch.object(settings, "UI_THEME", mode):
                button = Buttom("theme", 5, 10, 100, 56, text="Routes")
            display = FakeDisplay()
            button.render(display)
            self.assertEqual(display.rects[0][-1], button_palette(mode)[0])
            self.assertEqual(display.labels[0][-1], button_palette(mode)[1])
            if mode == "debug":
                self.assertEqual(tuple(rect[-1] for rect in display.rects[-4:]),
                                 REFERENCE_SWATCHES)
                self.assertEqual([rect[0] for rect in display.rects[-4:]],
                                 [17, 36, 55, 74])
            else:
                self.assertFalse(any(rect[-1] in REFERENCE_SWATCHES for rect in display.rects))

    def test_light_theme_recorder_surface_and_message(self):
        with patch.dict(COLORS, LIGHT), patch.object(settings, "UI_THEME", "light"):
            recorder = RouteRecorderWidget("recorder", 5, 174, 310, 208,
                                           recorder=FakeRecorder(), can_record=False)
            display = FakeDisplay()
            recorder.open()
            recorder.render(display)
        self.assertEqual(display.rects[0][-1], LIGHT["background"])
        message = next(i for i, label in enumerate(display.labels)
                       if label[4] == "GNSS required to record")
        self.assertEqual(display.labels[message][-1], LIGHT["text"])
        self.assertEqual(display.text_backgrounds[message], LIGHT["background"])

    def test_bar_layout_and_text_follow_button_bounds(self):
        with patch.object(settings, "UI_THEME", "dark"):
            buttons = [
                Buttom(label, 0, 0, 1, 1, color=0x4208, text=label)
                for label in ("Start", "Pause", "Stop", "Save")
            ]
        bar = ButtomBar("controls", 30, 40, 320, 100, buttons=buttons)
        display = FakeDisplay()
        bar.render(display)
        for button in buttons:
            inset = (button.h - button.text.h) // 2
            self.assertGreater(inset, 0)
            self.assertLessEqual(inset, 12)
            self.assertEqual(
                (button.text.x, button.text.y, button.text.w),
                (button.x, button.y + inset, button.w),
            )
            label = next(item for item in display.labels if item[4] == button.text.text)
            self.assertTrue(button.x <= label[0] < button.x + button.w)
            self.assertTrue(button.y <= label[1] < button.y + button.h)
            self.assertEqual(label[5], 0xFFFF)
        self.assertEqual(len(set((b.x, b.y) for b in buttons)), 4)
        self.assertTrue(all(rect[-1] == 0x4208 for rect in display.rects))
        bar.set_layout("vertical")
        display = FakeDisplay()
        bar.render(display)
        self.assertEqual(len(set(b.x for b in buttons)), 1)
        self.assertEqual(len(set(b.y for b in buttons)), 4)
        for button in buttons:
            inset = (button.h - button.text.h) // 2
            self.assertEqual(inset, 0)  # This compact layout leaves no room around the label.
            self.assertEqual(
                (button.text.x, button.text.y, button.text.w),
                (button.x, button.y + inset, button.w),
            )

    def test_nested_button_feedback_does_not_render_modal_or_hidden_button(self):
        display = FakeDisplay()
        hud = Hud(display)
        with patch.object(RouteListWidget, "load_routes"):
            picker = RouteListWidget("routes", 5, 174, 310, 208)
            picker.open()
        hud.modal = picker
        back = picker.button_exit
        point = (back.x + 1, back.y + 1)
        self.assertIs(hud.touch_target(point), back)
        self.assertTrue(hud.set_button_pressed(back, point, True))
        hud.render()
        self.assertEqual(display.rects[0][-1], back.pressed_color)
        self.assertEqual([label[4] for label in display.labels], ["Back"])
        display.rects.clear()
        self.assertTrue(hud.set_button_pressed(back, point, False))
        picker.dismiss()
        hud.render()
        self.assertEqual(display.rects, [])

    def test_route_rows_match_drawn_bounds_on_each_page(self):
        with patch.object(RouteListWidget, "load_routes"):
            widget = RouteListWidget("routes", 35, 45, 320, 300)
        widget.routes = [
            SimpleNamespace(name=f"route {i}", metadata={}, cache_path=None)
            for i in range(widget.routes_per_page() + 1)
        ]
        widget.routes_loaded = True
        widget.open()
        display = FakeDisplay()
        widget.render(display)
        rows = widget.routes_per_page()
        self.assertGreater(rows, 1)
        self.assertTrue(
            {"Prev", "Next", "Go", "Back"}.issubset(
                {label[4] for label in display.labels}
            )
        )
        drawn = [label for label in display.labels if label[4].startswith("route ")]
        self.assertEqual(len(drawn), rows)
        for row, label in enumerate(drawn):
            self.assertEqual(label[1], widget.list_panel_y + row * widget.row_height)
            self.assertEqual(
                widget.get_item_at_point((widget.list_panel_x, label[1])), row
            )
            self.assertEqual(
                widget.get_item_at_point(
                    (
                        label[0] + label[2] - 1,
                        label[1] + widget.row_height - 1,
                    )
                ),
                row,
            )
        self.assertIsNone(
            widget.get_item_at_point((widget.list_panel_x, widget.list_panel_y - 1))
        )
        self.assertIsNone(
            widget.get_item_at_point((widget.list_panel_x - 1, widget.list_panel_y))
        )
        self.assertIsNone(
            widget.get_item_at_point(
                (
                    widget.list_panel_x + widget.list_panel_w - 2 * widget.padding,
                    widget.list_panel_y,
                )
            )
        )
        self.assertIsNone(
            widget.get_item_at_point(
                (widget.list_panel_x, widget.list_panel_y + rows * widget.row_height)
            )
        )
        self.assertIsNone(
            widget.get_item_at_point((widget.list_panel_x, widget.button_prev.y))
        )
        buttons = (
            widget.button_prev,
            widget.button_next,
            widget.button_load,
            widget.button_exit,
        )
        for left, right in zip(buttons, buttons[1:]):
            self.assertLess(left.x + left.w, right.x)
        self.assertTrue(all(b.w >= 56 and b.h >= 56 for b in buttons))
        widget.next_page()
        self.assertEqual(
            widget.get_item_at_point((widget.list_panel_x, widget.list_panel_y)), rows
        )
        self.assertIsNone(
            widget.get_item_at_point(
                (widget.list_panel_x, widget.list_panel_y + widget.row_height)
            )
        )
        widget.render(display)
        self.assertEqual(
            [label[4] for label in display.labels if label[4].startswith("route ")][-1],
            f"route {rows}",
        )

    def test_failed_cache_selection_clears_index_and_shows_error(self):
        with patch.object(RouteListWidget, "load_routes"):
            widget = RouteListWidget("routes", 35, 45, 320, 300)
        widget.routes_loaded = True
        widget.routes = [
            SimpleNamespace(
                name="missing",
                gpx_path="missing.gpx",
                cache_path="missing.bin",
                metadata=None,
            )
        ]
        widget.open()
        point = (widget.list_panel_x, widget.list_panel_y)
        for failure in (None, ValueError("corrupt GPX")):
            widget.selected_index = 0
            with patch(
                "widgets.route_list.ensure_route_cache",
                side_effect=([failure] if failure is None else failure),
            ):
                widget.handle_touch(point, EventType.SINGLE_TAP)
            self.assertIsNone(widget.selected_index)
            self.assertTrue(widget.visible)
            display = FakeDisplay()
            widget.render(display)
            self.assertTrue(
                any("Check GPX/cache" in label[4] for label in display.labels)
            )
            self.assertFalse(
                any(label[4] == "Select a route" for label in display.labels)
            )
            self.assertEqual(widget.route_preview.preview_points, [])
            widget.load_selected_route()
            self.assertTrue(widget.visible)

    def test_corrupt_preview_cache_rejects_selection_and_can_recover(self):
        with patch.object(RouteListWidget, "load_routes"):
            widget = RouteListWidget("routes", 35, 45, 320, 300)
        widget.routes_loaded = True
        widget.routes = [SimpleNamespace(name="bad", cache_path="bad.bin", metadata={})]
        widget.open()
        with patch(
            "widgets.route_preview.RouteCacheBinary",
            side_effect=ValueError("bad cache"),
        ):
            widget.handle_touch(
                (widget.list_panel_x, widget.list_panel_y), EventType.SINGLE_TAP
            )
        self.assertIsNone(widget.selected_index)
        display = FakeDisplay()
        widget.render(display)
        self.assertTrue(
            any("Preview unavailable" in label[4] for label in display.labels)
        )
        widget.routes[0].cache_path = None
        widget.handle_touch(
            (widget.list_panel_x, widget.list_panel_y), EventType.SINGLE_TAP
        )
        self.assertEqual(widget.selected_index, 0)
        self.assertIsNone(widget.route_preview.error_message)

    def test_navigation_failed_load_keeps_previous_route_and_closes_candidate(self):
        with patch.object(RouteListWidget, "load_routes"):
            navigation = NavigationWidget("nav", 0, 0, 320, 300)
        previous = Mock()
        previous_nav = object()
        navigation.streamer = previous
        navigation.nav_streamer = previous_nav
        navigation.route_widget.streamer = previous
        navigation.nav_info_widget.nav_streamer = previous_nav

        with patch(
            "widgets.navigation.GPXStreamer", side_effect=OSError("missing GPX")
        ):
            with self.assertRaisesRegex(OSError, "missing GPX"):
                navigation.load_route("missing.gpx")
        candidate = Mock()
        candidate.get_next_d_km.side_effect = ValueError("corrupt GPX")
        with patch("widgets.navigation.GPXStreamer", return_value=candidate):
            with self.assertRaisesRegex(ValueError, "corrupt GPX"):
                navigation.load_route("corrupt.gpx")
        candidate.rcb.close.assert_called_once_with()
        candidate = Mock()
        candidate.stream_navigation.side_effect = ValueError("corrupt navigation")
        with patch("widgets.navigation.GPXStreamer", return_value=candidate):
            with self.assertRaisesRegex(ValueError, "corrupt navigation"):
                navigation.load_route("corrupt-nav.gpx")
        candidate.rcb.close.assert_called_once_with()
        previous.rcb.close.assert_not_called()
        self.assertIs(navigation.streamer, previous)
        self.assertIs(navigation.nav_streamer, previous_nav)
        self.assertIs(navigation.route_widget.streamer, previous)

        self.assertIs(navigation.nav_info_widget.nav_streamer, previous_nav)

    def test_callback_failure_logs_and_keeps_route_list_and_previous_route(self):
        with patch.object(RouteListWidget, "load_routes"):
            navigation = NavigationWidget("nav", 20, 30, 320, 300)
        previous = Mock()
        navigation.streamer = previous
        navigation.route_widget.streamer = previous
        route_list = navigation.route_list
        route_list.routes_loaded = True
        route_list.routes = [
            SimpleNamespace(
                name="broken", gpx_path="broken.gpx", cache_path=None, metadata={}
            )
        ]
        route_list.open()
        route_list.handle_touch(
            (route_list.list_panel_x, route_list.list_panel_y), EventType.SINGLE_TAP
        )
        self.assertEqual(route_list.selected_index, 0)
        with patch(
            "widgets.navigation.GPXStreamer", side_effect=OSError("GPX missing")
        ):
            with patch("builtins.print") as log:
                route_list.load_selected_route()
        self.assertTrue(
            any(
                "Route load failed:" in str(call) and "GPX missing" in str(call)
                for call in log.call_args_list
            )
        )
        self.assertTrue(route_list.visible)
        self.assertIs(navigation.streamer, previous)
        previous.rcb.close.assert_not_called()
        display = FakeDisplay()
        route_list.render(display)
        self.assertTrue(
            any("Could not start route" in label[4] for label in display.labels)
        )
        self.assertTrue(any("Check GPX/cache" in label[4] for label in display.labels))

    def test_recorder_controls_render_and_dispatch_taps_only(self):
        recorder = FakeRecorder()
        widget = RouteRecorderWidget("recorder", 20, 30, 320, 250, recorder)
        widget.open()
        display = FakeDisplay()
        widget.render(display)
        self.assertEqual(
            [label[4] for label in display.labels],
            ["Recorder: READY", "Start", "Pause", "Stop", "Save"],
        )
        buttons = (
            widget.buttom_start,
            widget.buttom_pause,
            widget.buttom_stop,
            widget.buttom_save,
        )
        for button in buttons:
            point = (button.x + button.w // 2, button.y + button.h // 2)
            widget.handle_touch(point, EventType.DOUBLE_TAP)
            widget.handle_touch(point, EventType.LONG_PRESS)
        self.assertEqual(recorder.calls, [])

        def tap(button):
            widget.handle_touch(
                (button.x + button.w // 2, button.y + button.h // 2),
                EventType.SINGLE_TAP,
            )

        tap(widget.buttom_start)
        tap(widget.buttom_pause)
        self.assertEqual(widget.buttom_pause.text.text, "Resume")
        display = FakeDisplay()
        widget.render(display)
        self.assertIn("Resume", [label[4] for label in display.labels])
        self.assertIn("Recorder: PAUSED", [label[4] for label in display.labels])
        tap(widget.buttom_pause)
        self.assertEqual(widget.buttom_pause.text.text, "Pause")
        recorder.has_points = True
        tap(widget.buttom_stop)
        tap(widget.buttom_save)
        self.assertEqual(recorder.calls, ["start", "pause", "resume", "stop", "save"])


if __name__ == "__main__":
    unittest.main()
