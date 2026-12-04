"""Gold-edged silk suspended between the finials above the entrance lintel."""

from math import ceil, tau

import numpy as np
import trimesh
from PIL import Image


POSES = 6
PERIOD = 5.6


def ribbon_material():
    # Weave both gold hems into the fabric so they follow every curl without z-fighting.
    row = np.arange(128)
    edge = np.minimum(row, 127 - row)
    colors = np.array([
        [126, 9, 14], [242, 170, 60], [255, 225, 139], [182, 26, 16],
        [191, 10, 18], [232, 32, 25], [197, 13, 22],
    ])
    stripe = np.column_stack([np.interp(edge, [0, 2, 7, 8, 15, 42, 64], c) for c in colors.T])
    texture = Image.fromarray(np.tile(stripe[:, None, :], (1, 8, 1)).astype("uint8"))
    return trimesh.visual.material.PBRMaterial(
        name="Entrance silk", baseColorTexture=texture, doubleSided=True,
        metallicFactor=0.08, roughnessFactor=0.44,
    )


def write_entrance_ribbons(scene, floor_name, ribbons):
    if not ribbons:
        return
    poses = [[] for _ in range(POSES)]
    faces, uv = [], []
    start = 0
    for frame, span, height in ribbons:
        columns = max(36, ceil(span / 0.09)) + 1
        rows = 7
        u, v = np.meshgrid(np.linspace(0, 1, columns), np.linspace(-1, 1, rows), indexing="ij")
        u, v = u.ravel(), v.ravel()
        uv.append(np.column_stack((u, (v + 1) / 2)))
        corners = np.arange(columns * rows).reshape(columns, rows)[:-1, :-1].ravel() + start
        faces.append((corners[:, None] + [0, rows, 1, 1, rows, rows + 1]).reshape(-1, 3))
        start += columns * rows

        # Pin the ends to the posts. Keep the lower hem clear of the lettering and
        # the upper hem below the 4 m floor spacing, even at the crest of the wave.
        free = np.sin(np.pi * u)
        x = span * (u - 0.5)
        angle = tau * u
        for i, pose in enumerate(poses):
            wind = 1.35 * angle - tau * i / POSES + frame.x * 0.37
            twist = free * (0.58 * np.sin(angle) + 0.52 * np.cos(wind))
            y = height + 0.24 + free * (0.17 + 0.055 * np.sin(angle) + 0.095 * np.sin(wind))
            z = free * (0.05 * np.sin(angle) + 0.048 * np.cos(wind))
            y += 0.15 * v * np.cos(twist)
            z += 0.15 * v * np.sin(twist) + 0.018 * free * (1 - v * v)
            pose.append(np.column_stack(frame.point(x, y, z)))

    triangles = np.vstack(faces)
    mesh = trimesh.Trimesh(np.vstack(poses[0]), triangles, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.vstack(uv), material=ribbon_material())
    # Morph normals as well so highlights move with the silk in standard glTF viewers.
    for i, pose in enumerate(poses[1:], start=1):
        target = trimesh.Trimesh(np.vstack(pose), triangles, process=False)
        mesh.vertex_attributes[f"_SILK_P{i}"] = (target.vertices - mesh.vertices).astype("<f4")
        mesh.vertex_attributes[f"_SILK_N{i}"] = (target.vertex_normals - mesh.vertex_normals).astype("<f4")
    name = f"{floor_name}_entrance_ribbons"
    scene.add_geometry(mesh, node_name=name, geom_name=name, parent_node_name=floor_name,
                       metadata={"kind": "detail", "role": "entrance ribbons", "floor": floor_name})


def add_ribbon_animations(document, packed, append_accessor):
    ribbons = [(i, node) for i, node in enumerate(document["nodes"])
               if node.get("extras", {}).get("role") == "entrance ribbons"]
    if not ribbons:
        return
    times = np.linspace(0, PERIOD, 49)
    # Smooth periodic blending. The first pose is the base mesh, with implicit weight.
    phase = times[:, None] / PERIOD - np.arange(POSES) / POSES
    blend = (1 + np.cos(tau * phase)) ** 4
    blend /= blend.sum(axis=1, keepdims=True)
    blend[-1] = blend[0]
    weights = blend[:, 1:]
    clock = append_accessor(document, packed, times, "SCALAR")
    document["accessors"][clock].update(min=[0], max=[PERIOD])
    output = append_accessor(document, packed, weights.ravel(), "SCALAR")
    for index, node in ribbons:
        mesh = document["meshes"][node["mesh"]]
        primitive = mesh["primitives"][0]
        attrs = primitive["attributes"]
        primitive["targets"] = [
            {"POSITION": attrs.pop(f"_SILK_P{i}"), "NORMAL": attrs.pop(f"_SILK_N{i}")}
            for i in range(1, POSES)
        ]
        mesh["weights"] = weights[0].tolist()
        document.setdefault("animations", []).append({
            "name": f"Entrance ribbons {node['extras']['floor']}",
            "samplers": [{"input": clock, "output": output, "interpolation": "LINEAR"}],
            "channels": [{"sampler": 0, "target": {"node": index, "path": "weights"}}],
        })
