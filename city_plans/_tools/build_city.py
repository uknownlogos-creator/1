"""Сборка city_plans/<city>.json и <city>_trace.png из исходника в пикселях листа.

Запуск:
    python3 -I city_plans/_tools/build_city.py city_plans/_src/<city>.src.json <склейка.jpg> city_plans/

Исходник (<city>.src.json) повторяет схему из задания, но координаты в нём только
пиксельные (px, px-полилинии). Сборщик:
  * строит полигон стены в пикселях (wall.px_polygon или wall.px_rounded_rect);
  * берёт центр стены (центр охватывающего прямоугольника) за начало координат;
  * поворачивает лист так, чтобы север был вверху (plan.rotation_deg, против часовой);
  * подбирает единый масштаб м/px так, чтобы периметр стены совпал с окружностью из текста;
  * заполняет все поля *_m, считает проверки по расстояниям из текста (scale.checks);
  * рисует трассировку: стена, вода, улицы, точки с идентификаторами.
"""
import json, math, sys, os
from PIL import Image, ImageDraw, ImageFont


def rounded_rect(x0, y0, x1, y1, r, n=12):
    pts = []
    corners = [((x1 - r, y0 + r), -90, 0), ((x1 - r, y1 - r), 0, 90),
               ((x0 + r, y1 - r), 90, 180), ((x0 + r, y0 + r), 180, 270)]
    for (cx, cy), a0, a1 in corners:
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.append([cx + r * math.cos(a), cy + r * math.sin(a)])
    return pts


def perimeter(poly):
    return sum(math.dist(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))


def main(src_path, img_path, out_dir):
    src = json.load(open(src_path, encoding="utf-8"))
    city = src["city"]
    wall = src["wall"]
    if "px_rounded_rect" in wall:
        rr = wall["px_rounded_rect"]
        poly_px = rounded_rect(rr["x0"], rr["y0"], rr["x1"], rr["y1"], rr["r"])
    else:
        poly_px = wall["px_polygon"]
    xs = [p[0] for p in poly_px]; ys = [p[1] for p in poly_px]
    cx = src["plan"].get("center_px", [None, None])[0] or (min(xs) + max(xs)) / 2
    cy = src["plan"].get("center_px", [None, None])[1] or (min(ys) + max(ys)) / 2
    rot = math.radians(src["plan"].get("rotation_deg", 0))
    per_px = perimeter(poly_px)
    sc = src["scale"]
    circ_m = sc.get("circumference_m")
    # без окружности из текста — допущенный масштаб (помечен в исходнике как assumed)
    s = circ_m / per_px if circ_m else sc["assumed_m_per_px"]
    sc["m_per_px"] = round(s, 4)
    sc["wall_perimeter_px"] = round(per_px, 1)

    def to_m(p):
        dx, dy = (p[0] - cx), (cy - p[1])  # y на север
        x = dx * math.cos(rot) - dy * math.sin(rot)
        y = dx * math.sin(rot) + dy * math.cos(rot)
        return [round(x * s, 1), round(y * s, 1)]

    def rot_dir(v):
        dx, dy = v[0], v[1]
        return [round(dx * math.cos(rot) - dy * math.sin(rot), 3), round(dx * math.sin(rot) + dy * math.cos(rot), 3)]

    wall["polygon_m"] = [to_m(p) for p in poly_px[::2]]
    wall["polygon_px"] = [[round(a), round(b)] for a, b in poly_px[::2]]
    for key in ("gates", "water_gates", "bridges", "sites", "wards_markets", "outside_walls"):
        for e in src.get(key, []):
            if e.get("px"):
                e["at_m"] = to_m(e["px"])
            if key == "gates" and e.get("out_sheet"):
                e["out"] = rot_dir(e.pop("out_sheet"))
    for key, pk, mk in (("waterways", "px", "polyline_m"), ("streets", "px", "polyline_m"), ("terrain", "px", "outline_m")):
        for e in src.get(key, []):
            if e.get(pk):
                e[mk] = [to_m(p) for p in e[pk]]

    # проверки по расстояниям из текста
    index = {}
    for key in ("gates", "water_gates", "bridges", "sites", "wards_markets"):
        for e in src.get(key, []):
            if e.get("id") and e.get("at_m"):
                index[e["id"]] = e["at_m"]
    res = []
    for c in sc.get("checks", []):
        a, b = index.get(c["from"]), index.get(c["to"])
        if a and b:
            d = math.dist(a, b)
            c["sheet_m"] = round(d, 1)
            c["residual_m"] = round(d - c["text_m"], 1)
            c["ratio_sheet_to_text"] = round(d / c["text_m"], 2)
            res.append(c["residual_m"])
    sc["residual_m"] = res

    # порядок полей как в задании
    order = ["city", "zh", "plan", "text_sources", "scale", "wall", "moat", "gates", "water_gates", "waterways",
             "streets", "bridges", "sites", "terrain", "wards_markets", "outside_walls", "changes_by_year",
             "vs_game_template", "open_questions"]
    out = {k: src[k] for k in order if k in src}
    for k in src:
        if k not in out:
            out[k] = src[k]
    json.dump(out, open(os.path.join(out_dir, f"{city}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # трассировка
    im = Image.open(img_path).convert("RGB")
    W = 1920
    k = W / im.width
    im = im.resize((W, int(im.height * k)))
    d = ImageDraw.Draw(im, "RGBA")
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
    except Exception:
        f = None
    P = lambda p: (p[0] * k, p[1] * k)
    d.line([P(p) for p in poly_px] + [P(poly_px[0])], fill=(220, 0, 0, 200), width=4)
    for e in src.get("waterways", []):
        if e.get("px"):
            d.line([P(p) for p in e["px"]], fill=(0, 90, 255, 170), width=7)
            d.text(P(e["px"][len(e["px"]) // 2]), e["id"], fill=(0, 40, 200), font=f)
    for e in src.get("streets", []):
        if e.get("px"):
            d.line([P(p) for p in e["px"]], fill=(255, 140, 0, 170), width=4)
            d.text(P(e["px"][0]), e["id"], fill=(180, 90, 0), font=f)
    for e in src.get("terrain", []):
        if e.get("px"):
            d.polygon([P(p) for p in e["px"]], outline=(120, 70, 0, 255))
            d.text(P(e["px"][0]), e["id"], fill=(120, 70, 0), font=f)
    colors = {"gates": (220, 0, 0), "water_gates": (0, 0, 200), "bridges": (150, 0, 180), "sites": (0, 140, 0),
              "wards_markets": (200, 0, 120)}
    for key, col in colors.items():
        for e in src.get(key, []):
            if e.get("px"):
                x, y = P(e["px"])
                r = 7 if key in ("gates", "sites") else 5
                d.ellipse([x - r, y - r, x + r, y + r], fill=col + (200,), outline=(0, 0, 0))
                d.text((x + 8, y - 7), e.get("id", ""), fill=col, font=f, stroke_width=2, stroke_fill=(255, 255, 255))
    im.save(os.path.join(out_dir, f"{city}_trace.png"), optimize=True)
    print(city, "m/px", round(s, 4), "perimeter px", round(per_px), "checks", res)


if __name__ == "__main__":
    main(*sys.argv[1:4])
