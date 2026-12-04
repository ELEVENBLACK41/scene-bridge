"""Build floor-local architectural details using the source feature footprints."""

from collections import defaultdict
from math import atan2, hypot, pi

import numpy as np
import trimesh
from shapely import union_all
from shapely.affinity import translate
from shapely.geometry import Point, Polygon
from shapely.ops import nearest_points

from civic_details import CivicFittings, WAITING_NAMES
from civic_monument import entrance_trim
from civic_queue import write_queue_displays
from civic_ribbon import write_entrance_ribbons
from civic_stairs import uphill_frame, STAIR_MATERIALS, add_escalator, add_walking_flights, local_escalator, write_escalator_flows
from civic_online import STAFF_MATERIALS, place_online_services
from civic_route_lights import add_guide_inlay, write_lamp_halos
from civic_roofs import office_roof_heights
from civic_exhibition import WALL_MATERIALS, culture_walls, service_station
from civic_equipment import EQUIPMENT_MATERIALS, civic_appliances
from civic_lifts import LIFT_MATERIALS, LIFT_TYPES, add_landing, top_badge, write_lift_badges
from floor_geometry import Frame, footprint, is_entrance, oriented_frame
from civic_templates import destination_role
from floor_labels import fit_lettering, lettering_size, write_labels
from floor_navigation import circulation_routes, navigation_graph
from palette_templates import is_storefront_accent, linear_rgb


STAIRS = {200003, 200005}
ROOF_FONT_SIZE = 1.15
ROOF_LINE_GAP = 0.16
DETAIL_MATERIALS = {
    **STAIR_MATERIALS,
    **LIFT_MATERIALS,
    **EQUIPMENT_MATERIALS,
    **WALL_MATERIALS,
    **STAFF_MATERIALS,
    "Gilt relief": ("#efb852", None),
    "Exhibit bronze": ("#785745", None),
    "Window glass": ("#a8d6df", None),
    "Seat upholstery": ("#385e86", None),
    "Brushed steel": ("#9ba9ae", None),
    "Room plaques": ("#234376", None),
    "Monitor": ("#344757", None),
    "Workstation screen": ("#c5e7f6", "#587b91"),
    "Screen header": ("#5c9cca", None),
    "Keyboard keys": ("#8397a3", None),
    "Bronze frames": ("#4d4136", None),
    "Champagne metal": ("#b8a48c", None),
    "Stone treads": ("#a29687", None),
    "Display glass": ("#e1bd93", "#ffd7ae"),
    "Entrance fascia": ("#215683", None),
    "Entrance glow": ("#ffd9ad", "#ffcd94"),
    "Storefront lights": ("#f0d7b0", "#f9d7a8"),
    "Portal and handrail lights": ("#eec595", "#ffc577"),
    "Route guide inlay": ("#aedbff", None),
    "Route lamp rims": ("#a8947b", "#846f52"),
    "Roof edging": ("#c4b6a7", None),
    "Plinth shadows": ("#978776", None),
    "Warm figures": ("#e6d6c2", None),
    "Clay figures": ("#b0826e", None),
    "Olive figures": ("#8b9180", None),
}


def feature_role(feature):
    name, type_id = feature["name"] or "", feature["typeId"]
    if is_entrance(feature):
        return "entrance"
    if type_id in STAIRS:
        return "stairs"
    if type_id and 100000 <= type_id < 200000 and name and name.strip():
        return "store"
    return None


