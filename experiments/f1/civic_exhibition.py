"""Fit illuminated exhibition panels to the public face of mapped cultural spaces."""

from dataclasses import dataclass
from math import cos, hypot, sin, tau
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from shapely import box, union_all
from shapely.geometry import LineString, Point, Polygon

from floor_geometry import Frame
from floor_labels import fit_lettering, label_font
from civic_screen import write_party_screen


ARTWORK = Path(__file__).with_name("artwork")
WALL_MATERIALS = {
    "Exhibit lacquer": ("#ba211d", None),
    "Exhibit backing": ("#f6e5ca", None),
    "Olive leaves": ("#748950", None),
    "Evergreen leaves": ("#3c6548", None),
    "Exhibit cove": ("#ffe9bd", "#ffcf87"),
}
PARTY_PANELS = (("学党史", "铭记\n奋斗历程"), ("悟思想", "感悟\n思想伟力"),
                ("办实事", "我为群众\n办实事"), ("开新局", "立足岗位\n建新功"))
SERVICE_PANELS = (("便民", "办事指南"), ("利企", "涉企服务"), ("公开", "政务公开"))


def emblem_relief(size):
    # Trace the official silhouette at its native resolution, including the gaps
    # between the handles. The source has transparent margins on all four sides.
    # https://www.12371.cn/2021/07/09/ARTI1625818075938118.shtml
    with Image.open(ARTWORK / "cpc-emblem-yellow-1024.png") as source:
        mask = np.asarray(source.convert("RGBA").getchannel("A"))[::-1] >= 128
    rows, edges = np.nonzero(np.diff(mask, axis=1))
    runs = box(edges[::2] + 1, rows[::2], edges[1::2] + 1, rows[::2] + 1)
    outline = union_all(runs).simplify(1)
    mesh = trimesh.creation.extrude_polygon(outline, height=0.045, engine="earcut")
    mesh.apply_translation((-mask.shape[1] / 2, -mask.shape[0] / 2, 0))
    mesh.apply_scale((size / mask.shape[1], size / mask.shape[0], 1))
    # Keep the gold face planar where it meets the deeper shaded edge.
    mesh.unmerge_vertices()
    return mesh


def illuminated_backing():
    # Bake the two uplight footprints into the lacquer so the wash survives
    # standalone GLB playback without a pair of extra lights per display.
    x = np.linspace(-0.5, 0.5, 384)
    y = np.linspace(1, 0, 384)[:, None]
    spread = 0.029 + 0.24 * y
    beam = np.exp(-((np.abs(x) - 0.23 + 0.12 * y) / spread) ** 2 - 4.1 * y)
    red = np.array([157, 13, 18]) + (1 - 3 * x ** 2)[None, :, None] * [41, 12, 6]
    return Image.fromarray(np.clip(red + beam[:, :, None] * [132, 178, 77], 0, 255).astype("uint8"))


def write_sweep(scene, floor_name, wall):
    # A transparent diagonal streak catches the light across the raised surfaces.
    x = np.linspace(-1, 1, 192)
    y = np.linspace(1, -1, 128)[:, None]
    offset = x - 0.37 * y
    glow = 0.30 * np.exp(-(offset / 0.33) ** 2) + 0.36 * np.exp(-(offset / 0.054) ** 2)
    image = np.empty((*glow.shape, 4), dtype="uint8")
    image[:, :, :3] = [255, 222, 123]
    image[:, :, 3] = 255 * glow * (1 - y ** 6)
    frame = wall.frame
    half_height = (wall.height - 0.16) / 2
    half_width = min(half_height, wall.width * 0.08)
    corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    points = [(u * half_width * frame.dx, v * half_height, u * half_width * frame.dz) for u, v in corners]
    mesh = trimesh.Trimesh(points, [(0, 1, 2), (0, 2, 3)], process=False)
    material = trimesh.visual.material.PBRMaterial(
        name="Culture display", baseColorTexture=Image.fromarray(image), alphaMode="BLEND", metallicFactor=0,
    )
    mesh.visual = trimesh.visual.TextureVisuals(uv=(np.array(corners) + 1) / 2, material=material)
    travel = wall.width - 0.14
    start = frame.point(-travel / 2, wall.bottom + wall.height / 2, 0.158)
    node = f"{floor_name}_exhibit_{wall.feature['id']}_sweep"
    scene.add_geometry(mesh, node_name=node, geom_name=node, parent_node_name=floor_name,
                       transform=trimesh.transformations.translation_matrix(start),
                       metadata={"kind": "detail", "role": "exhibit sweep", "sourceId": wall.feature["id"],
                                 "travel": [travel * frame.dx, 0, travel * frame.dz]})


