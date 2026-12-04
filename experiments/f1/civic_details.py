"""Fit public-building furniture and door signs to FengMap geometry."""

from math import floor, hypot

from shapely.geometry import Point, Polygon

from civic_staff import add_seated_operator
from civic_monument import gold_star
from civic_queue import add_queue_displays
from civic_reading import leaflet_rack
from civic_workstations import CivicWorkstations, add_sectional
from floor_geometry import Frame, oriented_frame
from civic_signs import CivicSigns, WAITING_NAMES, needs_stand, plaque


def add_seat(details, frame, width, depth, top, base):
    # The source mesh supplies the cushion; the back and supports share its axes.
    details.box("Seat upholstery", frame, (0, top + 0.18, -depth * 0.40),
                (width * 0.95, 0.38, min(0.085, depth * 0.18)))
    height = top - base - 0.08
    if height > 0:
        for x in (-width * 0.33, width * 0.33):
            details.box("Brushed steel", frame, (x, base + height / 2, 0), (0.035, height, depth * 0.64))


def add_computer(details, desk, top):
    details.box("Brushed steel", desk, (0, top + 0.016, 0), (0.17, 0.032, 0.12))
    details.box("Brushed steel", desk, (0, top + 0.115, 0), (0.052, 0.17, 0.041))
    details.box("Monitor", desk, (0, top + 0.28, 0), (0.46, 0.28, 0.031))
    details.box("Workstation screen", desk, (0, top + 0.28, 0.017), (0.43, 0.25, 0.005))
    details.box("Screen header", desk, (0, top + 0.375, 0.021), (0.43, 0.055, 0.003))
    details.box("Screen header", desk, (-0.095, top + 0.27, 0.021), (0.135, 0.065, 0.003))
    details.box("Screen header", desk, (0.085, top + 0.27, 0.021), (0.135, 0.065, 0.003))
    details.box("Monitor", desk, (-0.035, top + 0.012, 0.145), (0.29, 0.024, 0.115))
    for z in (0.113, 0.145, 0.177):
        details.box("Keyboard keys", desk, (-0.035, top + 0.026, z), (0.26, 0.005, 0.018))
    details.box("Monitor", desk, (0.16, top + 0.017, 0.145), (0.053, 0.033, 0.077))


def add_window_front(details, front, feature):
    count = max(1, round(front.width / 1.65))
    bay = front.width / count
    top = front.top
    party = details.civic_style == "civic-party"
    coords = list(front.line().coords)
    # Form the actual curve with adjoining panes. Mullions follow bay spacing,
    # independently of how many vertices the source used to describe a corner.
    for (x0, z0), (x1, z1) in zip(coords, coords[1:]):
        length = hypot(x1 - x0, z1 - z0)
        if length < 0.001:
            continue
        panel = Frame((x0 + x1) / 2, (z0 + z1) / 2, (x1 - x0) / length, (z1 - z0) / length)
        details.box("Window glass", panel, (0, top + 0.60, 0), (length, 0.84, 0.026))
        details.box("Champagne metal" if party else "Brushed steel", panel,
                    (0, top + 1.03, 0), (length, 0.04, 0.04))
        if party:
            details.box("Champagne metal", panel, (0, top + 0.185, 0), (length, 0.018, 0.035))
    for i in range(count + 1):
        post = front.at(bay * i)
        details.box("Brushed steel", post, (0, top + 0.51, 0), (0.036, 1.02, 0.038))
    if front.label:
        plaque(details, front.label, front.frame, min(front.width, 2.0), top + 1.04, 0.04)
        add_queue_displays(details, front, feature)
        if front.width >= 2.6:
            badge = front.at(bay / 2)
            details.box("Exhibit lacquer", badge, (0, top + 0.64, 0.034), (0.94, 0.26, 0.028))
            gold_star(details, badge, -0.33, top + 0.64, 0.049, 0.104)
            details.label("为民服务", badge, (0.105, top + 0.64, 0.052), (0.62, 0.15), fascia=True)


