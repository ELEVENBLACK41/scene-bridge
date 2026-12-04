"""Build floor-local stairs from the mapped treads and paired escalator landings."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from math import atan2, ceil, hypot

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from shapely.geometry import Point, Polygon
from shapely.strtree import STRtree

from floor_geometry import Frame, footprint, oriented_frame


STAIR_MATERIALS = {
    "Stair nosing": ("#8697a1", None),
    "Escalator steps": ("#455563", None),
    "Escalator comb": ("#dbc184", None),
    "Escalator skirt": ("#8f9da7", None),
    "Escalator belt": ("#263943", None),
}


@dataclass
class Escalator:
    frame: Frame           # Origin at the entry; local +X runs uphill.
    length: float
    width: float
    rise: float
    landing: bool = False
    adjacent_floor: int | None = None
    adjacent_offset: float = 0

    def plan(self):
        half = self.width / 2
        return Polygon([self.frame.point(x=x, z=z)[::2] for x, z in
                        ((0, -half), (self.length, -half), (self.length, half), (0, half))])


def projection(polygon, dx, dz):
    values = [x * dx + z * dz for x, z in polygon.exterior.coords]
    return min(values), max(values)


def match_escalators(floors, origin):
    """Match adjacent storeys along the escalator axis, irrespective of feature order."""
    levels = sorted(floors, key=lambda floor: floor["elevation"])
    stops = [[(f["id"], footprint(f, origin)) for f in floor["features"] if f["typeId"] == 200003]
             for floor in levels]
    result = defaultdict(dict)
    for index, (lower, upper) in enumerate(zip(levels, levels[1:])):
        rise = upper["elevation"] - lower["elevation"]
        candidates = []
        for lower_id, foot in stops[index]:
            if lower_id in result[lower["id"]] or foot.geom_type != "Polygon":
                continue
            frame, length, width = oriented_frame(foot)
            for upper_id, head in stops[index + 1]:
                if head.geom_type != "Polygon":
                    continue
                end = head.centroid
                vx, vz = end.x - frame.x, end.y - frame.z
                distance = hypot(vx, vz)
                # A matching head lies along the long axis of the foot. Do not
                # stretch to a neighboring bank, or into an unrelated stairwell.
                lateral = abs(vz * frame.dx - vx * frame.dz)
                if (length < 1.2 * width or lateral > 0.48 * width or
                        not max(0.5 * length, rise * 1.3) < distance < rise * 6):
                    continue
                dx, dz = vx / distance, vz / distance
                head_sides = projection(head, -dz, dx)
                head_width = head_sides[1] - head_sides[0]
                if not 0.65 * width <= head_width <= 1.4 * width:
                    continue
                candidates.append((lateral / width + distance / (8 * rise), lower_id, upper_id,
                                   foot, head, frame, dx, dz, min(width, head_width)))
        for _, lo, hi, foot, head, foot_frame, dx, dz, width in sorted(candidates, key=lambda c: c[0]):
            if lo in result[lower["id"]] or hi in result[upper["id"]]:
                continue
            start = projection(foot, dx, dz)[0]
            stop, finish = projection(head, dx, dz)
            across = foot_frame.z * dx - foot_frame.x * dz
            def at(position):
                return Frame(position * dx - across * dz, position * dz + across * dx, dx, dz)
            result[lower["id"]][lo] = Escalator(at(start), stop - start, width, rise, adjacent_floor=upper["id"], adjacent_offset=-rise)
            result[upper["id"]][hi] = Escalator(at(stop), finish - stop, width, 0, landing=True, adjacent_floor=lower["id"], adjacent_offset=rise)
    return result


def beam(details, material, frame, start, end, z, depth, height):
    x0, y0 = start
    x1, y1 = end
    length = hypot(x1 - x0, y1 - y0)
    details.box(material, frame, ((x0 + x1) / 2, (y0 + y1) / 2, z),
                (length, height, depth), atan2(y1 - y0, x1 - x0))


def escalator_flow(run, bottom):
    # Every marker advances by precisely one pitch. End markers fold into
    # their combs so the first and last keyframes have the same silhouette.
    span = run.length - bottom
    count = max(2, round(hypot(span, run.rise) / 1.28))
    pitch = span / count
    rise_per_meter = run.rise / span
    rail_top = 0.89 + 0.036 * hypot(1, rise_per_meter) + 0.005
    positions, next_positions, faces = [], [], []
    for side in (-1, 1):
        z = side * (run.width / 2 - 0.065)
        for i in range(-1, count):
            start = len(positions)
            for phase, vertices in ((0, positions), (1, next_positions)):
                for along, across in ((0.13, 0.035), (0.42, 0.035), (0.42, -0.035), (0.13, -0.035)):
                    x = min(span, max(0, (i + phase + along) * pitch))
                    vertices.append(run.frame.point(bottom + x, rail_top + x * rise_per_meter, z + across))
            faces.extend(((start, start + 1, start + 2), (start, start + 2, start + 3)))
    mesh = trimesh.Trimesh(positions, faces, process=False)
    # Exported as a standard POSITION morph target by glb_templates.
    mesh.vertex_attributes["_ESCALATOR_DELTA"] = np.asarray(next_positions, np.float32) - np.asarray(positions, np.float32)
    mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name="Escalator guide light", baseColorFactor=[170, 223, 232, 255], metallicFactor=0, roughnessFactor=0.7))
    return mesh


@lru_cache(maxsize=1)
def step_material():
    # Separate atlas strips for the ribbed aluminium casting and its yellow nose.
    tile = Image.new("RGB", (256, 16), "#596875")
    draw = ImageDraw.Draw(tile)
    for x in range(0, 256, 8):
        draw.rectangle((x, 0, x + 1, 15), fill="#43535e")
        draw.line((x + 2, 0, x + 2, 15), fill="#75838d")
    draw.rectangle((0, 0, 255, 5), fill="#dfc382")
    return trimesh.visual.material.PBRMaterial(name="Moving escalator treads", baseColorTexture=tile,
                                               metallicFactor=0.12, roughnessFactor=0.72)


def moving_steps(run, foot, head):
    span = head - foot
    count = max(4, ceil(span / 0.39))
    pitch = span / count
    width = run.width * 0.88
    # Split the six faces so their normals remain level/vertical throughout the cycle,
    # including the instant that an entering step is fully concealed by the comb.
    cube = trimesh.creation.box()
    unit = cube.vertices[cube.faces].reshape(-1, 3) + 0.5
    face_normals = np.repeat(cube.face_normals, 3, axis=0) @ run.frame.matrix()[:3, :3].T

    def height(stop):
        # One pitch of flat belt at each end lets successive risers open and close.
        return 0.035 + run.rise * np.clip((stop - 1) / (count - 2), 0, 1)

    def pose(phase):
        solids = []
        for i in range(-1, count):
            front = foot + np.clip(i + phase, 0, count) * pitch
            back = foot + np.clip(i + phase + 1, 0, count) * pitch
            depth = back - front
            y = height(i + phase + 1)
            base = height(i + phase) - 0.035
            # A small separation between castings exposes the joint while moving.
            casting = unit * (depth * 0.992, y - base, width) + (front + depth * 0.004, base, -width / 2)
            nose = unit * (depth * 0.082, 0.006, width * 0.985) + (front + depth * 0.014, y, -width * 0.985 / 2)
            solids.extend((casting, nose))
        return trimesh.transform_points(np.concatenate(solids), run.frame.matrix()).astype(np.float32)

    start, end = pose(0), pose(1)
    repeats = count + 1
    triangles = np.arange(len(start)).reshape(-1, 3)
    normals = np.tile(face_normals, (2 * repeats, 1))
    mesh = trimesh.Trimesh(start, triangles, vertex_normals=normals, process=False)
    mesh.vertex_attributes["_ESCALATOR_DELTA"] = end - start
    u = np.tile(unit[:, 2], 2)
    v = np.repeat([0.26, 0.85], len(unit))
    uv = np.tile(np.column_stack([u, v]), (repeats, 1))
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=step_material())

    # Match the speed of the guide markers running alongside these steps.
    rail_span = run.length - foot
    rail_pitch = rail_span / max(2, round(hypot(rail_span, run.rise) / 1.28))
    return mesh, 2.1 * pitch / rail_pitch


def write_escalator_flows(scene, floor_name, prefix, flows, metadata):
    for index, (surface, mesh, period) in enumerate(flows):
        key = f"{prefix}_{surface}_{index}"
        scene.add_geometry(mesh, geom_name=key, node_name=key, parent_node_name=floor_name,
                           metadata={"kind": "detail", "role": "escalator flow", "surface": surface,
                                     "cycleSeconds": period, **metadata})


def add_escalator(details, run):
    frame, length, width = run.frame, run.length, run.width
    # In a matched pair the upper storey owns the exit comb and its short
    # horizontal balustrade. The ascending run meets that slab at its floor datum.
    bottom = min(1.05, length * 0.17)
    profile = [(0, 0), (length, 0)] if run.landing else [(0, 0), (bottom, 0), (length, run.rise)]
    if not run.landing:
        head = length - min(0.36, length * 0.065)
        steps, period = moving_steps(run, bottom, head)
        details.escalator_flows.extend((("belt", escalator_flow(run, bottom), 2.1), ("treads", steps, period)))
        # The landing plate covers the return path; only the working face is visible.
        details.box("Escalator skirt", frame, ((head + length) / 2, run.rise + 0.022, 0),
                    (length - head, 0.042, width - 0.12))
        for x, y in ((bottom, 0), (head, run.rise)):
            details.box("Escalator comb", frame, (x, y + 0.049, 0), (0.047, 0.012, width - 0.17))
    for (x0, y0), (x1, y1) in zip(profile, profile[1:]):
        flat = y0 == y1
        span = x1 - x0
        if flat:
            details.box("Escalator skirt", frame, ((x0 + x1) / 2, y0 + 0.022, 0), (span, 0.042, width - 0.12))
            for i in range(1, max(2, ceil(span / 0.12))):
                x = x0 + i * span / max(2, ceil(span / 0.12))
                details.box("Escalator steps", frame, (x, y0 + 0.046, 0), (0.012, 0.008, width - 0.23))
        else:
            # Allow room under the first, still-flat casting for its riser to emerge.
            clearance = 0.16 + run.rise / max(2, ceil(span / 0.39) - 2)
            beam(details, "Escalator skirt", frame, (x0, y0 - clearance), (x1, y1 - clearance), 0, width - 0.08, 0.27)
        for side in (-1, 1):
            z = side * (width / 2 - 0.065)
            for material, elevation, thick, height in (
                ("Escalator skirt", 0.12, 0.105, 0.22),
                ("Window glass", 0.50, 0.045, 0.74),
                ("Escalator belt", 0.89, 0.09, 0.072),
            ):
                beam(details, material, frame, (x0, y0 + elevation), (x1, y1 + elevation), z, thick, height)


def uphill_frame(frame, length, walkways):
    """Place the foot of an unsegmented flight at the nearer navigation approach."""
    if not walkways.is_empty:
        near = Point(frame.point(x=-length * 0.6)[::2])
        far = Point(frame.point(x=length * 0.6)[::2])
        if walkways.distance(far) < walkways.distance(near):
            return Frame(frame.x, frame.z, -frame.dx, -frame.dz)
    return frame


def local_escalator(polygon, top, walkways):
    # For single-storey uploads keep the whole unit in its known footprint.
    frame, length, width = oriented_frame(polygon)
    frame = uphill_frame(frame, length, walkways)
    x, _, z = frame.point(x=-length / 2)
    rise = min(max(top, length * 0.28), length * 0.48)
    return Escalator(Frame(x, z, frame.dx, frame.dz), length, width, rise)


def add_walking_flights(details, features, polygons):
    # Thin, nearly rectangular source strips are individual treads. Larger
    # irregular polygons between them are landings and retain their exact shape.
    steps = []
    for f in features:
        if f["typeId"] == 200005:
            polygon = polygons[id(f)]
            if polygon.geom_type != "Polygon":
                continue
            frame, width, depth = oriented_frame(polygon)
            if 0.12 < depth <= 1.05 and width >= 1.5 * depth and polygon.area > 0.90 * width * depth:
                steps.append((frame, width, depth, f, polygon))
    tree = STRtree([step[4] for step in steps])
    remaining = set(range(len(steps)))
    while remaining:
        group = [remaining.pop()]
        for index in group:
            frame, _, _, _, polygon = steps[index]
            for j in tree.query(polygon, predicate="dwithin", distance=0.09):
                if j not in remaining:
                    continue
                other = steps[j][0]
                across = (other.x - frame.x) * frame.dx + (other.z - frame.z) * frame.dz
                if abs(across) <= 0.20 and abs(frame.dx * other.dx + frame.dz * other.dz) > 0.965:
                    remaining.remove(j)
                    group.append(j)
        if len(group) < 2:
            continue
        ordered = sorted((steps[j] for j in group), key=lambda step: step[3]["sourceHeight"])
        first, last = ordered[0][0], ordered[-1][0]
        length = hypot(last.x - first.x, last.z - first.z)
        if length <= 0.18 or ordered[-1][3]["sourceHeight"] - ordered[0][3]["sourceHeight"] <= 0.05:
            continue
        dx, dz = (last.x - first.x) / length, (last.z - first.z) / length
        direction = Frame(first.x, first.z, dx, dz)
        previous = ordered[0][3]["sourceHeight"] * 2 - ordered[1][3]["sourceHeight"]
        start_height = previous
        for frame, width, depth, f, _ in ordered:
            height = f["sourceHeight"]
            half = (height + previous) * 0.5
            tread = Frame(frame.x, frame.z, dx, dz)
            if half > f["sourceBaseHeight"] and height > half + 0.005:
                # Preserve the lower half as the original identifiable source node.
                details.plinths[f["id"]] = (f["sourceBaseHeight"], half)
                details.box("Stone treads", tread, (depth / 4, (height + half) / 2, 0),
                            (depth * 0.50, height - half, width * 0.995))
                for x, y in ((-depth / 2 + 0.028, half), (0.028, height)):
                    details.box("Stair nosing", tread, (x, y + 0.005, 0), (0.035, 0.01, width * 0.96))
            previous = height
        x0, x1 = -ordered[0][2] / 2, length + ordered[-1][2] / 2
        y0, y1 = start_height + 0.77, previous + 0.77
        rail_width = min(step[1] for step in ordered)
        for side in (-1, 1):
            z = side * (rail_width / 2 - 0.10)
            beam(details, "Brushed steel", direction, (x0, y0), (x1, y1), z, 0.045, 0.045)
            for i in (0, len(ordered) - 1):
                frame, _, _, f, _ = ordered[i]
                x = hypot(frame.x - first.x, frame.z - first.z)
                rail = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
                h = rail - f["sourceHeight"]
                details.box("Brushed steel", direction, (x, rail - h / 2, z), (0.035, h, 0.035))
    return tree
