"""Continuous civic guide inlays and the soft falloff around their animated lamps."""

from collections import defaultdict
from math import ceil, tau

import numpy as np
import trimesh
from PIL import Image
from shapely import get_parts, union_all
from shapely.geometry import Point


GUIDE_RADIUS = 0.046
FLOW_RADIUS = 0.038
FLOW_PITCH = 6.4
FLOW_SECONDS = 4.0
FLOW_ATTRIBUTES = tuple(f"_GUIDE_{n}_{axis}" for n in (1, 2, 3) for axis in ("COS", "SIN"))


def guide_layers(routes, walkable, surfaces):
    trace = union_all([line for line, _ in routes]).buffer(GUIDE_RADIUS).intersection(walkable)
    by_height = defaultdict(list)
    for polygon, height in surfaces:
        if polygon.intersects(trace):
            by_height[height].append(polygon)
    for height in sorted(by_height, reverse=True):
        surface = union_all(by_height[height])
        yield height, trace.intersection(surface)
        trace = trace.difference(surface)
    yield 0, trace


def sample_strip(line):
    # Preserve every bend, adding enough sections along long straights for a smooth wave.
    coords = np.asarray(line.coords)
    steps = np.diff(coords, axis=0)
    lengths = np.linalg.norm(steps, axis=1)
    chunks = [point + np.arange(n)[:, None] * step / n for point, step, length in zip(coords, steps, lengths)
              if length > 1e-7 and (n := ceil(length / 0.24))]
    if not chunks:
        return None
    points = np.vstack([*chunks, coords[-1]])
    steps = np.diff(points, axis=0)
    lengths = np.linalg.norm(steps, axis=1)
    tangents = steps / lengths[:, None]
    tangent = np.vstack([tangents[0], tangents[:-1] + tangents[1:], tangents[-1]])
    normal = tangent[:, [1, 0]] * [-1, 1]
    normal /= np.maximum(np.linalg.norm(normal, axis=1)[:, None], 1e-7)
    return points, normal, np.r_[0, lengths.cumsum()]


def guide_mesh(strips, gold=False):
    if not strips:
        return None
    positions, faces, uv = [], [], []
    deltas = [[] for _ in FLOW_ATTRIBUTES]
    count = 0
    for points, normal, distance, height in strips:
        # Two overlapping lobes make a bright leading head and a longer, paler tail.
        # The coefficients expand ((1 + cos(angle)) / 2) squared and cubed.
        for width, shift, coeff, row, lift in (
            (FLOW_RADIUS, 0.70, (3/8, 1/2, 1/8, 0), 0.25, 0.012),
            (FLOW_RADIUS * 0.89, -0.18, (10/32, 15/32, 6/32, 1/32), 0.75, 0.015),
        ):
            angle = tau * distance / FLOW_PITCH + shift
            centers = np.column_stack((points[:, 0], np.full(len(points), height + lift), points[:, 1]))
            right = width * np.column_stack((normal[:, 0], np.zeros(len(points)), normal[:, 1]))
            across = np.stack((-right, right), axis=1)
            positions.append((centers[:, None] + coeff[0] * across).reshape(-1, 3))
            uv.append(np.tile(((0.015, row), (0.985, row)), (len(points), 1)))
            for n in (1, 2, 3):
                for k, basis in enumerate((np.cos(n * angle), np.sin(n * angle))):
                    deltas[2 * (n - 1) + k].append((coeff[n] * basis[:, None, None] * across).reshape(-1, 3))
            i = count + 2 * np.arange(len(points) - 1)
            faces.append(np.column_stack((i, i + 1, i + 2, i + 2, i + 1, i + 3)).reshape(-1, 3))
            count += 2 * len(points)

    # Stationary arclength sections change width in a phase-shifted wave. A single mesh and
    # six standard POSITION targets carry the traveling streak around every corner on a floor.
    mesh = trimesh.Trimesh(np.vstack(positions), np.vstack(faces), process=False)
    for key, values in zip(FLOW_ATTRIBUTES, deltas):
        mesh.vertex_attributes[key] = np.vstack(values).astype("<f4")
    u = np.linspace(-1, 1, 32)
    blend = np.clip(1.30 - np.abs(u) ** 2, 0, 1)[:, None]
    edge = np.array([247, 214, 163] if gold else [157, 211, 255])
    gradient = ((216, 106, 38), (239, 162, 76)) if gold else ((52, 143, 255), (93, 168, 252))
    # glTF texture V=0 addresses the image top after trimesh's UV conversion.
    atlas = np.vstack([np.tile(edge + blend * (np.array(rgb) - edge), (8, 1, 1))
                       for rgb in gradient]).astype("uint8")
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.vstack(uv), material=trimesh.visual.material.PBRMaterial(
        name="Traveling gold guide" if gold else "Traveling blue guide",
        baseColorTexture=Image.fromarray(atlas), metallicFactor=0, roughnessFactor=1))
    return mesh


