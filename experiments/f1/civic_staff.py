"""Seated counter staff posed relative to an actual chair and computer keyboard."""

from math import hypot

import trimesh

from floor_geometry import Frame


def add_seated_operator(details, chair, seat_top, desk, desk_top, edge_distance):
    # Screen local +Z looks at the user. The worker sits looking back at it.
    frame = Frame(chair.x, chair.y, -desk.dx, -desk.dz)
    def oval(material, pos, radii):
        mesh = trimesh.creation.icosphere(subdivisions=2)
        mesh.apply_scale(radii)
        mesh.apply_translation(pos)
        details.add(material, mesh, frame)

    def limb(material, start, end, radius):
        details.add(material, trimesh.creation.cylinder(radius, sections=10, segment=(start, end)), frame)

    knee = min(0.25, edge_distance - 0.09)
    keyboard = min(0.68, hypot(desk.x - chair.x, desk.z - chair.y) - 0.15)
    for side in (-1, 1):
        x = side * 0.088
        # Feet and thighs stay on the chair side even for solid source desk plinths.
        limb("Staff trousers", (x, seat_top + 0.11, 0), (x, seat_top + 0.08, knee), 0.070)
        limb("Staff trousers", (x, seat_top + 0.09, knee), (x, max(0.10, seat_top - 0.32), knee), 0.062)
        oval("Staff hair", (x, max(0.08, seat_top - 0.35), knee + 0.018), (0.069, 0.052, 0.068))
        shoulder = (side * 0.175, seat_top + 0.53, 0.04)
        elbow = (side * 0.19, desk_top + 0.105, min(0.22, edge_distance - 0.065))
        wrist = (side * 0.113, desk_top + 0.075, keyboard - 0.052)
        limb("Staff jacket", shoulder, elbow, 0.061)
        limb("Staff jacket", elbow, wrist, 0.047)
        oval("Staff skin", (side * 0.11, desk_top + 0.063, keyboard), (0.041, 0.029, 0.066))
    oval("Staff trousers", (0, seat_top + 0.10, -0.01), (0.163, 0.099, 0.12))
    oval("Staff jacket", (0, seat_top + 0.35, 0.012), (0.184, 0.268, 0.123))
    oval("Staff shirt", (0, seat_top + 0.51, 0.104), (0.050, 0.090, 0.021))
    oval("Staff skin", (0, seat_top + 0.715, 0.048), (0.108, 0.143, 0.105))
    oval("Staff hair", (0, seat_top + 0.777, 0.019), (0.110, 0.093, 0.103))
    details.box("Staff shirt", frame, (0.086, seat_top + 0.45, 0.119), (0.055, 0.067, 0.009))
