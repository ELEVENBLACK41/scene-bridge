"""Animated texture atlases for exhibition walls and service windows."""

from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageOps

from floor_labels import label_font


PAGE_SECONDS = 6
PANORAMA = Path(__file__).with_name("artwork") / "culture-panorama.png"


def screen_prints(title, aspect):
    # Keep the skyline below both lines, including on narrow panels.
    height = 448
    width = round(height * aspect)
    with Image.open(PANORAMA) as source:
        landscape = source.convert("RGB")
    for heading, caption, focus, dark in (
        (title, "不忘初心   牢记使命", 0.5, False),
        ("学党史  悟思想", "铭记奋斗历程", 0, True),
        ("办实事  开新局", "我为群众办实事", 1, False),
    ):
        image = Image.new("RGB", (width, height), landscape.getpixel((0, 0)))
        crop_width = min(round(landscape.height * aspect), landscape.width)
        left = round((landscape.width - crop_width) * focus)
        skyline = landscape.crop((left, 0, left + crop_width, landscape.height))
        image.paste(skyline.resize((width, 360), Image.Resampling.LANCZOS), (0, height - 360))
        if dark:
            image = ImageOps.colorize(image.convert("L"), "#f4b448", "#900d18")
        draw = ImageDraw.Draw(image)
        for line, y, size, color in (
            (heading, 92, 118, "#ffefbe" if dark else "#a31319"),
            (caption, 199, 62, "#fff6e4" if dark else "#76231c"),
        ):
            font = label_font(min(size, int(width * 0.89 / len(line))))
            draw.text((width / 2, y), line, font=font, fill=color, anchor="mm", stroke_width=font.size // 38)
        yield image


def write_party_screen(scene, floor_name, details, wall, x, y, width, height):
    frame = wall.frame
    feature = wall.feature
    details.box("Gilt stamping", frame, (x, y, 0.087), (width, height, 0.025))
    details.box("Monitor", frame, (x, y, 0.103), (width - 0.036, height - 0.036, 0.022))
    w, h = width - 0.13, height - 0.14
    key = f"{floor_name}_party_screen_{feature['id']}"
    metadata = {"kind": "detail", "role": "party screen", "sourceId": feature["id"],
                "sourceFid": feature["fid"], "floor": floor_name}
    corners = [frame.point(x + u * w / 2, y + v * h / 2, 0.119)
               for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    images = list(screen_prints(feature["name"].strip(), w / h))
    write_screen_pages(scene, floor_name, key, metadata, frame, corners, images)

    # Anchor the luminous time bar at its left edge, even on oblique walls.
    start = frame.point(x - w / 2, y - h / 2 - 0.026, 0.117)
    line = trimesh.creation.box((w, 0.019, 0.004))
    line.apply_translation((w / 2, 0, 0))
    line.apply_transform(trimesh.transformations.rotation_matrix(-np.arctan2(frame.dz, frame.dx), [0, 1, 0]))
    material = trimesh.visual.material.PBRMaterial(name="Screen light", emissiveFactor=[1, 0.59, 0.15], metallicFactor=0)
    line.visual = trimesh.visual.TextureVisuals(material=material)
    name = f"{key}_timer"
    scene.add_geometry(line, node_name=name, geom_name=name, parent_node_name=floor_name,
                       transform=trimesh.transformations.translation_matrix(start),
                       metadata={**metadata, "role": "screen timer"})


def write_screen_pages(scene, floor_name, key, metadata, frame, corners, images):
    # A single draw call. Each target raises one picture above the opaque bezel.
    atlas = Image.new("RGB", (images[0].width, images[0].height * len(images)))
    vertices, faces, uv = [], [], []
    recessed = np.array(corners) - np.array([-frame.dz, 0, frame.dx]) * 0.012
    for i, image in enumerate(images):
        atlas.paste(image, (0, image.height * i))
        vertices.extend(corners if i == 0 else recessed)
        faces.extend(np.array([[0, 1, 2], [0, 2, 3]]) + 4 * i)
        top, bottom = 1 - i / len(images), 1 - (i + 1) / len(images)
        uv.extend([(0, bottom), (1, bottom), (1, top), (0, top)])
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    for i in range(1, len(images)):
        offset = np.zeros_like(mesh.vertices)
        offset[:4] = recessed - corners
        offset[4 * i:4 * i + 4] = -offset[:4]
        mesh.vertex_attributes[f"_PAGE_{i}"] = offset.astype("<f4")
    name = "Queue display" if metadata["role"] == "queue display" else "Culture display"
    material = trimesh.visual.material.PBRMaterial(name=name, baseColorTexture=atlas, metallicFactor=0)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.array(uv), material=material)
    scene.add_geometry(mesh, node_name=key, geom_name=key, parent_node_name=floor_name,
                       metadata={**metadata, "pages": len(images)})


def add_screen_animations(document, packed, append_accessor):
    for index, node in enumerate(document["nodes"]):
        info = node.get("extras", {})
        if info.get("role") not in ("party screen", "queue display", "screen timer"):
            continue
        if info["role"] != "screen timer":
            count = info["pages"]
            mesh = document["meshes"][node["mesh"]]
            primitive = mesh["primitives"][0]
            primitive["targets"] = [{"POSITION": primitive["attributes"].pop(f"_PAGE_{i}")}
                                    for i in range(1, count)]
            mesh["weights"] = [0] * (count - 1)
            times = np.arange(count + 1) * info.get("pageSeconds", PAGE_SECONDS)
            weights = np.eye(count)[np.arange(count + 1) % count, 1:]
            output = append_accessor(document, packed, weights.ravel(), "SCALAR")
            path, interpolation = "weights", "STEP"
        else:
            node["translation"] = node.pop("matrix")[12:15]
            node["scale"] = [0.01, 1, 0.01]
            times = [0, PAGE_SECONDS - 0.1, PAGE_SECONDS]
            output = append_accessor(document, packed, [node["scale"], [1, 1, 1], node["scale"]], "VEC3")
            path, interpolation = "scale", "LINEAR"
        clock = append_accessor(document, packed, times, "SCALAR")
        document["accessors"][clock].update(min=[0], max=[float(times[-1])])
        document.setdefault("animations", []).append({
            "name": f"Screen {path} {node['name']}",
            "samplers": [{"input": clock, "output": output, "interpolation": interpolation}],
            "channels": [{"sampler": 0, "target": {"node": index, "path": path}}],
        })
