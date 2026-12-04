"""Fit landing doors, indicators and call stations to mapped lift openings."""

from functools import lru_cache
from math import atan2, hypot, sqrt

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, Polygon

from floor_geometry import Frame, oriented_frame
from floor_labels import fit_lettering


LIFT_TYPES = (200004, 200021)
LIFT_MATERIALS = {
    "Lift steel doors": ("#b9c9d3", None),
    "Lift steel surround": ("#8fa4b2", None),
    "Lift dark reveal": ("#354751", None),
    "Lift button light": ("#effbff", "#6cb8db"),
    "Lift accessible blue": ("#3674a6", None),
}


def accessible_lift(feature):
    return "无障碍" in (feature["name"] or "") or (not feature["name"] and feature["typeId"] == 200021)


@lru_cache(maxsize=2)
def badge_atlas(party):
    atlas = Image.new("RGBA", (512, 256))
    for column in range(2):
        image = Image.new("RGBA", (256, 256))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((4, 4, 252, 252), radius=36, fill="#a52422" if party else "#206995", outline="#fff4da" if party else "#eefaff", width=7)
        if column == 0:
            # Enclosed car, a standing passenger and a pair of vertical arrows.
            draw.rounded_rectangle((74, 88, 182, 214), radius=9, outline="white", width=12)
            draw.ellipse((116, 104, 140, 128), fill="white")
            draw.rounded_rectangle((109, 134, 147, 169), radius=8, fill="white")
            draw.line((119, 157, 119, 194), fill="white", width=12)
            draw.line((137, 157, 137, 194), fill="white", width=12)
            draw.line((103, 35, 103, 73), fill="white", width=9)
            draw.line((84, 53, 103, 33, 122, 53), fill="white", width=9)
            draw.line((152, 35, 152, 73), fill="white", width=9)
            draw.line((133, 53, 152, 74, 171, 53), fill="white", width=9)
        else:
            draw.arc((51, 107, 158, 214), 20, 270, fill="white", width=14)
            draw.ellipse((90, 38, 122, 70), fill="white")
            draw.line((106, 79, 112, 144, 157, 144, 185, 191, 203, 182),
                      fill="white", width=15, joint="curve")
            draw.line((111, 107, 157, 107), fill="white", width=14)
        atlas.paste(image, (column * 256, 0))
    return atlas


def top_badge(feature, polygon, screen_right):
    # Center the plaque over the shaft envelope, including hollow car geometry.
    envelope = Polygon(polygon.exterior)
    center = envelope.centroid
    axis, _, short_side = oriented_frame(envelope)
    axes = [(axis.dx, axis.dz), (-axis.dz, axis.dx), (-axis.dx, -axis.dz), (axis.dz, -axis.dx)]
    dx, dz = max(axes, key=lambda v: v[0] * screen_right[0] + v[1] * screen_right[1])
    frame = Frame(center.x, center.y, dx, dz)
    radius = min(0.65, short_side * 0.31)
    offsets = [(-1, 1), (1, 1), (1, -1), (-1, -1)]
    if not envelope.covers(Polygon([frame.point(x=x * radius, z=z * radius)[::2] for x, z in offsets])):
        center = envelope.representative_point()
        frame = Frame(center.x, center.y, dx, dz)
        radius = min(radius, center.distance(envelope.boundary) / sqrt(2))
    corners = [frame.point(x * radius, feature["sourceHeight"] + 0.045, z * radius) for x, z in offsets]
    return corners, accessible_lift(feature), feature["id"]


def write_lift_badges(scene, floor_name, badges, party=False):
    if not badges:
        return
    vertices, faces, uv = [], [], []
    for corners, accessible, _ in badges:
        left = 0.5 if accessible else 0.0
        start = len(vertices)
        vertices.extend(corners)
        faces.extend(((start, start + 1, start + 2), (start, start + 2, start + 3)))
        uv.extend(((left, 0), (left + 0.5, 0), (left + 0.5, 1), (left, 1)))
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    material = trimesh.visual.material.PBRMaterial(name="Lift canopy symbols", baseColorTexture=badge_atlas(party),
                                                   metallicFactor=0, alphaMode="MASK", alphaCutoff=0.45)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv), material=material)
    key = f"{floor_name}_lift_badges"
    scene.add_geometry(mesh, geom_name=key, node_name=key, parent_node_name=floor_name,
                       metadata={"kind": "detail", "role": "lift canopy symbols",
                                 "sourceIds": [source_id for _, _, source_id in badges]})


def landing_front(polygon, walls, walkways, slab):
    # The shaft can be hollow. Only exterior edges lead to the landing.
    ring = polygon.exterior
    candidates = []
    wall_faces = walls.buffer(0.008)
    for a, b in zip(ring.coords, list(ring.coords)[1:]):
        edge = LineString((a, b))
        if edge.length < 0.58:
            continue
        sign = -1 if ring.is_ccw else 1
        dx = sign * (b[0] - a[0]) / edge.length
        dz = sign * (b[1] - a[1]) / edge.length
        open_edge = edge.difference(wall_faces)
        for span in getattr(open_edge, "geoms", [open_edge]):
            if span.geom_type != "LineString" or span.length < 0.56:
                continue
            center = span.centroid
            frame = Frame(center.x, center.y, dx, dz)
            landing = Point(frame.point(z=0.65)[::2])
            if not slab.covers(landing) or walls.covers(landing):
                continue
            nav_distance = walkways.distance(landing) if not walkways.is_empty else 0
            crossing = not walkways.is_empty and span.intersects(walkways)
            candidates.append(((crossing, min(1.6, span.length) - nav_distance), frame, min(1.8, span.length)))
    if candidates:
        _, frame, width = max(candidates, key=lambda candidate: candidate[0])
        return frame, width
    return None