def add_exhibit_animations(document, packed, append_accessor):
    nodes = document["nodes"]
    samplers_ready = False
    for root in document["scenes"][document["scene"]]["nodes"]:
        floor = nodes[root]
        sweeps = [i for i in floor.get("children", []) if nodes[i].get("extras", {}).get("role") == "exhibit sweep"]
        if not sweeps:
            continue
        if not samplers_ready:
            samplers_ready = True
            times = append_accessor(document, packed, [0, 0.4, 3.6, 4, 9], "SCALAR")
            document["accessors"][times].update(min=[0], max=[9])
            # Compress the streak as it crosses either edge. During the pause
            # it returns to the start at subpixel size, including on first load.
            small = [0.00001] * 3
            full = [1, 1, 1]
            scales = append_accessor(document, packed, [small, full, full, small, small], "VEC3")
        samplers = [{"input": times, "output": scales, "interpolation": "LINEAR"}]
        channels = []
        for i in sweeps:
            node = nodes[i]
            node["translation"] = node.pop("matrix")[12:15]
            node["scale"] = small
            travel = np.array(node["extras"].pop("travel"))
            positions = [node["translation"] + t * travel for t in (0, 0.1, 0.9, 1, 0)]
            output = append_accessor(document, packed, positions, "VEC3")
            channels.append({"sampler": 0, "target": {"node": i, "path": "scale"}})
            channels.append({"sampler": len(samplers), "target": {"node": i, "path": "translation"}})
            samplers.append({"input": times, "output": output, "interpolation": "LINEAR"})
        document.setdefault("animations", []).append({
            "name": f"Exhibit sweep {floor['name']}", "samplers": samplers, "channels": channels,
        })


def exhibition_front(feature, area, walls, obstacles, walkways):
    """Use only the uninterrupted overlap with the room, even on a shared long wall."""
    candidates = []
    for wall, top in walls:
        if not wall.dwithin(area, 0.08):
            continue
        shared = area.exterior.intersection(wall.buffer(0.08))
        for part in getattr(shared, "geoms", [shared]):
            if part.geom_type != "LineString" or part.length < 3.0:
                continue
            line = part.simplify(0.015)
            for a, b in zip(line.coords, list(line.coords)[1:]):
                length = hypot(b[0] - a[0], b[1] - a[1])
                if length < 3.0:
                    continue
                dx, dz = (b[0] - a[0]) / length, (b[1] - a[1]) / length
                cx, cz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                if not area.covers(Point(cx - dz * 0.15, cz + dx * 0.15)):
                    dx, dz = -dx, -dz
                frame = Frame(cx, cz, dx, dz)
                bottom = feature["sourceHeight"] + 0.12
                height = min(1.65, top - bottom - 0.07, (length - 0.6) / 3)
                if height < 0.8:
                    continue
                width = min(length - 0.6, height * 7)
                envelope = Polygon([frame.point(x=x * width / 2, z=z)[::2]
                                    for x, z in ((-1, 0.012), (1, 0.012), (1, 0.16), (-1, 0.16))])
                if not area.covers(envelope) or obstacles.intersects(envelope):
                    continue
                if not walkways.is_empty and walkways.distance(envelope) < 0.45:
                    continue
                candidates.append((width, height, bottom, frame))
    return max(candidates, key=lambda item: item[0] * item[1], default=None)


def title_texture(title, party):
    # Allocate the upper part of the wall to lettering. Keep the skyline below the text.
    image = Image.new("RGB", (2048, 448), "#fff7e8")
    draw = ImageDraw.Draw(image)
    size = min(218, int(1800 / len(title)))
    draw.text((1024, 152), title, font=label_font(size), anchor="mm", fill="#a31418", stroke_width=6)
    subtitle = "不忘初心   牢记使命" if party else "政务公开   服务为民"
    draw.text((1024, 357), subtitle, font=label_font(141), anchor="mm", fill="#781c11", stroke_width=3)
    for x in (95, 1763):
        draw.line((x, 361, x + 190, 361), fill="#b37b32", width=9)
    return image


