from events import EventType
from gpx.navigation import NavigationStreamer
from gpx.route_cache import RouteEntry
from gpx.streamer import GPXStreamer
from gpx.utils import distance_2d_m

from .elevation import ElevationWidget
from .navigation_info import NavigationInfoWidget
from .route import RouteWidget
from .route_list import RouteListWidget
from .widget import Widget


class NavigationWidget(Widget):
    ROUTE_SCALES_KM = (0.05, 0.1, 0.5)

    def __init__(self, name, x, y, w, h):
        super().__init__(name, x, y, w, h)

        self.visible = True
        self.scale_index = 0
        self.scale = self.ROUTE_SCALES_KM[self.scale_index]

        self.last_lat = None
        self.last_lon = None

        self.streamer: GPXStreamer | None = None
        self.nav_streamer: NavigationStreamer | None = None

        margin = 5

        elevation_panel_x = self.x
        elevation_panel_y = self.y
        elevation_panel_w = self.w
        elevation_panel_h = 60

        route_panel_x = self.x
        route_panel_y = self.y + elevation_panel_h + margin
        route_panel_w = self.w // 2
        route_panel_h = self.h - elevation_panel_h - 2 * margin

        nav_info_panel_x = self.x + route_panel_w + margin
        nav_info_panel_y = self.y + elevation_panel_h + margin
        nav_info_panel_w = self.w - route_panel_w - margin
        nav_info_panel_h = route_panel_h

        self.elevation_widget = ElevationWidget(
            "elv",
            elevation_panel_x,
            elevation_panel_y,
            elevation_panel_w,
            elevation_panel_h,
        )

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

        self.widgets = [
            self.elevation_widget,
            self.route_widget,
            self.nav_info_widget,
        ]

        # Ensure the area is clear at least the very first the widget is drawn
        # or whenever the area is reaused by childern
        self.clear_before_render = True

        self.route_list = RouteListWidget(
            "Route list",
            x,
            y,
            w,
            h,
            on_route_selected=self.start_navigation,
        )

    def open(self):
        super().open()
        self.clear_before_render = True

    def start_navigation(self, route: RouteEntry):
        print(f"[DEBUG] Starting navigation for {route.name}")
        self.load_route(route.gpx_path)

    def handle_touch(self, point: tuple[int, int], event_type: EventType | None):
        if not self.visible:
            return

        if self.route_list.visible:
            print("[DEBUG] Passing touch to route list")
            self.route_list.handle_touch(point, event_type)

            if self.route_list.dirty:
                self.dirty = True

            if not self.route_list.visible:
                # Change of visibility state indicates close buttom was pressed
                print("[DEBUG] Redrawing navigation after closing route list")
                self._mark_all_dirty()
                self.clear_before_render = True

            return

        if event_type == EventType.SINGLE_TAP and self.route_widget.contains_point(
            point
        ):
            self.scale_index = (self.scale_index + 1) % len(self.ROUTE_SCALES_KM)

            self.scale = self.ROUTE_SCALES_KM[self.scale_index]

            print(f"[DEBUG] Route scale changed to: {int(self.scale * 1000)} m")

            self._reload_visible_route()

        elif event_type == EventType.LONG_PRESS:
            if not self.route_list.visible:
                print(
                    f"[DEBUG] RouteList visibility changed to {self.route_list.visible}"
                )
                self.dirty = True
                self.route_list._mark_all_dirty()
                return self.route_list.open()

    def load_route(self, gpx_path):
        candidate = None
        try:
            candidate = GPXStreamer(gpx_path)
            candidate.get_next_d_km(self.last_lat, self.last_lon, self.scale)
            candidate.get_elevation_profile()
            nav_streamer = candidate.stream_navigation()
        except Exception:
            if candidate is not None:
                candidate.rcb.close()
            raise

        previous = self.streamer
        self.route_widget.set_streamer(candidate)
        self.elevation_widget.set_streamer(candidate)
        self.nav_info_widget.nav_streamer = nav_streamer
        self.nav_info_widget.update(None)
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
        self.elevation_widget.project_to_screen()

        if self.last_lat is not None and self.last_lon is not None:
            self.route_widget.update((self.last_lat, self.last_lon))
            self.elevation_widget.update((self.last_lat, self.last_lon))

        self.route_widget.dirty = True
        self.elevation_widget.dirty = True
        self.dirty = True

    def update(self, values):
        if values is None:
            return

        lat, lon = values

        self.last_lat = lat
        self.last_lon = lon

        self.route_widget.update((lat, lon))
        self.elevation_widget.update((lat, lon))

        if self.nav_streamer is not None and self.nav_streamer.update_position(
            lat, lon
        ):
            print(
                f"[DEBUG] New navigation instructions: {self.nav_streamer.get_current()}"
            )
            self.nav_info_widget.update(None)

        if (
            self.streamer is not None
            and self.streamer.gpx_pts
            and distance_2d_m(
                self.streamer.gpx_pts[-1][0],
                self.streamer.gpx_pts[-1][1],
                lat,
                lon,
            )
            < 1
        ):
            self.streamer.get_next_d_km(
                lat,
                lon,
                self.scale,
            )

            self.route_widget.project_to_screen()
            self.elevation_widget.project_to_screen()

            self.route_widget.update((lat, lon))
            self.elevation_widget.update((lat, lon))

        self.dirty = True

    def render(self, display):
        if not self.visible or not self.dirty:
            return

        if self.route_list.visible:
            return self.route_list.render(display)

        if self.clear_before_render:
            print("Clearing navigation widget background")

            display.fill_rect(
                self.x,
                self.y,
                self.w,
                self.h,
                0xFFFF,
            )

            self.clear_before_render = False

        super().render(display)
