"""Small reading-room displays for the party-culture service counters."""

from math import hypot, pi, sin

import numpy as np
import trimesh
from shapely.geometry import Point, Polygon

from civic_book_motion import ReadingDisplay
from floor_geometry import Frame, oriented_frame
from floor_labels import fit_lettering


def open_book(details, frame, top, clearance, host_id):
    """An open, clothbound volume on a compact reading plinth."""
    scale = min(1.0, clearance / 0.92)
    tilt = 0.48
    support = top + 0.105 * scale
    pivot = 0.38 * sin(tilt) + 0.018
    details.box("Exhibit lacquer", frame, (0, top + 0.042 * scale, 0), (1.16 * scale, 0.084 * scale, 0.57 * scale))
    details.box("Gilt stamping", frame, (0, top + 0.094 * scale, 0), (1.13 * scale, 0.021 * scale, 0.54 * scale))
    details.cylinder("Exhibit bronze", frame, (0, support + pivot * scale / 2, 0),
                     0.15 * scale, pivot * scale, sections=24)

    book = trimesh.transformations.rotation_matrix(tilt, (1, 0, 0))
    book[:3, :3] *= scale
    book[1, 3] = support + pivot * scale

    def section(material, outline, front, back):
        # Extruding across the spine preserves the curve of the fanned page edges.
        mesh = trimesh.creation.extrude_polygon(Polygon(outline), front - back, engine="earcut")
        mesh.apply_translation((0, 0, back))
        mesh.apply_transform(book)
        details.add(material, mesh, frame)

    def leaf(x):
        return 0.077 + 0.19 * x + 0.072 * sin(x / 0.64 * pi)

    for side in (-1, 1):
        section("Exhibit lacquer", [(0, 0), (side * 0.71, 0.14), (side * 0.71, 0.179), (0, 0.039)],
                0.39, -0.39)
        page = [(side * x, leaf(x)) for x in np.linspace(0.012, 0.65, 15)]
        section("Exhibit backing", [(side * 0.012, 0.038), (side * 0.65, 0.164), *reversed(page)], 0.355, -0.355)
        for line, z in enumerate((-0.21, -0.09, -0.02, 0.05, 0.12, 0.19)):
            width = 0.37 if line in (0, 5) else 0.555
            points = [(side * x, leaf(x)) for x in np.linspace(0.14, width, 10)]
            ink = [(x, y - 0.003) for x, y in points] + [(x, y + 0.002) for x, y in reversed(points)]
            section("Exhibit lacquer" if line == 0 else "Gilt stamping", ink,
                    z + (0.03 if line == 0 else 0.010), z)
    # A gold ribbon follows the right-hand page and folds over the front edge.
    section("Gilt stamping", [(0.035, 0.093), (0.103, 0.128), (0.103, 0.143), (0.035, 0.108)], 0.40, -0.36)
    section("Gilt stamping", [(0.035, 0.108), (0.103, 0.143), (0.103, -0.068),
                                 (0.069, -0.034), (0.035, -0.068)], 0.41, 0.40)
    x = np.linspace(0, 0.645, 21)
    profile = np.column_stack((x, [leaf(u) + 0.016 for u in x]))
    details.service_displays.append(ReadingDisplay(host_id, frame.matrix() @ book, profile, top, clearance))


def leaflet_rack(details, area, top, solids, signs, desks):
    # Choose an aisle-facing tangent with solid countertop under the entire rack.
    # The concave inner rim, queue terminal and operator screens must stay clear.
    rim = area.exterior
    counter, width, _ = oriented_frame(area)
    candidates = []
    for distance in np.arange(0.25, rim.length - 0.25, 0.18):
        a, b = rim.interpolate(distance - 0.22), rim.interpolate(distance + 0.22)
        dx, dz = b.x - a.x, b.y - a.y
        length = hypot(dx, dz)
        if length < 0.39:
            continue
        sign = -1 if rim.is_ccw else 1
        dx, dz = sign * dx / length, sign * dz / length
        point = rim.interpolate(distance)
        frame = Frame(point.x + dz * 0.245, point.y - dx * 0.245, dx, dz)
        tray = Polygon([frame.point(x=x, z=z)[::2] for x, z in
                        ((-0.30, -0.16), (0.30, -0.16), (0.30, 0.16), (-0.30, 0.16))])
        if not area.covers(tray) or len(solids.query(tray, predicate="intersects")) > 1:
            continue
        if any(tray.distance(Point(d.x, d.z)) < 0.35 for d, _ in desks):
            continue
        distance_to_aisle = signs.public_approach_distance(Point(frame.point(z=0.66)[::2]))
        if distance_to_aisle < 3:
            # Keep the middle third of the counter clear for document handover.
            along = (frame.x - counter.x) * counter.dx + (frame.z - counter.z) * counter.dz
            center_penalty = max(0, width / 6 + 0.30 - abs(along))
            candidates.append((distance_to_aisle + 2 * center_penalty, frame))
    if not candidates:
        return
    _, frame = min(candidates, key=lambda item: item[0])
    details.box("Exhibit bronze", frame, (0, top + 0.022, 0), (0.57, 0.044, 0.25))
    details.box("Gilt stamping", frame, (0, top + 0.049, 0), (0.55, 0.012, 0.235))
    details.box("Exhibit bronze", frame, (0, top + 0.091, -0.06), (0.53, 0.072, 0.076))
    for i, title in enumerate(("党群服务", "办事指南", "惠民政策")):
        x = (i - 1) * 0.173
        for row in range(2):
            y = top + 0.184 + row * 0.072
            z = 0.045 - row * 0.105
            details.box("Exhibit backing", frame, (x, y, z), (0.152, 0.26, 0.038))
            details.box("Exhibit lacquer", frame, (x, y + 0.078, z + 0.021), (0.152, 0.099, 0.006))
            details.label(title, frame, (x, y + 0.083, z + 0.026), fit_lettering(title, 0.137, 0.038), fascia=True)
            details.box("Gilt stamping", frame, (x, y + 0.042, z + 0.025), (0.102, 0.004, 0.003))
        details.box("Exhibit lacquer", frame, (x, top + 0.103, 0.078), (0.16, 0.105, 0.012))
    for x in (-0.27, 0.27):
        details.box("Gilt stamping", frame, (x, top + 0.138, -0.015), (0.014, 0.18, 0.196))
