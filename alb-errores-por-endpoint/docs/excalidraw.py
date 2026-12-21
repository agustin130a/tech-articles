"""Helpers para dibujar una escena de Excalidraw y guardarla como PNG editable.

El PNG lleva la escena adentro (igual que "Embed scene" de Excalidraw): se puede abrir y editar en excalidraw.com.
Íconos (icons/): Kubernetes (kubernetes/community), AWS Architecture Icons, CNCF artwork y Simple Icons.
"""
import base64
import json
import math
import random
import re
import struct
import subprocess
import zlib
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
ICONS = Path(__file__).resolve().parent / "icons"

NAVY, CYAN, SLATE = "#004D71", "#00838A", "#52606D"
INK, MUTED = "#1F2933", "#52606D"
EKS_ORANGE, EKS_BG = "#ED7100", "#FFFBF6"
K8S_BLUE, NS_BG = "#326CE5", "#F3F7FF"
CARD_STROKE = "#C3CBD3"
TINT = {"grafana": "#F46800"}

SANS, MONO = 2, 3  # Excalidraw: Helvetica, Cascadia
LINE_H = 1.25
random.seed(42)
elements, files, _ids = [], {}, 0

# Anchos de Helvetica (por mil), para estimar el ancho de los textos
_HW = {**{c: 556 for c in "abdeghnopqu0123456789$#_"}, **{c: 500 for c in "cksvxyzJ"},
       **{c: 222 for c in "ijl'|"}, **{c: 278 for c in "ft .,:;/!·[]\\"}, "m": 833, "w": 722, "r": 333,
       "-": 333, "(": 333, ")": 333, '"': 355, "@": 1015, "→": 1000, "=": 584, "+": 584,
       **{c: 667 for c in "ABEKPSVXY"}, **{c: 722 for c in "CDHNRUw"}, **{c: 778 for c in "GOQ"},
       "F": 611, "T": 611, "Z": 611, "L": 556, "M": 833, "W": 944, "I": 278}
_ACC = str.maketrans("áéíóúñÁÉÍÓÚÑ", "aeiounAEIOUN")


def text_width(s, size, family=SANS):
    lines = s.split("\n")
    if family == MONO:
        return max(len(l) for l in lines) * size * 0.6
    return max(sum(_HW.get(c, 556) for c in l.translate(_ACC)) for l in lines) * size / 1000


def base(kind, x, y, w, h, **kw):
    global _ids
    _ids += 1
    el = {
        "id": f"{kind[:2]}{_ids}", "type": kind, "x": x, "y": y, "width": w, "height": h, "angle": 0,
        "strokeColor": kw.get("stroke", INK), "backgroundColor": kw.get("bg", "transparent"),
        "fillStyle": "solid", "strokeWidth": kw.get("sw", 2), "strokeStyle": kw.get("style", "solid"),
        "roughness": 0, "opacity": 100, "groupIds": [], "frameId": None,
        "roundness": kw.get("roundness"), "seed": random.randint(1, 2**31 - 1), "version": 1,
        "versionNonce": random.randint(1, 2**31 - 1), "isDeleted": False, "boundElements": None,
        "updated": 1, "created": None, "link": None, "locked": False, "index": None,
    }
    elements.append(el)
    return el


def rect(x, y, w, h, stroke=CARD_STROKE, bg="#FFFFFF", sw=1.5, style="solid"):
    return base("rectangle", x, y, w, h, stroke=stroke, bg=bg, sw=sw, style=style, roundness={"type": 3})


def text(x, y, s, size=15, color=INK, family=SANS, align="left", max_w=None):
    w = text_width(s, size, family)
    if max_w and w > max_w:
        print(f"AVISO: texto más ancho que su caja ({w:.0f} > {max_w:.0f}): {s!r}")
    if align == "center":
        x -= w / 2
    el = base("text", x, y, w, len(s.split("\n")) * size * LINE_H, stroke=color)
    el.update({"text": s, "originalText": s, "fontSize": size, "fontFamily": family, "textAlign": align,
               "verticalAlign": "top", "containerId": None, "lineHeight": LINE_H, "autoResize": True})
    return el


