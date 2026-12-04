"""Add a separate ceiling slab to enclosed offices using the adjoining wall elevations."""

from collections import Counter

import numpy as np
from shapely import STRtree, union_all


def office_roof_heights(features, polygons):
    walls = [f for f in features if f["kind"] == "model" and f["typeId"] in (300000, 300001)]
    # Allow the gap between a room fill and the inside face of the structure.
    envelopes = [polygons[id(wall)].buffer(0.15) for wall in walls]
    index = STRtree(envelopes)
    heights = {}
    for room in features:
        name = (room["name"] or "").strip()
        if room["kind"] != "model" or not name.endswith(("办公室", "后台审批", "后台审批室")):
            continue
        polygon = polygons[id(room)]
        if polygon.geom_type != "Polygon":
            continue
        perimeter = polygon.exterior
        contact, support_by_height = [], Counter()
        for i in index.query(perimeter, predicate="intersects"):
            height = walls[i]["sourceHeight"]
            if height - room["sourceHeight"] < 0.15:
                continue
            span = perimeter.intersection(envelopes[i])
            contact.append(span)
            support_by_height[height] += span.length
        # Doorways interrupt an enclosed perimeter. Open desks and civic zones have no cap.
        if union_all(contact).length >= 0.80 * perimeter.length:
            heights[room["id"]] = support_by_height.most_common(1)[0][0]
    return heights


def add_office_roof(scene, floor_name, feature, floor_mesh, wall_top):
    # Copy the already triangulated room floor, retaining its precise outline and voids.
    bottom, top = floor_mesh.bounds[:, 1]
    thickness = 0.10
    transform = np.eye(4)
    transform[1, 1] = thickness / (top - bottom)
    transform[1, 3] = wall_top - top * transform[1, 1]
    roof = floor_mesh.copy()
    roof.apply_transform(transform)
    name = f"{floor_name}_office_roof_{feature['id']}"
    scene.add_geometry(roof, geom_name=name, node_name=name, parent_node_name=floor_name,
                       metadata={"kind": "roof", "role": "office roof", "sourceId": feature["id"],
                                 "sourceFid": feature["fid"], "sourceTypeId": feature["typeId"],
                                 "sourceName": feature["name"], "wallTop": wall_top})
