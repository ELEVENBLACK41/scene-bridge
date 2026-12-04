"""Match civic counters, window glazing and customer seats to mapped furniture."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import blake2s
from math import atan2, ceil, hypot, pi

from shapely import union_all
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, linemerge
from shapely.strtree import STRtree

from floor_geometry import Frame, oriented_frame


@dataclass
class CounterFront:
    frame: Frame
    width: float
    top: float
    seat_offset: float
    label: str = ""
    path: LineString | None = None

    def at(self, distance):
        if self.path is None:
            x, _, z = self.frame.point(x=distance - self.width / 2)
            return Frame(x, z, self.frame.dx, self.frame.dz)
        p = self.path.interpolate(distance)
        a = self.path.interpolate(max(0, distance - 0.025))
        b = self.path.interpolate(min(self.width, distance + 0.025))
        length = a.distance(b)
        return Frame(p.x, p.y, (b.x - a.x) / length, (b.y - a.y) / length)

    def line(self):
        if self.path is not None:
            return self.path
        return LineString([self.frame.point(x=x)[::2] for x in (-self.width / 2, self.width / 2)])


def reverse(frame):
    return Frame(frame.x, frame.z, -frame.dx, -frame.dz)


def add_sectional(details, polygon, top, base):
    # A wraparound bench's rectangular bounds also contain its aisle. Its back
    # follows the exterior of the upholstered footprint, turning at each corner.
    ring = list(polygon.exterior.simplify(0.045).coords)
    hull = polygon.convex_hull.boundary
    for a, b in zip(ring, ring[1:]):
        edge = LineString((a, b))
        p = edge.interpolate(0.5, normalized=True)
        if edge.length < 0.25 or hull.distance(p) > 0.12:
            continue
        dx, dz = (b[0] - a[0]) / edge.length, (b[1] - a[1]) / edge.length
        facing = Frame(p.x, p.y, dx, dz)
        if not polygon.covers(Point(facing.point(z=0.09)[::2])):
            facing = reverse(facing)
        sections = ceil(edge.length / 0.94)
        span = edge.length / sections
        for i in range(sections):
            x = (i + 0.5) * span - edge.length / 2
            details.box("Seat upholstery", facing, (x, top + 0.18, 0.06), (span - 0.02, 0.37, 0.09))
            if span >= 0.45 and polygon.covers(Point(facing.point(x=x, z=0.26)[::2])):
                height = top - base - 0.08
                if height > 0:
                    details.box("Brushed steel", facing, (x, base + height / 2, 0.24), (0.05, height, 0.25))


class CivicWorkstations:
    def __init__(self, features, polygons, walkways):
        self.tables = [f for f in features if f["typeId"] == 200501]
        self.table_shapes = [polygons[id(f)] for f in self.tables]
        self.table_index = STRtree(self.table_shapes)
        self.chairs = [f for f in features if f["typeId"] == 200503]
        self.seats = STRtree([polygons[id(f)] for f in self.chairs])
        self.walls = STRtree([polygons[id(f)] for f in features if f["typeId"] in (300000, 300001)])
        self.slab = union_all([polygons[id(f)] for f in features if f["kind"] == "extent"])
        self.solids = STRtree([polygons[id(f)] for f in features if f["kind"] == "model" and f["sourceHeight"] > 0.35])
        office_words = ("办公", "审批", "受理", "窗口", "办税", "后台", "网办")
        self.offices = STRtree([polygons[id(f)] for f in features if f["sourceHeight"] <= 0.35
                                and any(word in (f["name"] or "") for word in office_words)])
        self.waiting_directions = self.waiting_rows(features, polygons, walkways)
        self.added_seats = []
        self.fronts = defaultdict(list)
        self.window_areas = set()
        service_banks = []
        for f in features:
            area = polygons[id(f)]
            if "窗口" not in (f["name"] or "") or area.geom_type != "Polygon":
                continue
            if f["typeId"] == 200501:
                fronts = self.direct_fronts(area, f)
            else:
                fronts = self.area_fronts(area)
                if not fronts:
                    # Some maps mark a counter with a POI rather than a room.
                    nearest = self.table_index.nearest(area.representative_point())
                    if nearest is not None and self.table_shapes[nearest].distance(area) <= 1.5:
                        fronts = self.direct_fronts(self.table_shapes[nearest], self.tables[nearest])
            if fronts:
                self.window_areas.add(f["id"])
                service_banks.append((f, fronts, None if f["typeId"] == 200501 or area.area < 2 else area))
            directions = defaultdict(list)
            for table_id, front in fronts:
                self.fronts[table_id].append(front)
                sector = round(atan2(front.frame.dz, front.frame.dx) / (pi / 4)) % 8
                directions[sector].append(front)
            for side in directions.values():
                middle = min(side, key=lambda span: Point(span.frame.x, span.frame.z).distance(area.centroid))
                middle.label = f["name"]
        self.operator_chairs, self.staffed_chairs = self.window_operators(service_banks)

    def area_fronts(self, area):
        # Offset the complete mapped perimeter before clipping it to physical
        # countertops. Short source chords at a rounded corner belong to one pane.
        edge = area.exterior
        contours = {}
        result = []
        for index in self.table_index.query(edge, predicate="dwithin", distance=0.06):
            table = self.table_shapes[index]
            if edge.intersection(table.buffer(0.035)).length < 0.85:
                continue
            outside = area.intersection(table).area < table.area / 2
            offset = 0.23 if outside else -0.23
            if offset not in contours:
                # Fill interior office holes; only the visitor-side perimeter is glazed.
                contours[offset] = Polygon(edge).buffer(offset, join_style="mitre").boundary
            path = contours[offset].intersection(table)
            if path.geom_type == "MultiLineString":
                path = linemerge(path)
            for part in getattr(path, "geoms", [path]):
                if part.geom_type != "LineString" or part.length < 0.40:
                    continue
                # Simplify by millimetres to remove numerical vertices where cabinets touch.
                part = part.simplify(0.008, preserve_topology=False)
                at = part.length / 2
                a, b = part.interpolate(at - 0.025), part.interpolate(at + 0.025)
                pos = part.interpolate(at)
                dx, dz = (b.x - a.x) / a.distance(b), (b.y - a.y) / a.distance(b)
                face = Frame(pos.x, pos.y, dx, dz)
                side = Point(face.point(z=0.38)[::2])
                if area.covers(side):
                    face = reverse(face)
                    part = LineString(list(part.coords)[::-1])
                f = self.tables[index]
                result.append((f["id"], CounterFront(face, part.length, f["sourceHeight"], 0.88, path=part)))
        return result

    def direct_fronts(self, polygon, feature):
        frame, width, depth = oriented_frame(polygon)

        def crowding(side):
            edge = LineString([side.point(x=x, z=depth / 2 + 0.45)[::2] for x in (-width * 0.43, width * 0.43)])
            return sum(self.table_shapes[i].intersection(edge.buffer(0.33)).area
                       for i in self.table_index.query(edge, predicate="dwithin", distance=0.33))

        facing = min([frame, reverse(frame)], key=crowding)
        axis = LineString([facing.point(x=x)[::2] for x in (-width, width)])
        spans = polygon.intersection(axis)
        result = []
        for span in getattr(spans, "geoms", [spans]):
            if span.geom_type == "LineString" and span.length >= 0.52:
                p = span.interpolate(0.5, normalized=True)
                face = Frame(p.x, p.y, facing.dx, facing.dz)
                result.append((feature["id"], CounterFront(face, span.length, feature["sourceHeight"], depth / 2 + 0.57)))
        return result

    def nearest_table(self, center):
        choices = sorted(self.table_index.query(center, predicate="dwithin", distance=1.65),
                         key=lambda i: center.distance(self.table_shapes[i]))
        for i in choices:
            target = nearest_points(center, self.table_shapes[i])[1]
            if center.distance(target) >= 0.04 and not len(self.walls.query(LineString([center, target]), predicate="intersects")):
                return self.tables[i], target
        return None

    def window_operators(self, banks):
        assignments = defaultdict(list)
        for index, chair in enumerate(self.chairs):
            shape = self.seats.geometries[index]
            if shape.area > 0.42:
                continue
            center = shape.centroid
            assigned = self.nearest_table(center)
            if assigned is None:
                continue
            desk, edge = assigned
            if desk["id"] in self.fronts or desk["name"] or not 0.22 < center.distance(edge) < 0.75:
                continue
            best = None
            for bank, fronts, room in banks:
                if room is not None and not room.covers(center):
                    continue
                for _, front in fronts:
                    path = front.line()
                    distance = path.distance(center)
                    if distance > 2.45 or (best is not None and distance >= best[0]):
                        continue
                    panel = front.at(path.project(center))
                    inward = (center.x - panel.x) * panel.dz - (center.y - panel.z) * panel.dx
                    if inward < 0.23:
                        continue
                    sight = LineString([(panel.x, panel.z), center.coords[0]])
                    if not len(self.walls.query(sight, predicate="intersects")):
                        best = distance, bank["id"]
            if best is not None:
                key = f'{chair["fid"] or chair["id"]}/{desk["fid"] or desk["id"]}'.encode()
                assignments[best[1]].append((blake2s(key, digest_size=8).digest(), index))
        candidates, selected = set(), set()
        for group in assignments.values():
            candidates.update(index for _, index in group)
            occupied = sorted(group)[:max(1, round(len(group) * 0.60))]
            selected.update(index for _, index in occupied)
        return candidates, selected

    def waiting_rows(self, features, polygons, walkways):
        # Exclude chairs assigned to actual tables (including glass counters and
        # circular lounge groups) before looking for straight banks of seats.
        seats = [f for f in features if f["typeId"] == 200503 and polygons[id(f)].area <= 0.48
                 and self.nearest_table(polygons[id(f)].centroid) is None]
        centers = [polygons[id(f)].centroid for f in seats]
        neighbors = STRtree(centers)
        remaining = set(range(len(seats)))
        directions = {}
        while remaining:
            group = [remaining.pop()]
            for index in group:
                adjacent = remaining.intersection(neighbors.query(centers[index], predicate="dwithin", distance=0.83))
                remaining.difference_update(adjacent)
                group.extend(adjacent)
            if len(group) < 3:
                continue
            row = [centers[i] for i in group]
            start = max(row, key=row[0].distance)
            end = max(row, key=start.distance)
            axis = LineString([start, end])
            if axis.length < 0.72 or any(axis.distance(point) > 0.13 for point in row):
                continue
            dx, dz = (end.x - start.x) / axis.length, (end.y - start.y) / axis.length
            # Near walls this points into the aisle. In paired rows the opposite
            # row itself blocks one side, putting the two sets of backs together.
            def clearance(sign):
                score = 0
                for p in row:
                    frame = Frame(p.x, p.y, dx * sign, dz * sign)
                    ray = LineString([frame.point(z=0.30)[::2], frame.point(z=3.3)[::2]])
                    hits = self.solids.query(ray, predicate="intersects")
                    free = min((p.distance(ray.intersection(self.solids.geometries[j])) for j in hits), default=3.3)
                    approach = Point(frame.point(z=1.1)[::2])
                    lane = min(walkways.distance(approach), 3) if not walkways.is_empty else 0
                    score += free - 0.12 * lane
                return score
            sign = max((1, -1), key=clearance)
            directions.update((seats[i]["id"], (dx * sign, dz * sign)) for i in group)
        return directions

    def seat_frame(self, feature_id, polygon, frame, width, depth):
        if feature_id in self.waiting_directions:
            dx, dz = self.waiting_directions[feature_id]
            return Frame(frame.x, frame.z, dx, dz)
        center = polygon.centroid
        nearest = self.nearest_table(center)
        if nearest is None:
            return frame
        _, target = nearest
        dx, dz = target.x - center.x, target.y - center.y
        distance = hypot(dx, dz)
        # Benches retain their long axis. Individual chairs may rotate around a circular table.
        if width > depth * 1.55:
            return frame if -frame.dz * dx + frame.dx * dz >= 0 else reverse(frame)
        return Frame(center.x, center.y, dz / distance, -dx / distance)

    def computer_frames(self, feature, polygon, frame, width, depth):
        name = feature["name"] or ""
        dedicated = any(word in name for word in ("电脑", "办公桌", "电子办税", "导税台", "服务台", "咨询台"))
        office_desk = (not name and width < 3.6 and depth >= 0.50 and polygon.area > width * depth * 0.83
                       and len(self.offices.query(polygon.representative_point(), predicate="within")))
        positions = []
        for i in self.seats.query(polygon, predicate="dwithin", distance=1.05):
            if not (dedicated or office_desk or i in self.operator_chairs):
                continue
            chair = self.seats.geometries[i].centroid
            nearest = self.nearest_table(chair)
            if nearest is None or nearest[0]["id"] != feature["id"]:
                continue
            edge = nearest[1]
            dx, dz = chair.x - edge.x, chair.y - edge.y
            distance = hypot(dx, dz)
            face = Frame(edge.x, edge.y, dz / distance, -dx / distance)
            # Place screen behind keyboard, along the sightline of its actual operator.
            for inset in (0.46, 0.36, 0.27):
                corners = [Point(face.point(x=x, z=z)[::2]) for x in (-0.225, 0.225)
                           for z in (-inset - 0.03, -inset + 0.20)]
                if all(polygon.covers(corner) for corner in corners):
                    x, _, z = face.point(z=-inset)
                    center = Point(x, z)
                    if all(center.distance(other) >= 0.56 for other in positions):
                        positions.append(center)
                        yield Frame(x, z, face.dx, face.dz), i
                    break
        if dedicated and not positions:
            center = polygon.representative_point()
            if polygon.covers(center.buffer(0.30)):
                yield Frame(center.x, center.y, frame.dx, frame.dz), None

    def visitor_seats(self, details, front, add_seat):
        count = max(1, round(front.width / 2.5))
        for i in range(count):
            face = front.at((i + 0.5) * front.width / count)
            px, _, pz = face.point(z=front.seat_offset)
            point = Point(px, pz)
            if len(self.seats.query(point, predicate="dwithin", distance=1.05)):
                continue
            envelope = point.buffer(0.37)
            if (not self.slab.covers(envelope) or len(self.solids.query(envelope, predicate="intersects"))
                    or any(point.distance(other) < 0.50 for other in self.added_seats)):
                continue
            seat = Frame(px, pz, -face.dx, -face.dz)
            details.box("Seat upholstery", seat, (0, 0.45, 0), (0.48, 0.08, 0.43))
            add_seat(details, seat, 0.48, 0.43, 0.49, 0)
            self.added_seats.append(envelope)
