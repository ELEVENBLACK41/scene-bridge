"""Curved exhibition furniture and tabletop models for civic buildings."""

from math import ceil

import numpy as np
import trimesh
from shapely.geometry import LineString, Polygon

from floor_geometry import Frame


SHELF_MATERIALS = {
    "Maple shelving": ("#e8ccaa", None),
    "Exhibit paper": ("#fff3d8", None),
    "Clothbound red": ("#b32d27", None),
    "Clothbound garnet": ("#79242b", None),
    "Gilt stamping": ("#dfb369", None),
}
ORIGIN = Frame(0, 0, 1, 0)


def volumes(model, stacked):
    colors = ("Clothbound garnet", "Clothbound red", "Clothbound red", "Clothbound garnet",
              "Exhibit paper", "Clothbound red", "Clothbound red", "Clothbound garnet")
    for i, cover in enumerate(colors[:5] if stacked else colors):
        height = (0.31, 0.287, 0.287, 0.32, 0.255, 0.298, 0.298, 0.30)[i]
        x = i * 0.058 - (0.28 if stacked else 0.20)
        model.box(cover, ORIGIN, (x, height / 2, 0), (0.054, height, 0.205))
        for y in (height - 0.050, 0.036):
            model.box("Gilt stamping", ORIGIN, (x, y, 0.103), (0.052, 0.010, 0.003))
    if stacked:
        for i in range(4):
            y = i * 0.05
            model.box(colors[i], ORIGIN, (0.14, y + 0.025, 0), (0.293, 0.047, 0.207))
            model.box("Exhibit paper", ORIGIN, (0.14, y + 0.025, 0.104), (0.28, 0.029, 0.003))


def open_volume(model):
    # Both leaves fan out from the spine and lean back on a small reading stand.
    for side in (-1, 1):
        angle = side * 0.15
        x = side * 0.102
        model.box("Clothbound red", ORIGIN, (x, 0.012, 0), (0.212, 0.022, 0.295), angle)
        model.box("Exhibit paper", ORIGIN, (x, 0.038, 0), (0.198, 0.034, 0.275), angle)
        model.box("Gilt stamping", ORIGIN, (x, 0.056, -0.077), (0.104, 0.003, 0.015), angle)
        for i in range(4):
            model.box("Exhibit bronze", ORIGIN, (x, 0.056, -0.028 + i * 0.025), (0.129, 0.003, 0.004), angle)
    model.box("Clothbound red", ORIGIN, (0, 0.046, 0.073), (0.014, 0.006, 0.19))
    tilt = trimesh.transformations.rotation_matrix(0.94, [1, 0, 0])
    tilt[1, 3] = 0.148
    for parts in model.meshes.values():
        for part in parts:
            part.apply_transform(tilt)
    model.box("Exhibit bronze", ORIGIN, (0, 0.016, 0), (0.32, 0.032, 0.225))
    model.box("Gilt stamping", ORIGIN, (0, 0.048, 0.092), (0.30, 0.036, 0.022))


def red_boat(model):
    # A tapered wooden hull, enclosed cabin, canopy and flag on a display cradle.
    model.box("Exhibit bronze", ORIGIN, (0, 0.016, 0), (0.47, 0.032, 0.183))
    for x in (-0.145, 0.145):
        model.box("Gilt stamping", ORIGIN, (x, 0.044, 0), (0.022, 0.028, 0.13))
    hull = [(x, 0.058, z) for x in (-0.232, 0.232) for z in (-0.055, 0.055)]
    hull += [(x, 0.124, z) for x in (-0.245, 0.245) for z in (-0.09, 0.09)]
    hull += [(-0.344, 0.151, 0), (0.344, 0.151, 0)]
    model.add("Clothbound red", trimesh.convex.convex_hull(hull), ORIGIN)
    model.box("Gilt stamping", ORIGIN, (0, 0.131, 0), (0.49, 0.012, 0.179))
    model.box("Clothbound garnet", ORIGIN, (0.009, 0.182, 0), (0.34, 0.092, 0.139))
    for x in (-0.12, -0.054, 0.012, 0.078, 0.144):
        model.box("Exhibit paper", ORIGIN, (x, 0.182, 0), (0.044, 0.055, 0.141))
    model.box("Clothbound red", ORIGIN, (0.008, 0.239, 0), (0.39, 0.031, 0.185))
    model.box("Gilt stamping", ORIGIN, (-0.227, 0.234, 0), (0.008, 0.207, 0.008))
    model.box("Clothbound red", ORIGIN, (-0.276, 0.303, 0), (0.094, 0.063, 0.009))