def add_guide_inlay(details, routes, walkable, surfaces):
    if not routes:
        return
    # Use a common phase at every junction even where a longer loop rejoins a short branch.
    node_distances = {}
    for route, start in routes:
        for point, distance in ((route.coords[0], start), (route.coords[-1], start + route.length)):
            node_distances[point] = min(node_distances.get(point, distance), distance)
    strips = []
    for height, layer in guide_layers(routes, walkable, surfaces):
        details.inlay("Route guide inlay", layer, height + 0.008)
        visible = [part for part in get_parts(layer) if part.geom_type == "Polygon" and part.area >= 0.025]
        safe = union_all(visible).buffer(-FLOW_RADIUS - 0.0003)
        if safe.is_empty:
            continue
        for route, _ in routes:
            start = node_distances[route.coords[0]]
            delta = node_distances[route.coords[-1]] - start
            span = delta + FLOW_PITCH * round((route.length - delta) / FLOW_PITCH)
            if span <= 0:
                span += FLOW_PITCH
            for fragment in get_parts(route.intersection(safe)):
                if fragment.geom_type != "LineString" or fragment.length < 0.035:
                    continue
                samples = sample_strip(fragment)
                if samples is None:
                    continue
                points, normal, along = samples
                # GEOS can return a reversed or split section; recover its original metric phase.
                mid = Point((points[0] + points[1]) / 2)
                forward = route.project(Point(points[1])) >= route.project(mid)
                metric = route.project(mid) + (1 if forward else -1) * (along - along[1] / 2)
                strips.append((points, normal, start + metric * span / route.length, height))
    details.route_flow = guide_mesh(strips, gold=details.civic_style == "civic-party")


def write_lamp_halos(scene, floor_name, lights, radius, gold=False):
    # Bake the colored floor reflection too, so a standard GLB viewer can show it.
    width = radius * 3.4
    vertices, uv, faces = [], [], []
    for (x, y, z), _ in lights:
        start = len(vertices)
        for dx, dz, u, v in ((-1, -1, 0, 0), (-1, 1, 0, 1), (1, 1, 1, 1), (1, -1, 1, 0)):
            vertices.append((x + dx * width, y - 0.019, z + dz * width))
            uv.append((u, v))
        faces.extend(((start, start + 1, start + 2), (start, start + 2, start + 3)))

    axis = np.linspace(-1, 1, 64)
    distance = np.hypot(axis[:, None], axis[None, :])
    rgba = np.empty((64, 64, 4), dtype=np.uint8)
    rgba[:, :, :3] = (249, 162, 55) if gold else (81, 163, 255)
    rgba[:, :, 3] = np.rint(155 * np.maximum(1 - distance, 0) ** 1.8)
    material = trimesh.visual.material.PBRMaterial(
        name="Route lamp halo", baseColorTexture=Image.fromarray(rgba), alphaMode="BLEND",
        metallicFactor=0, roughnessFactor=1,
    )
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv), material=material)
    name = f"{floor_name}_route_lamp_halos"
    scene.add_geometry(mesh, node_name=name, geom_name=name, parent_node_name=floor_name,
                       metadata={"kind": "detail", "role": "route lamp halos"})
