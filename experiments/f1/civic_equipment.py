"""Model the equipment identified by name in an indoor civic map."""

from math import ceil

from shapely.geometry import LineString, Point

from civic_shelves import SHELF_MATERIALS, exhibition_shelves
from floor_geometry import Frame, oriented_frame
from floor_labels import fit_lettering


EQUIPMENT_MATERIALS = {
    **SHELF_MATERIALS,
    "Porcelain enamel": ("#f0f6f8", None),
    "Cabinet interior": ("#394b58", None),
    "Control display": ("#92d9f1", "#578fa9"),
    "Bottle aqua": ("#58bac1", None),
    "Bottle orange": ("#eea951", None),
    "Bottle green": ("#91c586", None),
    "Hot tap": ("#cf6555", None),
}


def front_frame(frame, depth, walkways, walls):
    # Prefer the accessible long side. Use the nearest nav edge to break ties.
    def score(side):
        point = Point(frame.point(z=side * (depth / 2 + 0.55))[::2])
        approach = LineString([(frame.x, frame.z), point.coords[0]])
        behind_wall = approach.intersects(walls) or walls.distance(point) < 0.35
        distance = walkways.distance(point) if not walkways.is_empty else 0
        return behind_wall, distance

    if score(-1) < score(1):
        return Frame(frame.x, frame.z, -frame.dx, -frame.dz)
    return frame


def name_strip(details, frame, name, x, y, z, width, height):
    details.box("Room plaques", frame, (x, y, z), (width, height, 0.016))
    details.label(name, frame, (x, y, z + 0.011), fit_lettering(name, width * 0.90, height * 0.76), fascia=True)


