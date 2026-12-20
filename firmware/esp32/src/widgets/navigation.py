import asyncio
import os

from gpx.utils import distance_2d_m

from theme import COLORS

from .navigation_info import NavigationInfoWidget
from .route import RouteWidget
from .widget import Widget


class NavigationWidget(Widget):
    def __init__(self, name, x, y, w, h, async_routes=False, request_render=None):
        super().__init__(name, x, y, w, h)

        self.visible = True
        self.request_render = request_render
        self.scale = 0.1

        self.last_lat = None
        self.last_lon = None
        self._map_anchor = None

        self.streamer = None
        self.nav_streamer = None

        margin = 5

        route_panel_x = self.x
        route_panel_y = self.y
        route_panel_w = self.w // 2
        route_panel_h = self.h

        nav_info_panel_x = self.x + route_panel_w + margin
        nav_info_panel_y = self.y
        nav_info_panel_w = self.w - route_panel_w - margin
        nav_info_panel_h = route_panel_h

        self.route_widget = RouteWidget(
            "route", route_panel_x, route_panel_y, route_panel_w, route_panel_h
        )

        self.nav_info_widget = NavigationInfoWidget(
            "nav_info",
            nav_info_panel_x,
            nav_info_panel_y,
            nav_info_panel_w,
            nav_info_panel_h,
        )

        self.widgets = [self.route_widget, self.nav_info_widget]
        self.nav_info_widget.position_status = "Waiting for GPS"

        # Ensure the area is clear at least the very first the widget is drawn
        # or whenever the area is reaused by childern
        self.clear_before_render = True

        self._async_routes = async_routes
        self._route_list = None

    @property
    def route_list(self):
        if self._route_list is None:
            from .route_list import RouteListWidget

            self._route_list = RouteListWidget(
                "Route list", self.x, self.y, self.w, self.h,
                on_route_selected=self.start_navigation,
                on_route_selected_async=self.load_prepared_route if self._async_routes else None,
                on_changed=self.route_list_changed,
            )
        return self._route_list

    @property
    def preparing_route(self):
        return self._route_list is not None and self._route_list._job is not None

    def open(self):
        super().open()
        self.clear_before_render = True
        if self.last_lat is not None:
            self.route_widget.update((self.last_lat, self.last_lon))

    def start_navigation(self, route):
        print(f"[DEBUG] Starting navigation for {route.name}")
        self.load_route(route.gpx_path)

    def open_routes(self):
        self.route_list.open()
        self.dirty = True

    def touch_target(self, point):
        if self.visible and self._route_list is not None:
            return self._route_list.touch_target(point)
        return None

    def handle_touch(self, point, event_type):
        if not self.visible:
            return

        if self._route_list is not None and self._route_list.visible:
            self.route_list.handle_touch(point, event_type)
            self.route_list_changed()

    def route_list_changed(self):
        if not self.route_list.visible:
            self._mark_all_dirty()
            self.clear_before_render = True
        else:
            self.dirty = self.route_list.dirty
        if self.dirty and self.request_render is not None:
            self.request_render()

    def load_route(self, gpx_path):
        from gpx.streamer import GPXStreamer

        candidate = None
        try:
            candidate = GPXStreamer(gpx_path)
            candidate.get_next_d_km(self.last_lat, self.last_lon, self.scale)
            nav_streamer = candidate.stream_navigation()
            if self.last_lat is not None:
                nav_streamer.update_position(self.last_lat, self.last_lon)
        except Exception:
            if candidate is not None:
                candidate.rcb.close()
            raise

        self._apply_route(candidate, nav_streamer)

    async def load_prepared_route(self, route):
        from gpx.navigation import NavigationStreamer
        from gpx.streamer import GPXStreamer

        candidate = None
        steps = None
        applied = False
        try:
            candidate = GPXStreamer(route.gpx_path, cache_prepared=True)
            nav_streamer = NavigationStreamer(
                route.gpx_path, auto_build=False, load_now=False
            )
            steps = nav_streamer.read_nav_steps()
            try:
                for _ in steps:
                    await asyncio.sleep_ms(0)
            except (OSError, ValueError):
                # A subsequent selection can rebuild a corrupt navigation cache.
                try:
                    os.remove(route.cache_path[:-4] + ".sha256")
                except OSError:
                    pass
                raise
            candidate.get_next_d_km(self.last_lat, self.last_lon, self.scale)
            if self.last_lat is not None:
                nav_streamer.update_position(self.last_lat, self.last_lon)
            self._apply_route(candidate, nav_streamer)
            applied = True
        finally:
            if steps is not None:
                steps.close()
            if candidate is not None and not applied:
                candidate.rcb.close()

    def _apply_route(self, candidate, nav_streamer):
        previous = self.streamer
        self.route_widget.set_streamer(candidate)
        self.nav_info_widget.nav_streamer = nav_streamer
        position = None if self.last_lat is None else (self.last_lat, self.last_lon)
        self._map_anchor = position
        self.route_widget.update(position)
        self.nav_info_widget.update(position)
        self.streamer = candidate
        self.nav_streamer = nav_streamer

        self._mark_all_dirty()
        if previous is not None:
            previous.rcb.close()

    def _reload_visible_route(self):
        if self.streamer is None:
            return

        # Use the latest GNSS position. Before the first GNSS update,
        # get_next_d_km() starts from the beginning of the route.
        self.streamer.get_next_d_km(
            self.last_lat,
            self.last_lon,
            self.scale,
        )

        self.route_widget.project_to_screen()
        self._map_anchor = (self.last_lat, self.last_lon)
        self.route_widget.update(self._map_anchor)
        self.route_widget.dirty = True
        self.dirty = True

    def update(self, values):
        map_visible = self.visible and not (self._route_list and self._route_list.visible)
        if values is None:
            self.last_lat = self.last_lon = None
            self.nav_info_widget.position_status = "Waiting for GPS"
            self.route_widget.update(None)
        else:
            lat, lon = values
            first_fix = self.last_lat is None
            unchanged = lat == self.last_lat and lon == self.last_lon
            self.last_lat, self.last_lon = lat, lon
            self.nav_info_widget.position_status = None
            if self.nav_streamer is not None and not unchanged:
                self.nav_streamer.update_position(lat, lon)
            if map_visible:
                if (
                    self.streamer is not None
                    and self.streamer.gpx_pts
                    and not unchanged
                ):
                    end_lat, end_lon, _ = self.streamer.gpx_pts[-1]
                    anchor = self._map_anchor
                    if (
                        first_fix
                        or anchor is None
                        or distance_2d_m(lat, lon, anchor[0], anchor[1]) >= 70
                        or (
                            distance_2d_m(lat, lon, end_lat, end_lon) < 15
                            and distance_2d_m(lat, lon, anchor[0], anchor[1]) >= 25
                        )
                    ):
                        self._reload_visible_route()
                self.route_widget.update(values)
        self.nav_info_widget.update(values)
        if map_visible:
            self.dirty = (
                self.dirty or self.route_widget.dirty or self.nav_info_widget.dirty
            )

    def render(self, display):
        if not self.visible or not self.dirty:
            return

        if self._route_list is not None and self._route_list.visible:
            self.route_list.render(display)
            self.dirty = False
            return

        if self.clear_before_render:
            display.fill_rect(
                self.x,
                self.y,
                self.w,
                self.h,
                COLORS["background"],
            )

            self.clear_before_render = False

        super().render(display)