class FloorDetails:
    def __init__(self, civic_style=None):
        self.civic_style = civic_style
        self.civic = bool(civic_style)
        self.route_radius = 0.12 if self.civic else 0.24
        self.plinths = {}
        self.meshes = defaultdict(list)
        self.labels = []
        self.route_lights = []
        self.route_flow = None
        self.service_displays = []
        self.queue_displays = []
        self.entrance_ribbons = []
        self.exhibitions = {}
        self.escalator_meshes = {}
        self.lift_badges = []
        self.escalator_flows = []

    def add(self, role, mesh, frame):
        mesh.apply_transform(frame.matrix())
        self.meshes[role].append(mesh)

    def box(self, role, frame, position, dimensions, angle=0):
        transform = trimesh.transformations.rotation_matrix(angle, [0, 0, 1])
        transform[:3, 3] = position
        self.add(role, trimesh.creation.box(dimensions, transform=transform), frame)

    def cylinder(self, role, frame, position, radius, height, sections=8):
        transform = trimesh.transformations.rotation_matrix(-pi / 2, [1, 0, 0])
        transform[:3, 3] = position
        self.add(role, trimesh.creation.cylinder(radius, height, sections=sections, transform=transform), frame)

    def sphere(self, role, frame, position, radius):
        mesh = trimesh.creation.icosphere(subdivisions=1, radius=radius)
        mesh.apply_translation(position)
        self.add(role, mesh, frame)

    def inlay(self, role, surface, y):
        polygons = list(surface.geoms) if hasattr(surface, "geoms") else [surface]
        for polygon in polygons:
            if polygon.geom_type != "Polygon" or polygon.area < 0.025:
                continue
            points, faces = trimesh.creation.triangulate_polygon(polygon, engine="earcut")
            vertices = np.column_stack((points[:, 0], np.full(len(points), y), points[:, 1]))
            mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
            if mesh.face_normals[:, 1].mean() < 0:
                mesh.invert()
            self.meshes[role].append(mesh)

    def label(self, text, frame, position, size, fascia=False, light_text=False, ink=None):
        x, y, z = position
        w, h = size[0] / 2, size[1] / 2
        if fascia:
            corners = [frame.point(x + dx, y + dy, z) for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
        else:
            corners = [frame.point(x + dx, y, z + dz) for dx, dz in ((-w, h), (w, h), (w, -h), (-w, -h))]
        if ink is None:
            ink = ("#ffffff" if self.civic else "#f7ead8") if fascia or light_text else "#51453b"
        self.labels.append((text, corners, ink))

    def write_meshes(self, scene, floor_name, prefix, extra_metadata):
        write_escalator_flows(scene, floor_name, prefix, self.escalator_flows, extra_metadata)
        for role, meshes in self.meshes.items():
            color, glow = DETAIL_MATERIALS[role]
            material = trimesh.visual.material.PBRMaterial(
                name=role, baseColorFactor=[*linear_rgb(color), 1],
                emissiveFactor=linear_rgb(glow) if glow else None,
                metallicFactor=0, roughnessFactor=0.73,
            )
            if role == "Gilt relief":
                material.metallicFactor = 0.36
                material.roughnessFactor = 0.42
            elif role == "Window glass":
                material.baseColorFactor = [153, 205, 220, 78]
                material.alphaMode = "BLEND"
                material.roughnessFactor = 0.14
                material.doubleSided = True
            elif role in ("Lift steel doors", "Lift steel surround"):
                material.metallicFactor = 0.28
                material.roughnessFactor = 0.40
            mesh = trimesh.util.concatenate(meshes)
            if role in {"Bronze frames", "Champagne metal", "Stone treads", "Display glass"}:
                mesh = trimesh.graph.smooth_shade(mesh, angle=np.radians(32), facet_minarea=None)
            mesh.visual = trimesh.visual.TextureVisuals(material=material)
            name = f"{prefix}_{role.replace(' ', '_')}"
            scene.add_geometry(mesh, node_name=name, geom_name=name, parent_node_name=floor_name,
                               metadata={"kind": "detail", "role": role, **extra_metadata})

    def write(self, scene, floor_name):
        for wall in self.exhibitions.values():
            wall.write(scene, floor_name, self)
        write_entrance_ribbons(scene, floor_name, self.entrance_ribbons)
        write_queue_displays(scene, floor_name, self.queue_displays)
        write_lift_badges(scene, floor_name, self.lift_badges, party=self.civic_style == "civic-party")
        self.write_meshes(scene, floor_name, floor_name, {})
        for adjacent, (offset, parts) in self.escalator_meshes.items():
            parts.write_meshes(scene, floor_name, f"{floor_name}_escalator_{adjacent}", {
                "adjacentEscalatorFloor": adjacent, "adjacentFloorOffset": offset,
            })
        write_labels(scene, floor_name, self.labels, civic=self.civic)
        for display in self.service_displays:
            display.write(scene, floor_name)
        if self.route_flow is not None:
            name = f"{floor_name}_traveling_guide"
            scene.add_geometry(self.route_flow, node_name=name, geom_name=name, parent_node_name=floor_name,
                               metadata={"kind": "detail", "role": "route flow", "floor": floor_name})
        if self.route_lights:
            if self.civic:
                write_lamp_halos(scene, floor_name, self.route_lights, self.route_radius,
                                 gold=self.civic_style == "civic-party")
            material = trimesh.visual.material.PBRMaterial(
                name="Route lamp glow", baseColorFactor=[*linear_rgb("#e6bd8a"), 1],
                emissiveFactor=linear_rgb("#ffcf8a"), metallicFactor=0, roughnessFactor=0.5,
            )
            lamp = trimesh.creation.cylinder(self.route_radius, 0.028, sections=16)
            if self.civic:
                # A flush luminous disc has no shaded side wall around the pulse.
                lamp.update_faces(lamp.face_normals[:, 2] > 0.99)
                lamp.remove_unreferenced_vertices()
            lamp.apply_transform(trimesh.transformations.rotation_matrix(-pi / 2, [1, 0, 0]))
            lamp.visual = trimesh.visual.TextureVisuals(material=material)
            geometry_name = f"{floor_name}_route_lamp"
            scene.geometry[geometry_name] = lamp
            for index, (point, phase) in enumerate(self.route_lights):
                scene.graph.update(frame_from=floor_name, frame_to=f"{geometry_name}_{index}",
                                   geometry=geometry_name, translation=point,
                                   metadata={"kind": "detail", "role": "route lamp", "phase": phase})


def add_entrance(details, frame, width, text, civic=False):
    width = min(width, 13)
    height, post_width = 3.25, 0.29
    label = text or "出入口"
    lines = [label]
    if civic:
        label = label.replace("%rn%", " ").strip()
        lines = [label]
        if len(label) >= 8 and fit_lettering(label, width * 0.92, 0.42)[1] < 0.30:
            for ending in ("办公出入口", "疏散出口", "主出入口", "出入口"):
                if label.endswith(ending) and len(label) > len(ending):
                    lines = [label[:-len(ending)], ending]
                    break
    # A taller lintel gives the wordmark sufficient visual weight at the normal map zoom.
    header = (0.54 if len(lines) == 1 else 0.86) if civic else post_width
    for direction in (-1, 1):
        x = direction * (width - post_width) / 2
        details.box("Entrance glow", frame, (x, (height - header) / 2, 0),
                    (post_width, height - header, 0.34))
    decorated = civic and width >= 2.6 and label in ("办公主出入口", "服务大厅出入口", "主出入口", "出入口")
    fascia = "Exhibit lacquer" if decorated else "Entrance fascia"
    details.box(fascia if civic else "Entrance glow", frame,
                (0, height - header / 2, 0), (width, header, 0.34))
    details.box("Champagne metal", frame, (0, 0.016, 0), (width, 0.028, 0.62))
    if decorated:
        details.box("Gilt stamping", frame, (0, height - header, 0), (width, 0.034, 0.37))
        entrance_trim(details, frame, width, height, header)
    elif details.civic_style == "civic-party":
        details.box("Champagne metal", frame, (0, height - header, 0), (width, 0.034, 0.37))
    if details.civic_style == "civic-assembly" and width >= 3:
        # End the capitals below the fascia so the name stays visible from either side.
        shaft = height - header - 0.15
        for side in (-1, 1):
            x = side * (width - post_width) / 2
            details.cylinder("Stone treads", frame, (x, shaft / 2, 0), 0.22, shaft, sections=16)
            details.box("Champagne metal", frame, (x, shaft + 0.075, 0), (0.56, 0.15, 0.54))
    if civic:
        line_height = header / len(lines)
        for side in (1, -1):
            face = Frame(frame.x, frame.z, side * frame.dx, side * frame.dz)
            for row, line in enumerate(lines):
                y = height - line_height * (row + 0.5)
                size = fit_lettering(line, width * 0.92, line_height * 0.79)
                details.label(line, face, (0, y, 0.18), size, fascia=True)
    else:
        details.label(label, frame, (0, 0.032, 0), fit_lettering(label, width * 0.76, 0.52))


def add_stairs(details, frame, length, width, top, escalator):
    width = min(width * 0.9, 3.5 if escalator else 3.2)
    length *= 0.92
    rise = min(max(top, 1.5), 3.25, length * 0.46)
    count = max(5, min(19, round(length / 0.61)))
    run = length / count
    angle = atan2(rise, length)
    for index in range(count):
        x = -length / 2 + (index + 0.5) * run
        y = rise * (index + 1) / count
        details.box("Stone treads", frame, (x, y * 0.5, 0), (run, y, width - 0.24))
        details.box("Champagne metal", frame, (x - run * 0.44, y + 0.012, 0), (0.055, 0.025, width - 0.26))
    for side in (-1, 1):
        z = side * (width / 2 - 0.055)
        details.box("Bronze frames", frame, (0, rise / 2 + 0.24, z), (hypot(length, rise), 0.55, 0.19), angle)
        details.box("Champagne metal", frame, (0, rise / 2 + 0.82, z), (hypot(length, rise), 0.10, 0.18), angle)
        if escalator:
            details.box("Portal and handrail lights", frame, (0, rise / 2 + 0.74, z),
                        (hypot(length, rise) * 0.98, 0.044, 0.21), angle)
        for ratio in (-0.44, -0.15, 0.15, 0.44):
            details.box("Bronze frames", frame, (length * ratio, rise * (ratio + 0.5) + 0.54, z), (0.067, 0.46, 0.067))
    return rise


def roof_label_options(name):
    yield (name,)
    # Prefer word boundaries, then balance the lengths of the two lines.
    cuts = sorted(range(1, len(name)), key=lambda cut: (
        not (name[cut - 1].isspace() or name[cut].isspace()), abs(len(name) - 2 * cut),
    ))
    for cut in cuts:
        yield name[:cut].rstrip(), name[cut:].lstrip()


def centered_roof_label(roof, center, outlines):
    off_center = []
    for lines, depth, outline in outlines:
        if roof.covers(translate(outline, xoff=center.x, yoff=center.y)):
            return center, lines, depth
        off_center.append((lines, depth, outline))
    if not off_center:
        return None

    # On an irregular roof, find the closest center that leaves room for the entire label.
    safe = roof.buffer(-0.001)
    best = None
    for lines, depth, outline in off_center:
        centers = safe
        for x, z in list(outline.exterior.coords)[:-1]:
            centers = centers.intersection(translate(safe, xoff=-x, yoff=-z))
            if centers.is_empty:
                break
        if centers.is_empty:
            continue
        for point in (nearest_points(center, centers)[1], centers.representative_point()):
            distance = center.distance(point)
            if (best is None or distance < best[0]) and roof.covers(translate(outline, xoff=point.x, yoff=point.y)):
                best = distance, point, lines, depth
    return best[1:] if best else None


def roof_label_outlines(name, axis, width, depth):
    for option in roof_label_options(name):
        lines = [(text, *lettering_size(text, ROOF_FONT_SIZE)) for text in option]
        label_width = max(line_width for _, line_width, _ in lines)
        label_depth = sum(line_depth for _, _, line_depth in lines) + (len(lines) - 1) * ROOF_LINE_GAP
        if label_width > width * 0.73 or label_depth > depth * (0.60 if len(lines) > 1 else 0.52):
            continue
        outline = Polygon([axis.point(x * label_width / 2, 0, z * label_depth / 2)[::2]
                           for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        yield lines, label_depth, outline


def add_roof_label(details, feature, polygon, frame, width, depth, screen_right):
    name = (feature["name"] or "").replace("%rn%", " ").strip()
    if not name or width < 0.8 or depth < 0.55:
        return
    inset = polygon.buffer(-min(0.42, depth * 0.10), join_style="mitre")
    roof = inset if inset.geom_type == "Polygon" and not inset.is_empty else polygon
    facing = 1 if frame.dx * screen_right[0] + frame.dz * screen_right[1] >= 0 else -1
    axis = Frame(0, 0, frame.dx * facing, frame.dz * facing)
    outlines = roof_label_outlines(name, axis, width, depth)
    layout = centered_roof_label(roof, polygon.centroid, outlines)
    if layout is None:
        return
    center, lines, block_depth = layout
    frame = Frame(center.x, center.y, axis.dx, axis.dz)
    height = feature["sourceHeight"] + 0.026
    light_text = is_storefront_accent(feature)
    z = -block_depth / 2
    for text, line_width, line_depth in lines:
        details.label(text, frame, (0, height, z + line_depth / 2), (line_width, line_depth), light_text=light_text)
        z += line_depth + ROOF_LINE_GAP


def storefront_frame(polygon, solids, walkways):
    corners = list(polygon.simplify(0.13, preserve_topology=True).exterior.coords)
    result = None
    best = 0
    for (x1, z1), (x2, z2) in zip(corners, corners[1:]):
        length = hypot(x2 - x1, z2 - z1)
        if length < 3.1:
            continue
        x, z = (x1 + x2) / 2, (z1 + z2) / 2
        dx, dz = (x2 - x1) / length, (z2 - z1) / length
        outward = Point(x - dz * 0.55, z + dx * 0.55)
        if polygon.covers(outward):
            dx, dz = -dx, -dz
            outward = Point(x - dz * 0.55, z + dx * 0.55)
        if solids.covers(outward):
            continue
        clearance = walkways.distance(outward) if not walkways.is_empty else 8
        score = length / (1 + clearance / 7)
        if score > best:
            best, result = score, (Frame(x, z, dx, dz), length)
    return result


def add_storefront(details, frame, length, top, name, lit):
    width = min(length * 0.87, 13.5)
    canopy_y = top - 0.27
    details.box("Bronze frames", frame, (0, canopy_y, 0.19), (width + 0.22, 0.37, 0.57))
    details.box("Champagne metal", frame, (0, canopy_y - 0.2, 0.44), (width, 0.045, 0.10))
    if lit:
        details.box("Storefront lights", frame, (0, canopy_y - 0.16, 0.468), (width * 0.82, 0.064, 0.055))
    details.box("Display glass", frame, (0, canopy_y * 0.46, 0.15), (width, canopy_y * 0.92, 0.32))
    details.box("Bronze frames", frame, (0, 0.11, 0.25), (width, 0.22, 0.26))
    bays = max(3, min(7, round(width / 1.55)))
    for index in range(bays + 1):
        x = width * (index / bays - 0.5)
        details.box("Bronze frames", frame, (x, canopy_y / 2, 0.29), (0.095, canopy_y, 0.14))
    for x in (-0.57, 0.57):
        details.box("Bronze frames", frame, (x, canopy_y * 0.45, 0.34), (0.07, canopy_y * 0.88, 0.13))
        details.box("Champagne metal", frame, (x * 0.42, canopy_y * 0.44, 0.36), (0.05, 0.33, 0.08))
    label = name.replace("%rn%", " ").strip()
    details.label(label, frame, (0, canopy_y + 0.025, 0.49), fit_lettering(label, width * 0.8, 0.31), fascia=True)


def add_figure(details, frame, index):
    role = ("Warm figures", "Clay figures", "Olive figures")[index % 3]
    details.cylinder("Plinth shadows", frame, (0, 0.017, 0), 0.38, 0.012, sections=10)
    for side in (-1, 1):
        details.box("Bronze frames", frame, (side * 0.105, 0.33, side * 0.05), (0.13, 0.65, 0.17), side * 0.045)
        details.box(role, frame, (side * 0.28, 1.05, 0), (0.11, 0.48, 0.14), -side * 0.16)
    details.cylinder(role, frame, (0, 0.98, 0), 0.225, 0.68)
    details.sphere("Warm figures", frame, (0, 1.48, 0), 0.135)


def add_circulation(details, routes, slab, solids, surfaces=()):
    people = []
    lamp_points = []
    if details.civic:
        add_guide_inlay(details, routes, slab.difference(solids), surfaces)
    spacing = 2.65
    for route, phase_distance in routes:
        lamp_count = max(1, round(route.length / spacing))
        for index, distance in enumerate(np.linspace(route.length / (lamp_count * 2),
                                                     route.length - route.length / (lamp_count * 2), lamp_count)):
            point = route.interpolate(distance)
            before, after = route.interpolate(max(0, distance - 0.37)), route.interpolate(distance + 0.37)
            dx, dz = after.x - before.x, after.y - before.y
            if (hypot(dx, dz) < 0.1 or not slab.covers(point) or solids.covers(point)
                    or any(hypot(point.x - x, point.y - z) < 1.3 for x, z in lamp_points)):
                continue
            size = hypot(dx, dz)
            frame = Frame(point.x, point.y, dx / size, dz / size)
            lamp_points.append((point.x, point.y))
            surface_y = max((height for polygon, height in surfaces if polygon.covers(point)), default=0)
            if not details.civic:
                details.cylinder("Route lamp rims", frame, (0, surface_y + 0.014, 0),
                                 details.route_radius * (4 / 3), 0.025, sections=16)
            details.route_lights.append((frame.point(y=surface_y + 0.032), round((phase_distance + distance) / spacing) % 12))
            if len(people) < 22 and index % 4 == 1:
                for offset in (1.6, -1.8):
                    x, _, z = frame.point(z=offset)
                    person = Point(x, z)
                    if slab.distance(person) == 0 and person.distance(solids) > 0.42:
                        people.append(Frame(x, z, frame.dx, frame.dz))
                        break
    for index, frame in enumerate(people):
        add_figure(details, frame, index)


def prepare_floor_details(floor, origin, civic_style=None, lift_directions=(), escalators=None):
    features = floor["features"]
    polygons = {id(feature): footprint(feature, origin) for feature in features}
    slab = union_all([polygons[id(feature)] for feature in features if feature["kind"] == "extent"])
    min_x, min_z, max_x, max_z = slab.bounds
    screen_right = (0.31, -1) if max_z - min_z > max_x - min_x else (1, -0.31)
    solids = union_all([polygons[id(feature)] for feature in features
                        if feature["kind"] == "model" and (feature["sourceHeight"] > 0.85 or
                            (civic_style and feature["typeId"] == 200111 and feature["sourceHeight"] > 0.4) or
                            (civic_style and feature["typeId"] in (200501, 200502, 200503)))
                        and feature_role(feature) != "stairs"])
    points, graph, walkways = navigation_graph(floor.get("navigation"), origin)
    details = FloorDetails(civic_style)
    if civic_style:
        details.exhibitions = culture_walls(details, features, polygons, walkways)
        details.office_roofs = office_roof_heights(features, polygons)
        walls = union_all([polygons[id(feature)] for feature in features if feature["typeId"] in (300000, 300001)])
        details.plinths = civic_appliances(details, features, polygons, walkways, walls)
    fittings = CivicFittings(features, polygons, screen_right, walkways) if civic_style else None
    replacements, entrances, transfers = set(), [], []
    shop_footprints = {}
    escalator_plans = []
    mapped_treads = add_walking_flights(details, features, polygons) if civic_style else None
    for feature in features:
        polygon = polygons[id(feature)]
        if civic_style and feature["typeId"] == 200003 and polygon.geom_type == "Polygon":
            run = (escalators or {}).get(feature["id"]) or local_escalator(polygon, feature["sourceHeight"], walkways)
            parts = details
            if run.adjacent_floor is not None:
                if run.adjacent_floor not in details.escalator_meshes:
                    details.escalator_meshes[run.adjacent_floor] = run.adjacent_offset, FloorDetails(civic_style)
                _, parts = details.escalator_meshes[run.adjacent_floor]
            add_escalator(parts, run)
            escalator_plans.append(run.plan())
            transfers.append(run.frame.point(x=run.length if run.landing else 0)[::2])
            replacements.add(feature["id"])
            continue
        if (mapped_treads is not None and feature["typeId"] == 200005
                and len(mapped_treads.query(polygon, predicate="dwithin", distance=0.15))):
            continue
        small_seat = civic_style and feature["typeId"] == 200503
        if feature["kind"] != "model" or polygon.geom_type != "Polygon" or (polygon.area < 0.12 and not small_seat):
            continue
        if feature["id"] in details.plinths or feature["id"] in details.exhibitions:
            continue
        role = feature_role(feature)
        if fittings and feature["typeId"] in LIFT_TYPES:
            landing = add_landing(details, feature, polygon, walls, walkways, slab, floor["name"], lift_directions)
            # Read the canopy symbol upright when approaching the landing doors.
            right = (landing.dx, landing.dz) if landing else screen_right
            details.lift_badges.append(top_badge(feature, polygon, right))
            if landing:
                transfers.append(landing.point(z=0.65)[::2])
                continue
        if not role and not feature["name"] and not (fittings and feature["typeId"] in (200501, 200503)):
            continue
        if not civic_style and role == "store":
            inset = polygon.buffer(-0.19, join_style="mitre")
            if inset.geom_type == "Polygon" and inset.area >= polygon.area * 0.75:
                polygon = shop_footprints[feature["id"]] = inset
        frame, width, depth = oriented_frame(polygon)
        top = feature["sourceHeight"]
        destination = destination_role(feature["name"] or "") if civic_style else None
        if civic_style and feature["id"] not in details.office_roofs and (destination or feature["typeId"] in LIFT_TYPES):
            target = polygon.representative_point()
            transfers.append((target.x, target.y))
        if civic_style and feature["typeId"] == 200501 and feature["name"] in ("便民驿站", "便民服务台"):
            service_station(details, frame, width, depth, top, walls, feature["name"])
        if fittings and role not in ("entrance", "stairs"):
            fittings.add(details, feature, polygon, frame, width, depth)
        if destination == "service" and feature["typeId"] == 200501:
            # A contrasting counter edge is visible from the overhead navigation view.
            band = polygon.difference(polygon.buffer(-0.09))
            details.inlay("Champagne metal", band, top + 0.012)
        if role == "entrance" and width >= 1.2:
            add_entrance(details, frame, width, feature["name"], civic=bool(civic_style))
            entrances.append((frame.x, frame.z))
            replacements.add(feature["id"])
        elif role == "stairs" and width >= 2.6 and depth >= 1:
            escalator = feature["typeId"] == 200003
            if civic_style:
                frame = uphill_frame(frame, width, walkways)
            elif feature["id"] % 2:
                frame = Frame(frame.x, frame.z, -frame.dx, -frame.dz)
            rise = add_stairs(details, frame, width, depth, top, escalator)
            label = feature["name"] or ("扶梯" if escalator else "楼梯")
            details.label(label, frame,
                          (width * 0.28, rise * 0.78 + 0.29, min(depth * 0.9, 3.5 if escalator else 3.2) / 2 + 0.05),
                          fit_lettering(label, min(1.8, width * 0.3), 0.16), fascia=True)
            if escalator:
                transfers.append((frame.x, frame.z))
            replacements.add(feature["id"])
        else:
            if not civic_style:
                add_roof_label(details, feature, polygon, frame, width, depth, screen_right)
            if civic_style == "civic-assembly" and feature["name"] and top > 0.2:
                # A paired brass moulding follows the original roof, including its holes.
                for inset in (0.09, 0.24):
                    band = polygon.buffer(-inset).difference(polygon.buffer(-inset - 0.055))
                    details.inlay("Roof edging", band, top + 0.012)
            if not civic_style and role == "store" and 1.75 <= top <= 10:
                outline = polygon.buffer(-0.18, join_style="mitre").difference(polygon.buffer(-0.30, join_style="mitre"))
                details.inlay("Roof edging", outline, top + 0.012)
                facade = storefront_frame(polygon, solids, walkways)
                if facade:
                    add_storefront(details, *facade, top, feature["name"], lit=feature["id"] % 3 == 0)
    stairs = union_all([polygons[id(feature)] for feature in features if feature_role(feature) == "stairs"])
    route_obstacles = solids.union(stairs)
    if fittings:
        staff_zones = set(details.office_roofs) | fittings.workstations.window_areas
        staff_areas = [polygons[id(f)] for f in features if f["kind"] == "model"
                      and f["id"] in staff_zones and polygons[id(f)].area >= 2.0]
        route_obstacles = union_all([route_obstacles, *staff_areas, *escalator_plans, *fittings.workstations.added_seats])
    clearance = 0.48 if civic_style else 1.15
    routes = circulation_routes(points, graph, entrances, transfers, slab, route_obstacles, clearance)
    surfaces = [(polygons[id(feature)], feature["sourceHeight"]) for feature in features
                if civic_style and feature["kind"] == "model" and 0 < feature["sourceHeight"] <= 0.85
                and feature["id"] not in replacements]
    if fittings:
        occupied = union_all([route_obstacles, *(line.buffer(0.65) for line, _ in routes)])
        staff_spaces = place_online_services(details, features, polygons, slab, occupied, surfaces, screen_right)
        if staff_spaces:
            occupied = union_all([occupied, *staff_spaces])
            route_obstacles = union_all([route_obstacles, *staff_spaces])
        sign_bases = fittings.signs.add_stands(details, occupied, surfaces)
        occupied = union_all([occupied, *sign_bases])
        # Keep generated visitors clear of the panels as well as the seat footprints.
        route_obstacles = union_all([route_obstacles, *sign_bases])
        seats = [polygons[id(feature)].representative_point() for feature in features if feature["typeId"] == 200503]
        for feature in features:
            if not any(label in (feature["name"] or "") for label in WAITING_NAMES):
                continue
            area = polygons[id(feature)]
            if not any(area.covers(seat) for seat in seats):
                fittings.waiting_seats(details, feature, area, occupied)
    add_circulation(details, routes, slab, route_obstacles, surfaces)
    return details, replacements, shop_footprints