def vending_machine(details, frame, w, d, base, name):
    h = 1.77
    front = d / 2
    details.box("Porcelain enamel", frame, (0, base + h / 2, -0.14 * d), (w, h, d * 0.72))
    for side in (-1, 1):
        details.box("Porcelain enamel", frame, (side * w * 0.482, base + h / 2, 0), (w * 0.036, h, d))
    details.box("Cabinet interior", frame, (-0.12 * w, base + 0.99, d * 0.225), (w * 0.68, 1.04, 0.017))
    for row in range(4):
        y = base + 0.48 + row * 0.25
        details.box("Brushed steel", frame, (-0.115 * w, y, d * 0.34), (w * 0.67, 0.026, d * 0.23))
        for col in range(5):
            x = w * (-0.38 + col * 0.132)
            material = ("Bottle aqua", "Bottle orange", "Bottle green")[(row + col // 2) % 3]
            radius = min(0.041, w * 0.052, d * 0.07)
            details.cylinder(material, frame, (x, y + 0.092, d * 0.36), radius, 0.15)
            details.cylinder("Porcelain enamel", frame, (x, y + 0.098, d * 0.36), radius * 1.015, 0.040)
            details.cylinder("Porcelain enamel", frame, (x, y + 0.178, d * 0.36), radius * 0.60, 0.026)
    details.box("Window glass", frame, (-0.115 * w, base + 0.98, front - 0.014), (w * 0.69, 1.07, 0.012))
    details.box("Porcelain enamel", frame, (w * 0.345, base + 0.97, d * 0.35), (w * 0.24, 1.10, d * 0.29))
    details.box("Control display", frame, (w * 0.345, base + 1.19, front), (w * 0.18, 0.20, 0.014))
    for row in range(3):
        for col in range(3):
            details.box("Cabinet interior", frame, (w * (0.289 + col * 0.053), base + 1.01 - row * 0.044, front), (w * 0.034, 0.027, 0.016))
    details.box("Porcelain enamel", frame, (0, base + 0.24, 0), (w, 0.43, d))
    details.box("Cabinet interior", frame, (-w * 0.07, base + 0.26, front), (w * 0.68, 0.14, 0.016))
    name_strip(details, frame, name, 0, base + 1.63, front - 0.008, w, 0.26)


def water_dispenser(details, frame, w, d, base, name):
    front = d / 2
    details.box("Brushed steel", frame, (0, base + 0.36, 0), (w, 0.72, d))
    details.box("Cabinet interior", frame, (0, base + 0.90, -d * 0.21), (w * 0.94, 0.42, d * 0.50))
    details.box("Porcelain enamel", frame, (0, base + 1.20, 0), (w, 0.30, d))
    name_strip(details, frame, name, 0, base + 1.22, front, w * 0.85, 0.15)
    for side, color in ((-1, "Hot tap"), (1, "Bottle aqua")):
        x = side * w * 0.21
        details.box("Brushed steel", frame, (x, base + 1.015, d * 0.15), (0.045, 0.045, d * 0.39))
        details.cylinder("Brushed steel", frame, (x, base + 0.98, d * 0.33), 0.022, 0.07)
        details.box(color, frame, (x, base + 1.005, d * 0.39), (0.058, 0.040, 0.090))
    details.box("Cabinet interior", frame, (w * 0.32, base + 0.54, front), (0.018, 0.12, 0.018))
    for i in range(6):
        details.box("Cabinet interior", frame, (0, base + 0.724, d * (0.10 + i * 0.066)), (w * 0.82, 0.012, 0.012))


def terminal(details, frame, w, d, base, name):
    tabletop = "桌面" in name
    h = 0.34 if tabletop else 1.32
    details.box("Porcelain enamel", frame, (0, base + h * 0.29, 0), (w * 0.70, h * 0.58, d * 0.78))
    details.box("Cabinet interior", frame, (0, base + h * 0.75, 0), (w, h * 0.47, d * 0.78))
    details.box("Control display", frame, (0, base + h * 0.79, d * 0.40), (w * 0.83, h * 0.29, 0.014))
    for i in range(3):
        details.box("Porcelain enamel", frame, (-w * 0.08, base + h * (0.87 - i * 0.065), d * 0.40 + 0.009),
                    (w * (0.48 - i * 0.07), h * 0.018, 0.009))
    details.box("Monitor", frame, (0, base + h * 0.45, d * 0.40), (w * 0.41, h * 0.035, 0.014))
    name_strip(details, frame, name, 0, base + h * 1.03, d * 0.37, w, h * 0.10)


def welcome_robot(details, frame, w, d, base, name):
    r = min(w, d) * 0.43
    details.cylinder("Cabinet interior", frame, (0, base + 0.11, 0), r, 0.18, sections=24)
    details.cylinder("Porcelain enamel", frame, (0, base + 0.48, 0), r * 0.82, 0.64, sections=24)
    details.sphere("Porcelain enamel", frame, (0, base + 0.86, 0), r)
    details.box("Control display", frame, (0, base + 0.70, r * 0.79), (w * 0.56, 0.19, 0.03))
    details.sphere("Porcelain enamel", frame, (0, base + 1.13, 0), r * 1.07)
    details.box("Monitor", frame, (0, base + 1.14, r * 0.94), (w * 0.59, 0.12, 0.035))
    for side in (-1, 1):
        details.sphere("Control display", frame, (side * w * 0.12, base + 1.15, r * 1.07), 0.019)


def shelving(details, polygon, frame, width, depth, base, height, books):
    # Sample across the narrow cabinet footprint so even curved runs keep their aisle clear.
    levels = 3
    for level in range(levels + 1):
        details.inlay("Porcelain enamel", polygon, base + level * height / levels)
    bays = max(1, ceil(width / 0.92))
    for i in range(bays):
        x = width * ((i + 0.5) / bays - 0.5)
        cross = LineString([frame.point(x=x, z=z)[::2] for z in (-depth, depth)])
        clipped = polygon.intersection(cross)
        for span in getattr(clipped, "geoms", [clipped]):
            if span.geom_type != "LineString" or span.length < 0.16:
                continue
            center = span.interpolate(0.5, normalized=True)
            shelf = Frame(center.x, center.y, frame.dx, frame.dz)
            details.box("Brushed steel", shelf, (0, base + height / 2, 0),
                        (0.035, height, span.length * 0.88))
            content_depth = min(0.19, span.length * 0.52)
            for row in range(levels):
                y = base + row * height / levels
                if books:
                    for j in range(4):
                        offset = (j + 1) * 0.063
                        if not polygon.covers(Point(shelf.point(x=offset)[::2]).buffer(content_depth * 0.6)):
                            continue
                        cover = ("Room plaques", "Bottle aqua", "Porcelain enamel")[(i + j + row) % 3]
                        book_height = min(height / levels * 0.82, 0.23 + (j % 3) * 0.031)
                        details.box(cover, shelf, (offset, y + book_height / 2, 0),
                                    (0.052, book_height, content_depth))
                elif polygon.covers(Point(shelf.point(x=0.21)[::2]).buffer(0.1)):
                    details.box("Room plaques", shelf, (0.21, y + 0.08, 0), (0.15, 0.16, 0.05))


def civic_appliances(details, features, polygons, walkways, walls):
    # Retain a low base with the original mesh identity beneath each assembled fixture.
    plinths = {}
    for feature in features:
        name = feature["name"] or ""
        if feature["kind"] != "model" or not name or feature["typeId"] == 300400:
            continue
        if feature["typeId"] == 200502 and name in ("书架", "展示柜"):
            polygon = polygons[id(feature)]
            if polygon.geom_type == "Polygon":
                frame, width, depth = oriented_frame(polygon)
                base = feature["sourceBaseHeight"]
                shelf_base = base + 0.04
                height = feature["sourceHeight"] - shelf_base
                if height >= 0.6:
                    front = front_frame(frame, depth, walkways, walls)
                    fitted = exhibition_shelves(details, polygon, front, width, depth, shelf_base, height, name == "书架")
                    if not fitted:
                        shelving(details, polygon, frame, width, depth, shelf_base, height, name == "书架")
                    plinths[feature["id"]] = (base, shelf_base)
            continue
        if any(term in name for term in ("售卖机", "售货机", "贩卖机")):
            assemble = vending_machine
        elif any(term in name for term in ("开水机", "饮水机", "直饮机")):
            assemble = water_dispenser
        elif any(term in name for term in ("取号机", "查询机", "叫号机")):
            assemble = terminal
        elif "迎宾机器人" in name:
            assemble = welcome_robot
        else:
            continue
        polygon = polygons[id(feature)]
        if polygon.geom_type != "Polygon" or polygon.area > 5:
            continue
        frame, width, depth = oriented_frame(polygon)
        frame = front_frame(frame, depth, walkways, walls)
        base = feature["sourceBaseHeight"]
        if "桌面" in name:
            base = max([base, *(desk["sourceHeight"] for desk in features if desk["typeId"] == 200501
                                and polygons[id(desk)].buffer(0.06).covers(polygon.representative_point()))])
        plinths[feature["id"]] = (base, base + 0.04)
        assemble(details, frame, width, depth, base + 0.04, name)
    return plinths
