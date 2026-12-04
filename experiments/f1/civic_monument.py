"""Architectural ornaments for the party-culture template."""

from math import cos, pi, sin

import trimesh

from floor_geometry import Frame
from floor_labels import fit_lettering


def gold_star(details, frame, x, y, z, radius):
    vertices = [(x, y, z + radius * 0.32)]
    for i in range(10):
        r = radius if i % 2 == 0 else radius * 0.382
        vertices.append((x - r * sin(i * pi / 5), y + r * cos(i * pi / 5), z))
    faces = [(0, i + 1, (i + 1) % 10 + 1) for i in range(10)]
    star = trimesh.Trimesh(vertices, faces, process=False)
    star.unmerge_vertices()
    details.add("Gilt relief", star, frame)


def entrance_trim(details, frame, width, height, header):
    # Stand proud of the wider stone columns in the assembly hall.
    offset = 0.05 if details.civic_style == "civic-assembly" and width >= 3 else 0
    for side in (-1, 1):
        cx, _, cz = frame.point(z=side * offset)
        face = Frame(cx, cz, side * frame.dx, side * frame.dz)
        for direction, motto in ((-1, "不忘初心"), (1, "牢记使命")):
            x = direction * (width - 0.29) / 2
            y = (height - header) / 2
            details.box("Gilt relief", face, (x, y, 0.18), (0.264, 2.06, 0.024))
            details.box("Exhibit lacquer", face, (x, y, 0.20), (0.238, 2.02, 0.024))
            gold_star(details, face, x, y + 0.78, 0.213, 0.10)
            for row, char in enumerate(motto):
                details.label(char, face, (x, y + 0.39 - row * 0.36, 0.216),
                              fit_lettering(char, 0.19, 0.21), fascia=True, ink="#ffe19c")
    details.box("Gilt relief", frame, (0, height + 0.035, 0), (width, 0.07, 0.42))
    span = width - 0.29
    for x in (-span / 2, span / 2):
        details.cylinder("Gilt relief", frame, (x, height + 0.24, 0), 0.024, 0.34, sections=12)
        details.sphere("Gilt relief", frame, (x, height + 0.43, 0), 0.045)
    details.entrance_ribbons.append((frame, span, height))
