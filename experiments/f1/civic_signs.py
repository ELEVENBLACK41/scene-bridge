"""Place door plaques and wayfinding totems on the public side of civic spaces."""

from math import cos, hypot, inf, pi, sin

from shapely import STRtree, union_all
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points

from floor_geometry import Frame, is_entrance, oriented_frame
from floor_labels import fit_lettering


WAITING_NAMES = ("休息区", "休息等待区", "等候区", "候办区", "等候叫号", "等待叫号")
STAND_NAMES = ("自助电脑台", "自主电脑台", "自助工作台", "填单区", "样表查询")


def needs_stand(name):
    return any(word in name for word in (*WAITING_NAMES, *STAND_NAMES))


def plaque(details, text, frame, width, y, offset):
    w, h = fit_lettering(text, min(3.1, width * 0.88), 0.30)
    details.box("Room plaques", frame, (0, y, offset), (w + 0.10, h + 0.09, 0.045))
    details.label(text, frame, (0, y, offset + 0.026), (w, h), fascia=True)


def rectangle(frame, width, depth):
    return Polygon([frame.point(x=x * width / 2, z=z * depth / 2)[::2]
                    for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


class CivicSigns:
    def __init__(self, features, polygons, walkways, view):
        self.view = tuple(value / hypot(*view) for value in view)
        self.stands = [(feature["name"], polygons[id(feature)]) for feature in features
                       if feature["kind"] == "model" and not is_entrance(feature) and needs_stand(feature["name"] or "")]
        self.slab = union_all([polygons[id(f)] for f in features if f["kind"] == "extent"])
        walls = [f for f in features if f["typeId"] in (300000, 300001)]
        self.wall_geometry = union_all([polygons[id(f)] for f in walls])
        self.wall_envelope = self.wall_geometry.buffer(0.065)
        # Navigation data includes desk-side and back-office paths. Only public
        # approach paths can determine the visitor-facing side of a room sign.
        counters = [polygons[id(f)] for f in features if f["typeId"] == 200501]
        desk_edges = union_all(counters).buffer(0.06)
        self.window_zones = {}
        for feature in features:
            name = feature["name"] or ""
            if name.endswith("窗口"):
                area = polygons[id(feature)]
                unit = name.removesuffix("窗口")
                # A counter can wrap around its back office. Keep the actual
                # counter boundary rather than aiming the sign at the zone centroid.
                fronts = area.boundary.intersection(desk_edges)
                self.window_zones.setdefault(unit, []).append((area, fronts))

        enclosed = [polygons[id(f)] for f in features if f["kind"] == "model"
                    and (name := f["name"]) and f["sourceHeight"] <= 0.4
                    and not (needs_stand(name) or "大厅" in name or "通道" in name or name.endswith("窗口"))
                    and polygons[id(f)].area >= 2]
        self.room_interiors = union_all(enclosed)
        self.front_stands = []
        self.walkways = STRtree([line for line in walkways.geoms
                                 if not self.room_interiors.covers(line.interpolate(0.5, normalized=True))])
        self.edges, self.heights = [], []
        for feature in walls:
            geometry = polygons[id(feature)]
            for part in getattr(geometry, "geoms", [geometry]):
                if part.geom_type != "Polygon":
                    continue
                for ring in (part.exterior, *part.interiors):
                    for a, b in zip(ring.coords, list(ring.coords)[1:]):
                        self.edges.append(LineString((a, b)))
                        self.heights.append(feature["sourceHeight"])
        self.wall_index = STRtree(self.edges)

    def walk_distance(self, point):
        nearest = self.walkways.nearest(point)
        return self.walkways.geometries[nearest].distance(point) if nearest is not None else 0

    def public_approach_distance(self, point):
        # A nearby navigation edge on the other side of the partition cannot
        # establish that this facade faces an aisle.
        lines = self.walkways.query(point, predicate="dwithin", distance=3.0)
        for i in sorted(lines, key=lambda i: self.walkways.geometries[i].distance(point)):
            target = nearest_points(point, self.walkways.geometries[i])[1]
            path = LineString((point, target))
            if not self.wall_geometry.intersects(path) and not self.room_interiors.intersects(path):
                return point.distance(target)
        return inf

    def wall_sign(self, details, polygon, text):
        # The room boundary extends through wall openings in the FengMap source.
        gaps = polygon.exterior.difference(self.wall_envelope)
        doors = []
        for gap in getattr(gaps, "geoms", [gaps]):
            if gap.geom_type != "LineString" or gap.length < 0.48:
                continue
            a, b = gap.coords[0], gap.coords[-1]
            length = hypot(b[0] - a[0], b[1] - a[1])
            if length < 0.45:
                continue
            nx, nz = (a[1] - b[1]) / length, (b[0] - a[0]) / length
            center = gap.interpolate(0.5, normalized=True)
            if polygon.covers(Point(center.x + nx * 0.12, center.y + nz * 0.12)):
                nx, nz = -nx, -nz
            approach = Point(center.x + nx * 0.55, center.y + nz * 0.55)
            if not self.slab.covers(approach) or self.room_interiors.covers(approach):
                continue
            doors.append((center, nx, nz, gap.length))
        if text.endswith("井") and not doors:
            return False

        nearby = polygon.buffer(0.55)
        windows = [zone for zone in self.window_zones.get(text.partition("后台")[0], ())
                   if "后台" in text and zone[0].intersects(nearby)]
        restroom = any(word in text for word in ("洗手间", "卫生间", "厕所"))
        candidates = []
        for i in self.wall_index.query(nearby):
            segment = self.edges[i].intersection(nearby)
            for edge in getattr(segment, "geoms", [segment]):
                if edge.geom_type != "LineString" or edge.length < 0.58:
                    continue
                first, last = edge.coords[0], edge.coords[-1]
                dx = (last[0] - first[0]) / edge.length
                dz = (last[1] - first[1]) / edge.length
                # The sign and doorway must face the same aisle. A nearer perpendicular
                # return wall may actually face into the neighboring room.
                aligned = [d for d in doors if abs(dx * d[2] - dz * d[1]) > 0.80]
                openings = aligned or doors
                opening = min(openings, key=lambda d: edge.distance(d[0])) if openings else None
                door = opening[0] if opening else None
                w, _ = fit_lettering(text, min(3.1, edge.length * 0.88), 0.30)
                margin = min(edge.length / 2, (w + 0.10) / 2 + 0.07)
                along = min(max(edge.project(door), margin), edge.length - margin) if door else edge.length / 2
                center = edge.interpolate(along)
                for direction in (1, -1):
                    frame = Frame(center.x, center.y, direction * dx, direction * dz)
                    alignment = frame.dx * opening[2] - frame.dz * opening[1] if opening else 1
                    outside = Point(frame.point(z=0.065)[::2])
                    inside = Point(frame.point(z=-0.42)[::2])
                    if (polygon.covers(outside) or self.wall_geometry.covers(outside)
                            or not polygon.covers(inside) or not self.slab.covers(outside)):
                        continue
                    aisle = Point(frame.point(z=0.40)[::2])
                    frontage = rectangle(Frame(aisle.x, aisle.y, frame.dx, frame.dz), w + 0.10, 0.40)
                    if self.room_interiors.intersects(frontage) or self.wall_geometry.intersects(frontage):
                        continue
                    distance = center.distance(door) if door else 0
                    # A back office sharing a boundary with its own service zone
                    # is labelled on that face, even when the staff door is elsewhere.
                    facing_windows = [fronts for zone, fronts in windows if zone.covers(aisle)]
                    if facing_windows:
                        scores = []
                        for fronts in facing_windows:
                            if fronts.is_empty:
                                continue
                            counter = nearest_points(aisle, fronts)[1]
                            distance_to_counter = aisle.distance(counter)
                            if distance_to_counter < 0.01:
                                scores.append(0)
                            else:
                                toward = ((counter.y - aisle.y) * frame.dx - (counter.x - aisle.x) * frame.dz) / distance_to_counter
                                if toward > 0.15:
                                    scores.append(distance_to_counter + 2 * (1 - toward))
                        cost = min(scores, default=20.0) + 0.2 * distance
                    else:
                        if alignment < -0.20 or (door and distance > 3.2):
                            continue
                        approach = self.public_approach_distance(aisle)
                        if approach == inf:
                            continue
                        cost = distance + (1 - alignment) * 2.5 + approach
                    right_wall = False
                    if restroom and opening and alignment > 0.8 and edge.length >= w + 0.45:
                        # From the corridor looking into the doorway, its outward
                        # normal (nx, nz) gives the visitor's right as (nz, -nx).
                        across = (center.x - door.x) * opening[2] - (center.y - door.y) * opening[1]
                        right_wall = across >= (opening[3] + w + 0.10) / 2
                    rank = (not bool(facing_windows), not right_wall, cost - min(w, 2) * 0.25)
                    candidates.append((rank, frame, edge.length, self.heights[i]))
        if not candidates:
            if not doors:
                return False
            # A wide open frontage or a tiny jamb between offices may have no
            # visitor-facing wall long enough for a plaque. Sign the public edge.
            self.front_stands.append((text, doors))
            return True
        _, frame, width, height = min(candidates, key=lambda item: item[0])
        plaque(details, text, frame, width, max(0.25, height - 0.32), 0.04)
        return True

    def stand_frames(self, area):
        anchor = area.representative_point()
        dx, dz = self.view[1], -self.view[0]
        if area.area >= 1:
            frame, width, depth = oriented_frame(area)
            # Points along the perimeter include the ends of a desk or waiting row.
            for z in (-depth / 2 - 0.45, depth / 2 + 0.45):
                for x in (0, -width * 0.42, width * 0.42):
                    px, _, pz = frame.point(x=x, z=z)
                    yield Frame(px, pz, dx, dz)
            for x in (-width / 2 - 0.65, width / 2 + 0.65):
                px, _, pz = frame.point(x=x)
                yield Frame(px, pz, dx, dz)
        # A point-like POI only anchors the sign search; its tiny hull is not a sign base.
        for radius in (0, 0.6, 1.0, 1.5, 2.1):
            for step in range(1 if radius == 0 else 12):
                angle = step * pi / 6
                yield Frame(anchor.x + radius * cos(angle), anchor.y + radius * sin(angle), dx, dz)

    def frontage_frames(self, openings):
        for point, nx, nz, width in sorted(openings, key=lambda d: self.walk_distance(d[0])):
            frame = Frame(point.x, point.y, nz, -nx)
            # Stand beside the aperture, leaving its clear width free.
            offsets = [width * 0.5 + 0.54, width * 0.5 + 1.08]
            if width >= 3.2:
                # Sample the ends of open counters with enough width for both
                # the panel and a clear central approach.
                offsets.extend(width / 2 - 0.52 - i * 0.16 for i in range(int((width / 2 - 1.05) / 0.16) + 1))
            for outward in (0.26, 0.32, 0.48, 0.83, 1.20):
                for side in (1, -1):
                    for along in offsets:
                        x, _, z = frame.point(x=side * along, z=outward)
                        candidate = Frame(x, z, frame.dx, frame.dz)
                        if not self.room_interiors.intersects(rectangle(candidate, 1.02, 0.48)):
                            yield candidate

    def add_stands(self, details, occupied, surfaces):
        placed = []
        signs = [(name, self.frontage_frames(openings)) for name, openings in self.front_stands]
        signs.extend((name, self.stand_frames(area)) for name, area in self.stands)
        for name, frames in signs:
            for frame in frames:
                clear = rectangle(frame, 1.02, 0.46)
                if not self.slab.covers(clear) or occupied.intersects(clear) or any(p.intersects(clear) for p in placed):
                    continue
                placed.append(clear)
                base = max((height for surface, height in surfaces if surface.covers(clear.centroid)), default=0)
                details.box("Brushed steel", frame, (0, base + 0.035, 0), (0.83, 0.07, 0.37))
                details.box("Brushed steel", frame, (0, base + 0.58, 0), (0.09, 1.10, 0.08))
                details.box("Room plaques", frame, (0, base + 1.33, 0), (0.96, 0.49, 0.08))
                # Print both sides so the panel reads on approach from either aisle.
                size = fit_lettering(name, 0.85, 0.24)
                for sign in (1, -1):
                    face = Frame(frame.x, frame.z, frame.dx * sign, frame.dz * sign)
                    details.label(name, face, (0, base + 1.34, 0.044), size, fascia=True)
                break
        return placed
