"""Local frames and footprints shared by indoor architectural details."""

import re
from dataclasses import dataclass
from math import hypot

import numpy as np
from shapely import make_valid
from shapely.geometry import Polygon


def is_entrance(feature):
    name = (feature["name"] or "").strip()
    return feature["typeId"] in (200001, 200031) or bool(re.fullmatch(r"[0-9零一二三四五六七八九十]+号门", name))


@dataclass(frozen=True)
class Frame:
    x: float
    z: float
    dx: float
    dz: float

    def point(self, x=0, y=0, z=0):
        return (self.x + x * self.dx - z * self.dz, y, self.z + x * self.dz + z * self.dx)

    def matrix(self):
        return np.array([[self.dx, 0, -self.dz, self.x], [0, 1, 0, 0],
                         [self.dz, 0, self.dx, self.z], [0, 0, 0, 1]])


def footprint(feature, origin):
    def local(ring):
        return [(x - origin[0], origin[1] - y) for x, y in ring]

    polygon = Polygon(local(feature["outer"]), [local(ring) for ring in feature["holes"]])
    return polygon if polygon.is_valid else make_valid(polygon)


def oriented_frame(polygon):
    rect = polygon.minimum_rotated_rectangle
    corners = list(rect.exterior.coords)
    edges = [(x2 - x1, z2 - z1) for (x1, z1), (x2, z2) in zip(corners, corners[1:])]
    dx, dz = max(edges, key=lambda edge: hypot(*edge))
    width, depth = hypot(dx, dz), min(hypot(*edge) for edge in edges)
    if dx < -1e-5 or (abs(dx) < 1e-5 and dz < 0):
        dx, dz = -dx, -dz
    center = rect.centroid
    return Frame(center.x, center.y, dx / width, dz / width), width, depth
