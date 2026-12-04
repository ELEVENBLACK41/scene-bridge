"""Dress a mapped online-service island with a legible marquee and staffed help point."""

from dataclasses import dataclass
from math import atan2, ceil, cos, dist, hypot, pi, sin, tau

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from shapely.geometry import Point

from civic_reading import open_book
from floor_geometry import Frame
from floor_labels import label_font


STAFF_MATERIALS = {
    "Staff jacket": ("#5985ae", None),
    "Staff trousers": ("#38485d", None),
    "Staff shirt": ("#f4f6fa", None),
    "Staff hair": ("#343434", None),
    "Staff skin": ("#dcb292", None),
}


@dataclass(frozen=True)
class ServiceDisplay:
    host_id: int
    text: str
    x: float
    z: float
    radius: float
    bottom: float
    height: float

    def write(self, scene, floor_name):
        # Use an ordinary glTF texture and rotate its cylindrical mesh around the host.
        font = label_font(54)
        phrase_width = ceil(font.getlength(self.text)) + 96
        repeats = max(1, min(10, round(tau * self.radius / self.height * 80 / phrase_width)))
        background, lettering = "#ae2923", "#fff7e9"
        image = Image.new("RGB", (phrase_width * repeats, 80), background)
        draw = ImageDraw.Draw(image)
        # Split the separator across both ends so the moving texture wraps cleanly.
        for x in range(0, image.width + 1, phrase_width):
            draw.polygon(((x - 7, 40), (x, 33), (x + 7, 40), (x, 47)), fill="#e5c488")
        for i in range(repeats):
            draw.text(((i + 0.5) * phrase_width, 40), self.text, font=font, anchor="mm", fill=lettering)

        vertices, faces, uv = [], [], []
        segments = 80
        for i in range(segments + 1):
            u = i / segments
            x, z = self.radius * sin(tau * u), self.radius * cos(tau * u)
            vertices.extend([(x, 0, z), (x, self.height, z)])
            uv.extend([(u, 0), (u, 1)])
            if i:
                a = 2 * (i - 1)
                faces.extend([(a, a + 2, a + 3), (a, a + 3, a + 1)])
        mesh = trimesh.Trimesh(vertices, faces, process=False)
        material = trimesh.visual.material.PBRMaterial(
            name="Service marquee", baseColorTexture=image, metallicFactor=0, roughnessFactor=0.8,
        )
        mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv), material=material)
        key = f"{floor_name}_service_display_{self.host_id}"
        transform = trimesh.transformations.translation_matrix([self.x, self.bottom, self.z])
        scene.add_geometry(mesh, geom_name=key, node_name=key, parent_node_name=floor_name, transform=transform,
                           metadata={"kind": "detail", "role": "service display", "label": self.text,
                                     "sourceId": self.host_id})


def add_attendant(details, frame, base):
    # The jacket, white collar and badge distinguish staff from visitors.
    def body(role, xyz, radii):
        mesh = trimesh.creation.icosphere(subdivisions=2)
        mesh.apply_scale(radii)
        mesh.apply_translation((xyz[0], base + xyz[1], xyz[2]))
        details.add(role, mesh, frame)

    for side in (-1, 1):
        body("Staff hair", (side * 0.098, 0.07, 0.045), (0.081, 0.067, 0.14))
        body("Staff trousers", (side * 0.098, 0.46, 0), (0.094, 0.42, 0.1))
        body("Staff jacket", (side * 0.225, 1.085, 0.015), (0.073, 0.255, 0.08))
        body("Staff skin", (side * 0.225, 0.835, 0.038), (0.057, 0.084, 0.062))
    body("Staff jacket", (0, 1.07, 0), (0.23, 0.38, 0.143))
    body("Staff shirt", (0, 1.29, 0.101), (0.057, 0.11, 0.031))
    details.box("Staff trousers", frame, (0, base + 1.285, 0.13), (0.023, 0.13, 0.009))
    body("Staff skin", (0, 1.51, 0.008), (0.125, 0.16, 0.116))
    body("Staff hair", (0, 1.585, -0.014), (0.128, 0.101, 0.119))
    details.box("Staff shirt", frame, (0.084, base + 1.19, 0.139), (0.065, 0.082, 0.012))
    details.box("Staff trousers", frame, (0.084, base + 1.238, 0.137), (0.014, 0.035, 0.012))


def place_online_services(details, features, polygons, slab, occupied, surfaces, screen_right):
    markers = [f for f in features if "网办服务" in (f["name"] or "")]
    if not markers:
        return []

    counters = []
    for feature in features:
        polygon = polygons[id(feature)]
        if (feature["kind"] == "model" and (feature["typeId"] in (200111, 200501) or feature in markers)
                and polygon.geom_type == "Polygon" and polygon.area >= 2.5
                and 0.45 <= feature["sourceHeight"] <= 1.6 and 4 * pi * polygon.area / polygon.length ** 2 > 0.94):
            counters.append(feature)

    staff_spaces = []
    used = set()
    for marker in markers:
        area, text = polygons[id(marker)], marker["name"].strip()
        point = area.representative_point()
        near = [f for f in counters if polygons[id(f)].distance(point) <= 5]
        center = point
        radius = 0
        if near:
            host = min(near, key=lambda f: polygons[id(f)].centroid.distance(point))
            if id(host) in used:
                continue
            used.add(id(host))
            polygon = polygons[id(host)]
            center = polygon.centroid
            radius = max(dist((center.x, center.y), xy) for xy in polygon.exterior.coords)
            height = host["sourceHeight"] - host["sourceBaseHeight"]
            if height > 0.18:
                band = min(0.42, height * 0.72)
                bottom = host["sourceHeight"] - band - 0.045
                details.service_displays.append(ServiceDisplay(
                    host["id"], text, center.x, center.y, radius + 0.016, bottom, band,
                ))
                # The fixed rims stay on the counter while the sign rotates between them.
                frame = Frame(center.x, center.y, 1, 0)
                for y in (bottom, bottom + band):
                    details.cylinder("Gilt stamping", frame, (0, y, 0), radius + 0.025, 0.016, sections=80)
                inset = center.distance(polygon.exterior) - 0.065
                border = center.buffer(inset, quad_segs=20).difference(center.buffer(inset - 0.019, quad_segs=20))
                details.inlay("Gilt stamping", border, host["sourceHeight"] + 0.005)
                channel = center.buffer(inset - 0.04, quad_segs=20).difference(
                    center.buffer(inset - 0.13, quad_segs=20)
                )
                details.inlay("Exhibit bronze", channel, host["sourceHeight"] + 0.005)
                # The POI can be behind the island. Face the pages toward the initial camera.
                dx, dz = screen_right
                length = hypot(dx, dz)
                book = Frame(center.x, center.y, dx / length, dz / length)
                open_book(details, book, host["sourceHeight"], inset, host["id"])
        bearing = atan2(point.y - center.y, point.x - center.x)
        positions = []
        for offset in (0, -1.05, 1.05, -1.75, 1.75, 2.65, -2.65):
            angle = bearing + offset
            nx, nz = cos(angle), sin(angle)
            position = Point(center.x + nx * (radius + 0.72), center.y + nz * (radius + 0.72))
            space = position.buffer(0.38)
            if (not slab.covers(space) or occupied.intersects(space)
                    or any(previous.distance(position) < 1.05 for previous in positions)):
                continue
            base = max((height for shape, height in surfaces if shape.covers(position)), default=0)
            add_attendant(details, Frame(position.x, position.y, nz, -nx), base)
            staff_spaces.append(space)
            positions.append(position)
            if len(positions) == 3:
                break
    return staff_spaces