def icon(name, x, y, size):
    svg = (ICONS / f"{name}.svg").read_text()
    svg = svg[svg.index("<svg"):]
    root = re.match(r"<svg[^>]*>", svg).group(0)
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', root).group(1).split()]
    ratio = vb[3] / vb[2]
    w, h = (size, size * ratio) if ratio <= 1 else (size / ratio, size)
    # Tamaño intrínseco explícito: algunos navegadores no dibujan un SVG sin width/height
    new = re.sub(r'\s(width|height)="[^"]*"', "", root)
    fill = f' fill="{TINT[name]}"' if name in TINT else ""
    new = re.sub(r"^<svg", f'<svg width="{w * 4:.0f}" height="{h * 4:.0f}"{fill}', new)
    svg = new + svg[len(root):]
    fid = f"icon-{name}"
    if fid not in files:
        files[fid] = {"mimeType": "image/svg+xml", "id": fid,
                      "dataURL": "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode(),
                      "created": 1765700000000, "lastRetrieved": 1765700000000}
    el = base("image", x + (size - w) / 2, y + (size - h) / 2, w, h, stroke="transparent")
    el.update({"fileId": fid, "status": "saved", "scale": [1, 1], "crop": None})


def arrow(points, color=NAVY, style="solid", sw=2.5):
    x0, y0 = points[0]
    rel = [[px - x0, py - y0] for px, py in points]
    xs, ys = [p[0] for p in rel], [p[1] for p in rel]
    el = base("arrow", x0, y0, max(xs) - min(xs), max(ys) - min(ys), stroke=color, sw=sw, style=style)
    el.update({"points": rel, "lastCommittedPoint": None, "startBinding": None, "endBinding": None,
               "startArrowhead": None, "endArrowhead": "arrow", "elbowed": False})


PILL = {"público": CYAN, "interno": SLATE}


def pill(right, y, label):
    w = text_width(label, 12) + 18
    rect(right - w, y, w, 20, stroke=PILL[label], bg=PILL[label], sw=1)
    text(right - w / 2, y + 2.5, label, size=12, color="#FFFFFF", align="center")


def card(x, y, w, h, icon_name, title, sub, body):
    rect(x, y, w, h)
    icon(icon_name, x + 14, y + 14, 40)
    text(x + 66, y + 14, title, size=17, max_w=w - 74)
    text(x + 66, y + 37, sub, size=13, color=MUTED, max_w=w - 74)
    if body:
        text(x + 16, y + 66, body, size=14, max_w=w - 28)


TILE_H, HEAD, PAD, GAP = 70, 42, 12, 10


def tile(x, y, w, kind, name, sub, tag=None, pvc=False):
    rect(x, y, w, TILE_H)
    icon(f"k8s-{kind}", x + 10, y + 18, 34)
    avail = w - 52 - (30 if pvc else 6)
    text(x + 52, y + 15, name, size=14.5, max_w=avail)
    text(x + 52, y + 37, sub, size=13, color=MUTED, max_w=avail)
    if pvc:
        icon("k8s-pvc", x + w - 32, y + 24, 22)
    if tag:
        pill(x + w - 8, y - 10, tag)


