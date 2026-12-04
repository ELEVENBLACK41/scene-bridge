"""Native glTF page turns and a warm moving highlight on the reading island."""

from dataclasses import dataclass
from math import cos, pi, sin

import numpy as np
import trimesh
from PIL import Image, ImageDraw


TURN_STEPS = 6


def turning_page(profile, transform):
    # Bend each strip by its local tangent, keeping the paper's length and spine fixed.
    step = np.diff(profile, axis=0)
    lengths = np.linalg.norm(step, axis=1)
    slope = np.arctan2(step[:, 1], step[:, 0])
    z = np.linspace(-0.35, 0.35, 7)[:, None]
    curl = np.linspace(0.65, -0.58, len(step)) + z * 0.42
    cols = len(profile)
    i = (np.arange(len(z) - 1)[:, None] * cols + np.arange(cols - 1)).ravel()
    faces = np.column_stack((i, i + cols, i + 1, i + 1, i + cols, i + cols + 1)).reshape(-1, 3)

    def pose(angle):
        tangent = angle + cos(angle) * slope + sin(angle) * curl
        points = np.empty((len(z), cols, 3))
        points[:, 0, :2] = profile[0]
        points[:, 1:, 0] = np.cumsum(lengths * np.cos(tangent), axis=1)
        points[:, 1:, 1] = profile[0, 1] + np.cumsum(lengths * np.sin(tangent), axis=1)
        points[:, :, 2] = z
        mesh = trimesh.Trimesh(points.reshape(-1, 3), faces, process=False)
        return mesh.apply_transform(transform)

    page = pose(0)
    for index in range(1, TURN_STEPS + 1):
        target = pose(pi * index / TURN_STEPS)
        page.vertex_attributes[f"_LEAF_{index}"] = (target.vertices - page.vertices).astype("<f4")
        page.vertex_attributes[f"_NORMAL_{index}"] = (target.vertex_normals - page.vertex_normals).astype("<f4")
    paper = Image.new("RGB", (128, 128), "#ffefd2")
    draw = ImageDraw.Draw(paper)
    draw.rectangle((28, 24, 74, 29), fill="#b5251f")
    for y in (47, 60, 73, 86, 99):
        draw.rectangle((28, y, 74 if y == 99 else 110, y + 1), fill="#c39b58")
    material = trimesh.visual.material.PBRMaterial(
        name="Turning page", baseColorTexture=paper, doubleSided=True, metallicFactor=0, roughnessFactor=0.9,
    )
    uv = np.stack(np.meshgrid(np.linspace(0, 1, cols), np.linspace(1, 0, len(z))), axis=-1)
    page.visual = trimesh.visual.TextureVisuals(uv=uv.reshape(-1, 2), material=material)
    return page


def reading_ring(radius):
    # Two tapered highlights sweep just inside the fixed brass inlay.
    vertices, faces, uv = [], [], []
    for start in (0, pi):
        for i in range(49):
            u = i / 48
            angle = start + 2.1 * u
            half = 0.016 + 0.065 * u
            for side in (-1, 1):
                r = radius - 0.085 + side * half
                vertices.append((r * sin(angle), 0, r * cos(angle)))
                uv.append((u, 0.5 + side * 0.5))
            if i:
                a = len(vertices) - 4
                faces.extend(((a, a + 1, a + 2), (a + 1, a + 3, a + 2)))
    u = np.linspace(0, 1, 128)
    v = np.linspace(-1, 1, 32)[:, None]
    alpha = np.exp(-5 * v ** 2) * u ** 1.6 * np.clip(15 * (1 - u), 0, 1)
    gradient = np.empty((32, 128, 4), dtype=np.uint8)
    gradient[:, :, :3] = (255, 181, 65)
    gradient[:, :, 3] = np.rint(255 * alpha)
    material = trimesh.visual.material.PBRMaterial(
        name="Reading ring", baseColorTexture=Image.fromarray(gradient), alphaMode="BLEND",
        emissiveFactor=[1, 0.48, 0.08], metallicFactor=0, roughnessFactor=1,
    )
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv), material=material)
    return mesh


@dataclass
class ReadingDisplay:
    host_id: int
    transform: np.ndarray
    profile: np.ndarray
    top: float
    radius: float

    def write(self, scene, floor_name):
        x, _, z = self.transform[:3, 3]
        center = trimesh.transformations.translation_matrix((x, self.top + 0.012, z))
        for role, mesh, matrix in (
            ("turning page", turning_page(self.profile, self.transform), None),
            ("reading ring", reading_ring(self.radius), center),
        ):
            name = f"{floor_name}_{role.replace(' ', '_')}_{self.host_id}"
            scene.add_geometry(mesh, geom_name=name, node_name=name, parent_node_name=floor_name,
                               transform=matrix, metadata={"kind": "detail", "role": role, "sourceId": self.host_id})


def add_book_animations(document, packed, append_accessor):
    nodes = document["nodes"]
    if not any(node.get("extras", {}).get("role") == "turning page" for node in nodes):
        return
    for root in document["scenes"][document["scene"]]["nodes"]:
        floor = nodes[root]
        channels = []
        for i in floor.get("children", []):
            node = nodes[i]
            role = node.get("extras", {}).get("role")
            if role == "turning page":
                mesh = document["meshes"][node["mesh"]]
                primitive = mesh["primitives"][0]
                if "targets" not in primitive:
                    attrs = primitive["attributes"]
                    primitive["targets"] = [{"POSITION": attrs.pop(f"_LEAF_{j}"), "NORMAL": attrs.pop(f"_NORMAL_{j}")}
                                            for j in range(1, TURN_STEPS + 1)]
                    mesh["weights"] = [0] * TURN_STEPS
                channels.append({"sampler": 0, "target": {"node": i, "path": "weights"}})
            elif role == "reading ring":
                node["translation"] = node.pop("matrix")[12:15]
                channels.append({"sampler": 1, "target": {"node": i, "path": "rotation"}})
        if not channels:
            continue

        def sampler(times, values, kind):
            clock = append_accessor(document, packed, times, "SCALAR")
            document["accessors"][clock].update(min=[0], max=[8])
            return {"input": clock, "output": append_accessor(document, packed, values, kind), "interpolation": "LINEAR"}

        # Ease into each turn and hold the open spread long enough to read it.
        turn = 0.45 + 2.2 * np.arccos(np.linspace(1, -1, TURN_STEPS + 1)) / pi
        poses = np.eye(TURN_STEPS + 1)[:, 1:]
        weights = np.vstack((poses[0], poses, poses[::-1], poses[0])).ravel()
        rotation = [[0, sin(pi * j / 4), 0, cos(pi * j / 4)] for j in range(5)]
        document.setdefault("animations", []).append({
            "name": f"Reading display {floor['name']}", "channels": channels,
            "samplers": [sampler(np.r_[0, turn, 4 + turn, 8], weights, "SCALAR"),
                         sampler([0, 2, 4, 6, 8], rotation, "VEC4")],
        })
