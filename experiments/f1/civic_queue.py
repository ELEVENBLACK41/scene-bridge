"""Simulated ticket calls above the labelled service windows of civic maps."""

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

from civic_screen import write_screen_pages
from floor_geometry import Frame
from floor_labels import label_font


@dataclass(frozen=True)
class QueueDisplay:
    frame: Frame
    corners: list
    feature: dict
    label: str


def add_queue_displays(details, front, feature):
    # Keep a sign centred on the service label. Only long counters need repeaters.
    count = 1 + 2 * int(front.width / 12)
    pitch = front.width / count
    width = min(2.42, pitch - 0.14)
    if width < 1.08:
        return
    height = width * 0.30
    bottom = front.top + 1.31
    y = bottom + height / 2
    for index in range(count):
        frame = front.at((index + 0.5) * pitch)
        # A central saddle stays on the glass rail even around a tight curved return.
        details.box("Brushed steel", frame, (0, bottom - 0.14, 0), (0.18, 0.28, 0.07))
        details.box("Brushed steel", frame, (0, bottom - 0.02, 0), (width * 0.40, 0.04, 0.10))
        details.box("Brushed steel", frame, (0, y, 0), (width, height, 0.11))
        details.box("Monitor", frame, (0, y, 0.059), (width - 0.022, height - 0.022, 0.018))
        corners = [frame.point(u * (width - 0.06) / 2, y + v * (height - 0.06) / 2, 0.073)
                   for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        details.queue_displays.append(QueueDisplay(frame, corners, feature, front.label))


def ticket_page(window, ticket):
    image = Image.new("RGB", (400, 112), "#180d10")
    draw = ImageDraw.Draw(image)
    draw.text((200, 30), f"请 {ticket} 号", font=label_font(53), anchor="mm", fill="#ff6546", stroke_width=2)
    draw.text((200, 84), f"到 {window} 号窗口办理业务", font=label_font(37),
              anchor="mm", fill="#ff4736", stroke_width=1)
    # A faint grid retains the dot-matrix appearance up close without losing thin
    # strokes when the map is viewed at a distance.
    pixels = np.array(image)
    pixels[::4, :] = pixels[::4, :] // 2
    pixels[:, ::4] = pixels[:, ::4] // 2
    return Image.fromarray(pixels)


def write_queue_displays(scene, floor_name, displays):
    # Each window keeps its number. Interleave ticket ranges so staggered calls
    # on neighbouring boards never invite the same person to two counters.
    for number, display in enumerate(displays, 1):
        window = f"{number:02d}"
        tickets = [f"A{20 + number + page * len(displays):03d}" for page in range(3)]
        metadata = {
            "kind": "detail", "role": "queue display", "floor": floor_name,
            "sourceId": display.feature["id"], "sourceFid": display.feature["fid"], "label": display.label,
            "window": window, "demo": True, "tickets": tickets, "pageSeconds": 6 + number % 4,
        }
        pages = [ticket_page(window, ticket) for ticket in tickets]
        write_screen_pages(scene, floor_name, f"{floor_name}_queue_{window}", metadata,
                           display.frame, display.corners, pages)