def poster_texture(heading, caption, aspect):
    # Match each print to its physical panel, with extra cap height for oblique map views.
    width = round(640 * aspect)
    center = width // 2
    image = Image.new("RGB", (width, 640), "#fff9ed")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 223), fill="#a41717")
    title_size = min(165, int(width * 0.83 / len(heading)))
    draw.text((center, 106), heading, font=label_font(title_size), fill="#ffffff", stroke_width=4, anchor="mm")
    lines = caption.splitlines()
    size = min(150, int(width * 0.855 / max(map(len, lines))))
    for i, line in enumerate(lines):
        y = 397 + (i - (len(lines) - 1) / 2) * 152
        draw.text((center, y), line, font=label_font(size), fill="#701c14", stroke_width=3, anchor="mm")
    for y, color in ((552, "#d9a353"), (565, "#b92821"), (598, "#971417")):
        draw.polygon([(0, y), (width // 4, y + 22), (width * 2 // 3, y + 32),
                      (width, y + 15), (width, 640), (0, 640)], fill=color)
    return image


@dataclass
class ExhibitionWall:
    feature: dict
    width: float
    height: float
    bottom: float
    frame: Frame

    def write(self, scene, floor_name, details):
        title = self.feature["name"].strip()
        party = "党建" in title or "党史" in title
        w, h = self.width, self.height
        mid = self.bottom + h / 2

        def panel(key, texture, x, y, z, width, height):
            vertices = [self.frame.point(x + u * width / 2, y + v * height / 2, z)
                        for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            mesh = trimesh.Trimesh(vertices, [(0, 1, 2), (0, 2, 3)], process=False)
            material = trimesh.visual.material.PBRMaterial(
                name="Culture display", baseColorTexture=texture, metallicFactor=0,
                alphaMode="BLEND" if texture.mode == "RGBA" else "OPAQUE",
            )
            mesh.visual = trimesh.visual.TextureVisuals(uv=np.array([[0, 0], [1, 0], [1, 1], [0, 1]]), material=material)
            node = f"{floor_name}_exhibit_{self.feature['id']}_{key}"
            scene.add_geometry(mesh, node_name=node, geom_name=node, parent_node_name=floor_name,
                               metadata={"kind": "detail", "role": "culture wall", "label": title,
                                         "sourceId": self.feature["id"], "sourceFid": self.feature["fid"]})

        details.box("Exhibit backing", self.frame, (0, mid, 0.043), (w, h, 0.06))
        for side in (-1, 1):
            details.box("Gilt stamping", self.frame, (side * (w / 2 - 0.025), mid, 0.08), (0.05, h, 0.13))
            details.box("Gilt stamping", self.frame, (0, mid + side * (h / 2 - 0.025), 0.08), (w, 0.05, 0.13))
        details.box("Exhibit cove", self.frame, (0, mid + h / 2 - 0.065, 0.125), (w - 0.10, 0.026, 0.06))

        left = -w / 2 + 0.07
        if party:
            red_width = h * 0.86
            center = left + red_width / 2
            details.box("Exhibit lacquer", self.frame, (center, mid, 0.089), (red_width, h - 0.15, 0.03))
            panel("uplights", illuminated_backing(), center, mid, 0.105, red_width, h - 0.15)
            relief = emblem_relief(h * 0.62)
            relief.apply_translation((center, mid, 0.106))
            details.add("Gilt relief", relief, self.frame)
            for side in (-1, 1):
                lamp = center + side * red_width * 0.23
                details.box("Exhibit bronze", self.frame, (lamp, self.bottom + 0.067, 0.123), (0.135, 0.04, 0.06))
                details.box("Exhibit cove", self.frame, (lamp, self.bottom + 0.09, 0.123), (0.104, 0.012, 0.055))
            write_sweep(scene, floor_name, self)
            left += red_width + 0.04

        remaining = w / 2 - 0.07 - left
        hero_width = min(remaining, h * 2.88)
        if remaining - hero_width < h * 1.9:
            hero_width = remaining
        x = left + hero_width / 2
        print_height = h - 0.15
        if party and hero_width >= 2.1:
            write_party_screen(scene, floor_name, details, self, x, mid, hero_width, print_height)
        else:
            with Image.open(ARTWORK / "culture-panorama.png") as source:
                panel("landscape", source.convert("RGB"), x, mid - print_height * 0.09, 0.082,
                      hero_width, print_height * 0.82)
            panel("title", title_texture(title, party), x, mid + print_height * 0.21, 0.088,
                  hero_width, print_height * 0.58)

        if remaining > hero_width:
            for i in range(3):
                details.box("Gilt stamping", self.frame, (left + hero_width + 0.025 + i * 0.036, mid, 0.10),
                            (0.017, h - 0.18, 0.055))
            cards = PARTY_PANELS if party else SERVICE_PANELS
            pitch = (remaining - hero_width - 0.12) / len(cards)
            for i, (heading, caption) in enumerate(cards):
                x = left + hero_width + 0.12 + pitch * (i + 0.5)
                card_width, card_height = pitch - 0.085, h * 0.85
                details.box("Gilt stamping", self.frame, (x, mid, 0.096),
                            (card_width + 0.035, card_height + 0.035, 0.062))
                artwork = poster_texture(heading, caption, card_width / card_height)
                panel(f"panel_{i}", artwork, x, mid, 0.133, card_width, card_height)


def planter(details, frame, base):
    details.cylinder("Porcelain enamel", frame, (0, base + 0.19, 0), 0.18, 0.38, sections=24)
    details.cylinder("Gilt stamping", frame, (0, base + 0.38, 0), 0.183, 0.025, sections=24)
    details.cylinder("Exhibit bronze", frame, (0, base + 0.394, 0), 0.16, 0.012, sections=24)
    for i in range(15):
        angle = i * tau * 0.382
        spread = 0.11 + 0.14 * (i % 4) / 3
        height = 0.69 - spread + (i % 3) * 0.04
        leaf = trimesh.creation.icosphere(subdivisions=1)
        leaf.apply_scale((0.07, height / 2, 0.027))
        leaf.apply_transform(trimesh.transformations.rotation_matrix(spread * 3.1, [1, 0, 0]))
        leaf.apply_translation((0, base + 0.38 + height * cos(spread * 3.1) * 0.46, spread * 0.45))
        leaf.apply_transform(trimesh.transformations.rotation_matrix(angle, [0, 1, 0]))
        details.add("Olive leaves" if i % 3 == 0 else "Evergreen leaves", leaf, frame)


def culture_walls(details, features, polygons, walkways):
    zones = [f for f in features if f["kind"] == "model" and f["name"]
             and any(word in f["name"] for word in ("党建", "党史", "政务文化展示"))]
    if not zones:
        return {}
    walls = [(polygons[id(f)], f["sourceHeight"]) for f in features if f["typeId"] in (300000, 300001)]
    obstacles = union_all([polygons[id(f)] for f in features
                           if f["kind"] == "model" and f["sourceHeight"] > 0.4
                           and f["typeId"] not in (300000, 300001)])
    displays = {}
    for feature in zones:
        area = polygons[id(feature)]
        if area.geom_type != "Polygon":
            continue
        face = exhibition_front(feature, area, walls, obstacles, walkways)
        if face:
            display = ExhibitionWall(feature, *face)
            displays[feature["id"]] = display
            if "党建" in feature["name"]:
                for side in (-1, 1):
                    x, _, z = display.frame.point(x=side * display.width / 2, z=0.52)
                    space = Point(x, z).buffer(0.38)
                    if not area.covers(space) or obstacles.intersects(space) or walkways.distance(space) < 0.45:
                        continue
                    planter(details, Frame(x, z, 1, 0), feature["sourceHeight"])
    return displays


def service_station(details, frame, width, depth, top, walls, name):
    """Follow the real rear wall of a service desk, including concave reception areas."""
    motto = "为人民服务"
    pitch = min(0.57, width / (len(motto) + 1))
    if pitch < 0.30:
        return
    for side in (1, -1):
        front = Frame(frame.x, frame.z, side * frame.dx, side * frame.dz)
        points = []
        for i in range(len(motto) + 1):
            x = (i - len(motto) / 2) * pitch
            ray = LineString([front.point(x=x, z=z)[::2] for z in (0, -depth / 2 - 1.25)])
            hit = ray.intersection(walls)
            if hit.is_empty:
                break
            points.append(ray.interpolate(hit.distance(Point(ray.coords[0]))))
        if len(points) != len(motto) + 1 or any(a.distance(b) > pitch * 1.15 for a, b in zip(points, points[1:])):
            continue
        for letter, a, b in zip(motto, points, points[1:]):
            length = a.distance(b)
            tile = Frame((a.x + b.x) / 2, (a.y + b.y) / 2, (b.x - a.x) / length, (b.y - a.y) / length)
            size = pitch * 0.9
            details.box("Gilt stamping", tile, (0, 1.54, 0.040), (size, size, 0.045))
            details.box("Exhibit lacquer", tile, (0, 1.54, 0.068), (size - 0.03, size - 0.03, 0.018))
            details.label(letter, tile, (0, 1.54, 0.083), fit_lettering(letter, size * 0.77, size * 0.77), fascia=True)
        plaque_width = min(1.36, width * 0.45)
        details.box("Exhibit lacquer", front, (0, top * 0.56, depth / 2), (plaque_width, 0.32, 0.07))
        details.label(name, front, (0, top * 0.56, depth / 2 + 0.042),
                      fit_lettering(name, plaque_width - 0.10, 0.25), fascia=True)
        return
