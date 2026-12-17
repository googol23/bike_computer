import asyncio
import os

from events import EventType
from gpx.route_cache import RouteEntry, ensure_route_cache, prepare_route_steps

from .buttom import Buttom
from .route_preview import RoutePreviewWidget
from .text import TextWidget
from .widget import Widget


class RouteListWidget(Widget):
    def __init__(
        self,
        name,
        x,
        y,
        w,
        h,
        routes_folder="routes",
        on_route_selected=None,
        on_route_selected_async=None,
        on_changed=None,
    ):
        super().__init__(name, x, y, w, h)

        self.routes_folder = routes_folder
        self.on_route_selected = on_route_selected
        self.on_route_selected_async = on_route_selected_async
        self.on_changed = on_changed
        self._job = None

        self.visible = False
        self.routes: list[RouteEntry] = []

        self.selected_index = None
        self.current_page = 0

        self.background_color = 0x0000
        self.text_color = 0xFFFF

        self.font_size = 16
        self.padding = 5
        self.row_height = 56

        buttom_w = (self.w - 5 * self.padding) // 4
        buttom_h = 56
        controls_y = self.y + self.h - self.padding - buttom_h

        # Split the widget into list and preview panels.
        self.list_panel_w = (self.w - 3 * self.padding) // 2

        self.list_panel_x = self.x + self.padding
        self.list_panel_y = self.y + 26
        self.list_panel_h = controls_y - self.list_panel_y - self.padding

        preview_panel_x = self.x + 2 * self.padding + self.list_panel_w

        preview_panel_y = self.y

        preview_panel_w = self.w - self.list_panel_w - 3 * self.padding

        preview_panel_h = controls_y - preview_panel_y - self.padding

        self.route_preview = RoutePreviewWidget(
            "Route preview",
            preview_panel_x,
            preview_panel_y,
            preview_panel_w,
            preview_panel_h,
        )

        self.routes_loaded = False
        self.dirty = True

        self.button_prev = Buttom(
            "ButtonPrevious",
            self.x + self.padding,
            controls_y,
            buttom_w,
            buttom_h,
            on_push=self.previous_page,
            text="Prev",
            color=0x4208,
            text_padding=0,
        )

        self.button_next = Buttom(
            "ButtonNext",
            self.x + 2 * self.padding + buttom_w,
            controls_y,
            buttom_w,
            buttom_h,
            on_push=self.next_page,
            text="Next",
            color=0x4208,
            text_padding=0,
        )

        self.button_load = Buttom(
            "ButtomLoadRoute",
            self.x + 3 * self.padding + 2 * buttom_w,
            controls_y,
            buttom_w,
            buttom_h,
            on_push=self._start_selected,
            text="Go",
            color=0x4208,
            text_padding=0,
        )

        self.button_exit = Buttom(
            "ButtomExit",
            self.x + 4 * self.padding + 3 * buttom_w,
            controls_y,
            buttom_w,
            buttom_h,
            on_push=self.dismiss,
            text="Back",
            color=0x4208,
            text_padding=0,
        )

        self.page_index = TextWidget(
            "PageIndex",
            self.list_panel_x,
            self.y,
            self.list_panel_w,
            26,
            f"{self.current_page + 1}/{self.page_count()}",
            font_size=16,
            align="center",
        )

        self.widgets = [
            self.button_prev,
            self.button_next,
            self.page_index,
            self.route_preview,
            self.button_load,
            self.button_exit,
        ]

    def routes_per_page(self):
        return max(1, self.list_panel_h // self.row_height)

    def page_count(self):
        rows = self.routes_per_page()

        if not self.routes:
            return 0

        return (len(self.routes) + rows - 1) // rows

    def get_item_at_point(self, point):
        if point is None:
            return None

        px, py = point

        # Touch must be inside the drawn row rectangle.
        rows_per_page = self.routes_per_page()
        if not (
            self.list_panel_x
            <= px
            < self.list_panel_x + self.list_panel_w - 2 * self.padding
            and self.list_panel_y
            <= py
            < self.list_panel_y
            + min(self.list_panel_h, rows_per_page * self.row_height)
        ):
            return None

        row = (py - self.list_panel_y) // self.row_height

        if row < 0 or row >= rows_per_page:
            return None

        index = self.current_page * rows_per_page + row

        if index < 0 or index >= len(self.routes):
            return None

        return index

    def select_route(self, index):
        route = self.routes[index]
        self.selected_index = None

        print("RouteListWidget: selected route", index, route.name)

        try:
            if route.metadata is None:
                route.metadata = ensure_route_cache(route)

            if route.metadata is None:
                print("Could not load route:", route.name)
                self.route_preview.show_error(
                    "Route unavailable\nCheck GPX/cache\nChoose another route"
                )
                return

            if not self.route_preview.set_route(
                route_name=route.name,
                route_info=route.metadata,
                cache_path=route.cache_path,
            ):
                return
        except Exception as e:
            print("Route selection failed:", route.name, type(e).__name__, e)
            self.route_preview.show_error(
                "Route unavailable\nCheck GPX/cache\nChoose another route"
            )
            return

        self.selected_index = index

    def touch_target(self, point):
        if not self.visible or not self.contains_point(point):
            return None
        if self._job is not None:
            return self.button_exit.touch_target(point)
        button = super().touch_target(point)
        if button is not None:
            return button
        index = self.get_item_at_point(point)
        return self.routes[index] if index is not None else None

    def handle_touch(self, point, event_type):
        if event_type != EventType.SINGLE_TAP:
            return
        target = self.touch_target(point)
        if isinstance(target, Buttom):
            target.handle_touch(point, event_type)
        elif target is not None:
            index = self.get_item_at_point(point)
            if self.on_route_selected_async is not None:
                self._start_job(index, False)
            else:
                self.select_route(index)
                self._mark_all_dirty()
        self._changed()

    def _changed(self):
        if self.on_changed is not None:
            self.on_changed()

    def dismiss(self):
        if self._job is not None:
            self._job.cancel()
        self.close()
        self._changed()

    def _start_selected(self):
        if self.on_route_selected_async is None:
            self.load_selected_route()
        elif self.selected_index is not None:
            self._start_job(self.selected_index, True)

    def _start_job(self, index, load):
        if self._job is not None:
            return
        self.selected_index = None
        self.route_preview.show_error(
            "Starting route..." if load else "Preparing route..."
        )
        self._mark_all_dirty()
        self._job = asyncio.create_task(self._run_job(index, load))

    async def _run_job(self, index, load):
        route = self.routes[index]
        steps = None
        try:
            # Give the HUD, which alone writes to the panel, time to show feedback.
            await asyncio.sleep_ms(40)
            if load:
                await self.on_route_selected_async(route)
                self.close()
            else:
                steps = prepare_route_steps(route)
                for _ in steps:
                    await asyncio.sleep_ms(0)
                if route.metadata is None:
                    raise ValueError("Route metadata unavailable")
                if self.route_preview.set_route(
                    route.name, route.metadata, route.cache_path, max_samples=384
                ):
                    self.selected_index = index
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print("Route preparation failed:", route.name, exc)
            self.route_preview.show_error(
                "Could not start route\nCheck GPX/cache"
                if load
                else "Route unavailable\nCheck GPX/cache"
            )
        finally:
            if steps is not None:
                steps.close()
            self._job = None
            self._mark_all_dirty()
            self._changed()

    def load_selected_route(self):
        if self.selected_index is None:
            print("[DEBUG] RouteListWidget: no route selected")
            return

        if not 0 <= self.selected_index < len(self.routes):
            print("[DEBUG] RouteListWidget: invalid selected route")
            return

        route = self.routes[self.selected_index]

        try:
            if self.on_route_selected is not None:
                self.on_route_selected(route)
        except Exception as e:
            print("Route load failed:", route.name, type(e).__name__, e)
            self.route_preview.show_error(
                "Could not start route\nCheck GPX/cache\nChoose another route"
            )
            self._mark_all_dirty()
            return

        self.close()

    def next_page(self):
        page_count = self.page_count()

        if page_count == 0:
            print("RouteListWidget: no pages available")
            return

        self.current_page = (self.current_page + 1) % page_count

        self.selected_index = None
        self.route_preview.clear()

        self.dirty = True
        self.route_preview.dirty = True

        self.page_index.set_text(f"{self.current_page + 1}/{self.page_count()}")

        print(
            "RouteListWidget: page",
            self.current_page + 1,
            "of",
            page_count,
        )

    def previous_page(self):
        page_count = self.page_count()

        if page_count == 0:
            print("RouteListWidget: no pages available")
            return

        self.current_page = (self.current_page - 1) % page_count

        self.selected_index = None
        self.route_preview.clear()

        self.dirty = True
        self.route_preview.dirty = True

        self.page_index.set_text(f"{self.current_page + 1}/{self.page_count()}")

        print(
            "RouteListWidget: page",
            self.current_page + 1,
            "of",
            page_count,
        )

    def load_routes(self):
        self.routes = []

        try:
            filenames = os.listdir(self.routes_folder)
        except Exception as e:
            print("Failed to list routes:", e)
            self.routes_loaded = True
            return

        for filename in filenames:
            if not filename.endswith(".gpx"):
                continue

            route_name = filename[:-4]

            route = RouteEntry(
                name=route_name,
                gpx_path=self.routes_folder + "/" + filename,
                cache_path="/cache/routes/" + route_name + ".bin",
            )

            self.routes.append(route)

        self.routes.sort(key=lambda route: route.name.lower())

        self.routes_loaded = True
        self.dirty = True

    def reload_routes(self):
        self.routes.clear()
        self.load_routes()

    def open(self):
        if not self.routes_loaded:
            self.load_routes()

        self.visible = True
        if self._job is None and self.selected_index is None:
            self.route_preview.clear()
        self.page_index.set_text(f"{self.current_page + 1}/{max(1, self.page_count())}")
        self._mark_all_dirty()

    def refresh_routes(self):
        self.routes = []
        self.routes_loaded = False
        self.selected_index = None

        self.load_routes()

        self.dirty = True

    def close(self):
        self.visible = False
        self.dirty = False

    def toggle(self):
        if self.visible:
            self.close()
        else:
            self.open()

    def render(self, display):
        if not self.visible or not self.dirty:
            return

        display.fill_rect(self.x, self.y, self.w, self.h, self.background_color)
        # A panel clear invalidates its children, not just the changed row.
        self._mark_all_dirty()
        self.button_load.enabled = self.selected_index is not None and self._job is None
        self.button_prev.enabled = self.button_next.enabled = (
            self.page_count() > 1 and self._job is None
        )

        route_count = len(self.routes)

        if route_count == 0:
            print(
                "RouteListWidget: no routes found in",
                self.routes_folder,
            )

            display.text(
                self.list_panel_x,
                self.list_panel_y,
                self.list_panel_w - 2 * self.padding,
                self.row_height,
                "No routes found",
                self.text_color,
                bg=self.background_color,
                font_size=self.font_size,
            )

            super().render(display)
            self.dirty = False
            return

        rows_per_page = self.routes_per_page()
        page_count = self.page_count()

        if self.current_page >= page_count:
            self.current_page = page_count - 1

        start_index = self.current_page * rows_per_page

        end_index = min(
            start_index + rows_per_page,
            route_count,
        )

        print(
            "RouteListWidget: rendering page",
            self.current_page + 1,
            "of",
            page_count,
            "routes",
            start_index,
            "to",
            end_index - 1,
        )

        y = self.list_panel_y

        for index in range(
            start_index,
            end_index,
        ):
            row_color = (
                0x4208 if index == self.selected_index else self.background_color
            )
            display.fill_rect(
                self.list_panel_x,
                y,
                self.list_panel_w - 2 * self.padding,
                self.row_height - 2,
                row_color,
            )
            display.text(
                self.x + self.padding,
                y,
                self.list_panel_w - 2 * self.padding,
                self.row_height,
                self.routes[index].name,
                self.text_color,
                bg=row_color,
                font_size=self.font_size,
            )

            y += self.row_height

        # Buttons and preview render after the list.
        self.button_prev.dirty = True
        self.button_next.dirty = True

        super().render(display)

        self.dirty = False