def namespace(x, y, w, title, tiles, cols, logo=None, note=None, h=None):
    """Caja de un namespace con sus cargas en una grilla de `cols` columnas."""
    rows = math.ceil(len(tiles) / cols)
    h = h or HEAD + rows * TILE_H + (rows - 1) * GAP + PAD
    rect(x, y, w, h, stroke=K8S_BLUE, bg=NS_BG, sw=1.5, style="dashed")
    icon("k8s-ns", x + 10, y + 7, 24)
    text(x + 42, y + 9, title, size=15, color=K8S_BLUE, family=MONO, max_w=w - (84 if logo else 50))
    if logo:
        icon(logo, x + 42 + text_width(title, 15, MONO) + 10, y + 8, 22)
    tw = (w - 2 * PAD - (cols - 1) * GAP) / cols
    for i, t in enumerate(tiles):
        tile(x + PAD + (i % cols) * (tw + GAP), y + HEAD + (i // cols) * (TILE_H + GAP), tw, *t)
    if note:
        text(x + PAD + 2, y + h - 34, note, size=13.5, color=MUTED, max_w=w - 2 * PAD)


def badge(cx, cy, n, color=NAVY):
    r = 14
    base("ellipse", cx - r, cy - r, 2 * r, 2 * r, stroke=color, bg=color, sw=1)
    text(cx, cy - 9.5, str(n), size=15, color="#FFFFFF", align="center")


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def embed_scene(png, scene):
    """Agrega la escena al PNG, en el chunk tEXt que lee Excalidraw."""
    payload = {"version": "1", "encoding": "bstring", "compressed": True,
               "encoded": zlib.compress(scene.encode("utf-8"), 9).decode("latin-1")}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("latin-1")
    out, pos = [png[:8]], 8
    while pos < len(png):
        size = 12 + struct.unpack(">I", png[pos:pos + 4])[0]
        kind = png[pos + 4:pos + 8]
        if kind == b"IEND":
            out.append(chunk(b"tEXt", b"application/vnd.excalidraw+json\x00" + data))
        if kind != b"tEXt":
            out.append(png[pos:pos + size])
        pos += size
    return b"".join(out)


def save(destino, W, H):
    """Guarda el diagrama en <esta carpeta>/<destino>, con W píxeles de ancho."""
    scene = {"type": "excalidraw", "version": 2, "source": "https://excalidraw.com", "elements": elements,
             "appState": {"viewBackgroundColor": "#ffffff", "gridSize": 20}, "files": files}

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for e in elements:
        st, bg, sw = e["strokeColor"], e["backgroundColor"], e["strokeWidth"]
        dash = ' stroke-dasharray="8 6"' if e["strokeStyle"] == "dashed" else ""
        fill = bg if bg != "transparent" else "none"
        if e["type"] == "rectangle":
            rx = min(14, 0.25 * min(e["width"], e["height"]))
            svg.append(f'<rect x="{e["x"]}" y="{e["y"]}" width="{e["width"]}" height="{e["height"]}" rx="{rx}" '
                       f'fill="{fill}" stroke="{st}" stroke-width="{sw}"{dash}/>')
        elif e["type"] == "ellipse":
            svg.append(f'<circle cx="{e["x"] + e["width"] / 2}" cy="{e["y"] + e["height"] / 2}" '
                       f'r="{e["width"] / 2}" fill="{fill}" stroke="{st}"/>')
        elif e["type"] == "text":
            fam = "DejaVu Sans Mono" if e["fontFamily"] == MONO else "Liberation Sans"
            for i, line in enumerate(e["text"].split("\n")):
                yy = e["y"] + e["fontSize"] * (i * LINE_H + 1)
                svg.append(f'<text x="{e["x"]}" y="{yy}" font-family="{fam}" font-size="{e["fontSize"]}" '
                           f'fill="{st}" xml:space="preserve">{esc(line)}</text>')
        elif e["type"] == "arrow":
            pts = [(e["x"] + px, e["y"] + py) for px, py in e["points"]]
            svg.append(f'<polyline points="{" ".join(f"{a},{b}" for a, b in pts)}" fill="none" stroke="{st}" '
                       f'stroke-width="{sw}"{dash}/>')
            (ax, ay), (bx, by) = pts[-2], pts[-1]
            ang, L = math.atan2(by - ay, bx - ax), 12
            p1 = (bx - L * math.cos(ang - 0.45), by - L * math.sin(ang - 0.45))
            p2 = (bx - L * math.cos(ang + 0.45), by - L * math.sin(ang + 0.45))
            svg.append(f'<polyline points="{p1[0]},{p1[1]} {bx},{by} {p2[0]},{p2[1]}" fill="none" '
                       f'stroke="{st}" stroke-width="{sw}"/>')
        elif e["type"] == "image":
            svg.append(f'<image x="{e["x"]}" y="{e["y"]}" width="{e["width"]}" height="{e["height"]}" '
                       f'href="{files[e["fileId"]]["dataURL"]}"/>')
    svg.append("</svg>")
    png = subprocess.run(["rsvg-convert", "-w", str(W)], input="\n".join(svg).encode(),
                         capture_output=True, check=True).stdout
    out = ASSETS / destino
    out.write_bytes(embed_scene(png, json.dumps(scene, ensure_ascii=False)))
    print(f"{destino}: {len(elements)} elementos, {len(files)} íconos")