def landing_wall(frame, opening_width, walls):
    # Probe the two jambs and mount the station flush with the outer face.
    for side in (1, -1):
        x = side * (opening_width / 2 + 0.14)
        ray = LineString([frame.point(x=x, z=z)[::2] for z in (-0.04, 0.70)])
        support = ray.intersection(walls)
        if not support.is_empty and support.length > 0.04:
            end = max(ray.project(Point(p)) for part in getattr(support, "geoms", [support])
                      for p in part.coords)
            return x, end - 0.04 + 0.015
    return opening_width / 2 - 0.05, 0.03


def disc(details, material, frame, x, y, z, radius):
    mesh = trimesh.creation.cylinder(radius, 0.009, sections=20)
    mesh.apply_translation([x, y, z])
    details.add(material, mesh, frame)


def accessible_symbol(details, frame, x, y, z):
    # Build the symbol as raised strokes so it also works on systems without a symbol font.
    details.box("Lift accessible blue", frame, (x, y, z), (0.21, 0.22, 0.016))
    z += 0.012
    disc(details, "Lift button light", frame, x - 0.02, y + 0.068, z, 0.018)
    disc(details, "Lift button light", frame, x - 0.014, y - 0.029, z, 0.056)
    disc(details, "Lift accessible blue", frame, x - 0.014, y - 0.029, z + 0.008, 0.042)
    for (ax, ay), (bx, by) in [
        ((-0.018, 0.043), (-0.013, -0.008)), ((-0.015, 0.014), (0.033, 0.014)),
        ((-0.013, -0.008), (0.031, -0.008)), ((0.031, -0.008), (0.06, -0.06)),
    ]:
        details.box("Lift button light", frame, (x + (ax + bx) / 2, y + (ay + by) / 2, z + 0.016),
                    (hypot(bx - ax, by - ay), 0.013, 0.009), atan2(by - ay, bx - ax))


def add_landing(details, feature, polygon, walls, walkways, slab, floor_name, directions):
    front = landing_front(polygon, walls, walkways, slab)
    if not front:
        return None
    frame, opening = front
    base, top = feature["sourceBaseHeight"], feature["sourceHeight"]
    if top - base < 0.85:
        return None
    width = opening - 0.09
    h = top - base - 0.07
    mid = base + h / 2 + 0.035
    station_x, face = landing_wall(frame, opening, walls)
    door_z = 0.022
    details.box("Lift dark reveal", frame, (0, mid, door_z), (opening, h + 0.04, 0.028))
    leaf = (width - 0.015) / 2
    for side in (-1, 1):
        x = side * (leaf + 0.015) / 2
        details.box("Lift steel doors", frame, (x, mid, door_z + 0.018), (leaf, h, 0.016))
        depth = max(0.042, face - door_z)
        details.box("Lift steel surround", frame, (side * (opening - 0.047) / 2, mid, door_z + depth / 2),
                    (0.047, h + 0.07, depth))
    details.box("Lift steel surround", frame, (0, base + 0.019, face - 0.047), (opening, 0.033, 0.22))
    for dz in (0, 0.035):
        details.box("Lift dark reveal", frame, (0, base + 0.038, face + dz), (width, 0.004, 0.009))
    depth = max(0.050, face - door_z + 0.04)
    details.box("Lift steel surround", frame, (0, top, door_z + depth / 2), (opening + 0.10, 0.093, depth))

    accessible = accessible_lift(feature)
    name = feature["name"] or ("无障碍电梯" if accessible else "直升电梯")
    panel_w = max(opening, 0.99)
    details.box("Lift dark reveal", frame, (0, top + 0.14, face), (panel_w, 0.24, 0.060))
    floor_indicator = " ".join((floor_name, "".join(directions))).strip()
    details.label(floor_indicator, frame, (-panel_w * 0.30, top + 0.14, face + 0.034),
                  fit_lettering(floor_indicator, panel_w * 0.34, 0.14), fascia=True)
    details.label(name, frame, (panel_w * 0.19, top + 0.14, face + 0.034),
                  fit_lettering(name, panel_w * 0.56, 0.135), fascia=True)

    y = base + min(1.04 if accessible else 1.15, h * 0.64)
    details.box("Lift steel surround", frame, (station_x, y, face), (0.15, 0.32, 0.023))
    buttons = directions or ("",)
    for i, arrow in enumerate(buttons):
        button_y = y + ((len(buttons) - 1) / 2 - i) * 0.13
        disc(details, "Lift dark reveal", frame, station_x, button_y, face + 0.019, 0.051)
        if arrow:
            details.label(arrow, frame, (station_x, button_y, face + 0.025),
                          fit_lettering(arrow, 0.071, 0.066), fascia=True)
    if accessible:
        accessible_symbol(details, frame, station_x, y + 0.32, face)
    return frame