class CivicFittings:
    def __init__(self, features, polygons, screen_right, walkways):
        self.workstations = CivicWorkstations(features, polygons, walkways)
        self.waiting_areas = [polygons[id(feature)] for feature in features
                              if any(word in (feature["name"] or "") for word in WAITING_NAMES)
                              and polygons[id(feature)].area >= 2.0]
        self.view = (-screen_right[1], screen_right[0])
        self.signs = CivicSigns(features, polygons, walkways, self.view)

    def add(self, details, feature, polygon, frame, width, depth):
        name = (feature["name"] or "").replace("%rn%", " ").strip()
        kind, top = feature["typeId"], feature["sourceHeight"]
        if frame.dx * self.view[1] - frame.dz * self.view[0] < 0:
            frame = Frame(frame.x, frame.z, -frame.dx, -frame.dz)
        if kind == 200503:
            if width > 2.0 and polygon.area < width * depth * 0.7:
                add_sectional(details, polygon, top, feature["sourceBaseHeight"])
                return
            seat = self.workstations.seat_frame(feature["id"], polygon, frame, width, depth)
            add_seat(details, seat, width, depth, top, feature["sourceBaseHeight"])
            return
        fronts = self.workstations.fronts.get(feature["id"])
        if fronts:
            for front in fronts:
                add_window_front(details, front, feature)
                self.workstations.visitor_seats(details, front, add_seat)
            return
        if feature["id"] in self.workstations.window_areas:
            return
        if kind == 200501 and not name and width >= 1.5 and depth <= 1.6:
            area = next((area for area in self.waiting_areas if area.covers(polygon.representative_point())), None)
            if area is not None:
                # The anonymous elongated fixture is part of the waiting area's seating.
                # Keep its original plinth and place individual cushions along its footprint.
                count = max(2, floor(width / 0.62))
                for col in range(count):
                    x = width * ((col + 0.5) / count - 0.5)
                    center = frame.point(x=x)
                    if not polygon.buffer(0.025).covers(Point(center[0], center[2]).buffer(0.20)):
                        continue
                    seat = Frame(center[0], center[2], frame.dx, frame.dz)
                    details.box("Seat upholstery", seat, (0, top + 0.04, 0), (0.50, 0.08, 0.44))
                    details.box("Seat upholstery", seat, (0, top + 0.25, -0.18), (0.50, 0.38, 0.075))
                return
        if kind == 200501:
            desks = self.workstations.computer_frames(feature, polygon, frame, width, depth)
            if name in ("便民驿站", "便民服务台"):
                desks = list(desks)
                leaflet_rack(details, polygon, top, self.workstations.solids, self.signs, desks)
            for desk, index in desks:
                add_computer(details, desk, top)
                if index in self.workstations.staffed_chairs:
                    chair = self.workstations.chairs[index]
                    center = self.workstations.seats.geometries[index].centroid
                    add_seated_operator(details, center, chair["sourceHeight"], desk, top, polygon.distance(center))
        if needs_stand(name):
            return
        if name and width >= 0.5 and kind not in (200501, 200502) and (
            top < 0.35 or kind in (200004, 200021) or name.endswith(("室", "间", "厅", "中心"))
        ):
            self.signs.wall_sign(details, polygon, name)

    def waiting_seats(self, details, feature, area, blocked):
        # Small POI markers have no furnishing footprint.
        if area.geom_type != "Polygon" or area.area < 2.0:
            return
        frame, width, depth = oriented_frame(area)
        count_x = min(7, floor((width - 0.65) / 0.68))
        count_z = min(4, floor((depth - 0.55) / 1.4))
        base = feature["sourceHeight"]
        for row in range(count_z):
            for col in range(count_x):
                x = (col - (count_x - 1) / 2) * 0.68
                z = (row - (count_z - 1) / 2) * 1.4
                envelope = Polygon([frame.point(x=x + dx, z=z + dz)[::2]
                                    for dx, dz in ((-.32, -.33), (.32, -.33), (.32, .33), (-.32, .33))])
                if not area.covers(envelope) or blocked.intersects(envelope):
                    continue
                center = frame.point(x=x, z=z)
                seat = Frame(center[0], center[2], frame.dx, frame.dz)
                details.box("Seat upholstery", seat, (0, base + 0.42, 0), (0.53, 0.09, 0.48))
                add_seat(details, seat, 0.53, 0.48, base + 0.465, base)