def cabinet_spine(polygon, frame, width, depth):
    points = []
    for x in np.linspace(-width / 2 + 0.09, width / 2 - 0.09, max(5, ceil(width / 0.16))):
        cut = polygon.intersection(LineString([frame.point(x=x, z=z)[::2] for z in (-depth, depth)]))
        if cut.geom_type == "LineString" and cut.length > 0.12:
            points.append(cut.interpolate(0.5, normalized=True))
    return LineString(points) if len(points) >= 2 else None


def bay_frame(spine, distance):
    p = spine.interpolate(distance)
    a = spine.interpolate(max(0, distance - 0.13))
    b = spine.interpolate(min(spine.length, distance + 0.13))
    length = a.distance(b)
    return Frame(p.x, p.y, (b.x - a.x) / length, (b.y - a.y) / length)


def fits(polygon, frame, width, depth):
    bounds = [frame.point(x=x * width, z=z * depth)[::2]
              for x, z in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5))]
    return polygon.covers(Polygon(bounds))


def exhibition_shelves(details, polygon, frame, width, depth, base, height, books):
    spine = cabinet_spine(polygon, frame, width, depth)
    if spine is None or spine.length < 0.40:
        return False
    levels = 3
    thickness = 0.028
    pitch = (height - thickness) / levels
    slab = trimesh.creation.extrude_polygon(polygon, thickness, engine="earcut")
    slab.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, base], [0, 1, 0, 0], [0, 0, 0, 1]]))
    for row in range(levels + 1):
        details.meshes["Maple shelving"].append(slab.copy().apply_translation([0, row * pitch, 0]))
    bays = max(1, round(spine.length / (0.9 if books else 1.15)))
    spacing = spine.length / bays
    # Keep the end dividers inside the rounded tips of the cabinet.
    end_margin = min(0.075, spacing * 0.08)
    for i in range(bays + 1):
        distance = min(max(i * spacing, end_margin), spine.length - end_margin)
        support = bay_frame(spine, distance)
        for size in (0.27, 0.21, 0.15):
            if fits(polygon, support, 0.035, size):
                details.box("Maple shelving", support, (0, base + height / 2, 0), (0.035, height - 2 * thickness, size))
                break

    # Construct each model once, then fit copies to the individual curved bays.
    collections = {}
    for key, build in (("library", lambda m: volumes(m, False)), ("stack", lambda m: volumes(m, True)),
                       ("open", open_volume), ("boat", red_boat)):
        model = type(details)()
        build(model)
        collections[key] = {role: trimesh.util.concatenate(parts) for role, parts in model.meshes.items()}
    for i in range(bays):
        axis = bay_frame(spine, (i + 0.5) * spacing)
        for row in range(levels):
            if books:
                kind = ("stack", "library", "library")[(i + row) % 3]
                if row == 2 and i in (bays // 3, 2 * bays // 3):
                    kind = "open"
            elif row == 2 and i in (bays // 4, 3 * bays // 4):
                kind = "boat"
            else:
                kind = ("open", "stack", "library")[(i + row) % 3]
            model = collections[kind]
            limits = np.asarray([mesh.bounds for mesh in model.values()])
            lo, hi = limits[:, 0].min(axis=0), limits[:, 1].max(axis=0)
            w, h, d = hi - lo
            scale = min(1.12, (spacing - 0.09) / w, (pitch - thickness - 0.03) / h)
            while scale >= 0.45 and not fits(polygon, axis, w * scale, d * scale):
                scale *= 0.88
            if scale < 0.45:
                continue
            center = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
            y = base + row * pitch + thickness
            for role, mesh in model.items():
                item = mesh.copy().apply_translation(-center).apply_scale(scale)
                item.apply_translation((0, y, 0))
                details.add(role, item, axis)
    return True
