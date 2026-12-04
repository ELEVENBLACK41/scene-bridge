"""Architectural palettes for public institutions and state-owned enterprises."""

from palette_templates import semantic_template

# The accent marks public-facing destinations; the route has its own contrast color.
STYLES = (
    ("civic-service", "政务大厅", "#e5f1fa", 2.48, "#f9fcff", "#f0f7ff", "#ffffff", "#d5edff", "#71b5e0", "#dce6ee"),
    ("civic-reception", "总部接待", "#ede6dc", 1.48, "#ddd2c1", "#b5a697", "#d4bea5", "#a47c55", "#705642", "#c8bcae"),
    ("civic-operations", "运行总览", "#101d30", 1.22, "#34465b", "#526780", "#415973", "#34788b", "#375f80", "#506278"),
    ("civic-assembly", "国企礼堂", "#ede2cf", 1.48, "#dfd0b8", "#d5c1a2", "#ddc9b1", "#ae6958", "#853a36", "#d5c3a9"),
    ("civic-party", "党建文化", "#f3ebe1", 2.42, "#fff9ed", "#fff4df", "#fffbf1", "#f3e0ce", "#ba332c", "#eadbc4"),
)


def destination_role(name):
    if any(word in name for word in ("窗口", "咨询", "接待", "帮办", "服务台", "办税", "审批", "受理")):
        return "service"
    if any(word in name for word in ("大厅", "礼堂", "会议", "报告厅")):
        return "hall"
    return None


def civic_templates(floors):
    features = [feature for floor in floors for feature in floor["features"] if feature["kind"] == "model"]
    type_ids = {feature["typeId"] for feature in features}
    templates = []
    for key, label, background, fill, slab, wall, room, service, accent, roof in STYLES:
        colors = {
            "extent": slab, "structure": wall, "other": room, "room": room,
            "service": service, "hall": service, "vertical": accent, "entrance": accent,
            "utility": wall, "parking": slab, "exhibit": room, "office roof": roof,
        }
        template = semantic_template(key, label, background, fill, colors, type_ids)
        roles = {material["name"]: index for index, material in enumerate(template["materials"])}
        template["indexes"]["roof"] = roles["office roof"]
        template["materials"][roles["office roof"]]["roughness"] = 0.90
        template["indexes"]["200005"] = roles["structure"]
        template["indexes"]["200503"] = roles["vertical"]
        template["fidIndexes"] = {
            feature["fid"]: roles[role] for feature in features
            if feature["fid"] and (role := destination_role(feature["name"] or ""))
        }
        trim = "#bb975b" if key == "civic-assembly" else accent
        template["detailColors"] = {
            "Entrance glow": accent, "Bronze frames": accent, "Champagne metal": trim,
            "Stone treads": wall, "Portal and handrail lights": trim, "Roof edging": trim,
            "Seat upholstery": accent, "Room plaques": accent,
            "Route lamp glow": "#4699fa", "Route guide inlay": "#aedbff",
        }
        template["detailColors"]["Entrance fascia"] = {
            "civic-service": "#20537a", "civic-reception": "#574536",
            "civic-operations": "#284866", "civic-assembly": "#723b37", "civic-party": "#a42024",
        }[key]
        if key in ("civic-party", "civic-service"):
            template["materials"][roles["extent"]]["unlit"] = True
        if key == "civic-party":
            template["detailColors"].update({
                "Route lamp glow": "#ef9e49", "Route guide inlay": "#e8bf83",
                "Escalator guide light": "#ffe7b9", "Lift accessible blue": "#a72825",
                "Room plaques": "#ad2427", "Seat upholstery": "#c2473b", "Brushed steel": "#c4b4a3",
                "Stone treads": "#f2e1cf", "Champagne metal": "#c8a46a", "Bronze frames": "#785745",
                "Staff jacket": "#923434", "Screen header": "#a94739", "Entrance glow": "#ebe0ca",
                "Stair nosing": "#c39164", "Escalator belt": "#673839",
            })
        if key == "civic-service":
            template["detailColors"].update({
                "Room plaques": "#3677a6", "Seat upholstery": "#83bee6", "Brushed steel": "#bbcdd7",
                "Stone treads": "#dae6ee", "Champagne metal": "#b8cfdd",
            })
        template["detailEmissionStrengths"] = {
            "Route lamp glow": 3.9 if key == "civic-party" else 20.0,
            "Exhibit cove": 1.35, "Reading ring": 3.2, "Screen light": 2.8,
        }
        template["bloom"] = {"strength": 0.56, "radius": 0.22, "threshold": 1.65}
        template["swatches"] = [slab, accent, "#c8a46a" if key == "civic-party" else "#77baff"]
        templates.append(template)
    return templates
