"""Pillow-only fitness-curve figure in the style of the paper's Fig. 2."""
import math

from PIL import Image, ImageDraw, ImageFont

COLORS = {"ea": (31, 119, 180), "random": (255, 127, 14)}
LABELS = {"ea": "Evolutionary Search", "random": "Random Search"}
COLORS.update({"wfc_ea": (31,119,180), "wfc_random": (255,127,14),
               "direct_ea": (44,160,44), "direct_random": (214,39,40)})
LABELS.update({"wfc_ea": "WFC EA", "wfc_random": "WFC random",
               "direct_ea": "Direct EA", "direct_random": "Direct random"})
PANEL_W, PANEL_H = 720, 440
LEFT, RIGHT, TOP, BOTTOM = 90, 25, 55, 70


def nice_step(span, max_ticks):
    for step in (0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500):
        if span / step <= max_ticks:
            return step
    return span


def ticks(lo, hi, step):
    start = math.ceil(lo / step - 1e-9)
    return [round(i * step, 6) for i in range(start, math.floor(hi / step + 1e-9) + 1)]


def draw_panel(image, origin, title, series, ylim, generations, legend=True):
    """series: {method: (line, band)} where band is (low, high) or None."""
    ox, oy = origin
    x0, y0, x1, y1 = ox + LEFT, oy + TOP, ox + PANEL_W - RIGHT, oy + PANEL_H - BOTTOM
    lo, hi = ylim
    sx = lambda g: x0 + (x1 - x0) * g / max(generations - 1, 1)
    sy = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)
    draw = ImageDraw.Draw(image)
    small, big = ImageFont.load_default(16), ImageFont.load_default(22)
    for v in ticks(lo, hi, nice_step(hi - lo, 7)):
        draw.line([(x0, sy(v)), (x1, sy(v))], fill=(232, 232, 232))
        draw.text((x0 - 8, sy(v)), f"{v:g}", fill="black", font=small, anchor="rm")
    for g in ticks(0, generations, nice_step(generations, 6)):
        if g <= generations:
            x = sx(max(g - 1, 0)) if g else x0
            draw.line([(x, y0), (x, y1)], fill=(232, 232, 232))
            draw.text((x, y1 + 8), f"{g:g}", fill="black", font=small, anchor="ma")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shade = ImageDraw.Draw(overlay)
    for method, (_, band) in series.items():
        if band is not None:
            low, high = band
            points = [(sx(g), sy(v)) for g, v in enumerate(high)]
            points += [(sx(g), sy(v)) for g, v in reversed(list(enumerate(low)))]
            shade.polygon(points, fill=(*COLORS[method], 45))
    image.alpha_composite(overlay)
    draw = ImageDraw.Draw(image)
    for method, (line, _) in series.items():
        draw.line([(sx(g), sy(v)) for g, v in enumerate(line)], fill=COLORS[method], width=3)
    draw.rectangle([x0, y0, x1, y1], outline="black", width=1)
    draw.text(((x0 + x1) / 2, oy + 18), title, fill="black", font=big, anchor="mm")
    draw.text(((x0 + x1) / 2, y1 + 42), "Generation", fill="black", font=small, anchor="mm")
    label = Image.new("RGBA", (200, 24), (0, 0, 0, 0))
    ImageDraw.Draw(label).text((100, 12), "Best Fitness", fill="black", font=small, anchor="mm")
    image.alpha_composite(label.rotate(90, expand=True), (ox + 8, int((y0 + y1) / 2) - 100))
    if legend:
        lx, ly = x1 - 230, y1 - 20 - 28 * len(series)
        draw.rectangle([lx, ly, x1 - 10, y1 - 10], fill="white", outline=(200, 200, 200))
        for k, method in enumerate(series):
            y = ly + 20 + 28 * k
            draw.line([(lx + 10, y), (lx + 40, y)], fill=COLORS[method], width=3)
            draw.text((lx + 50, y), LABELS[method], fill="black", font=small, anchor="lm")


def plot_curves(path, panels, generations, shared_legend=False):
    """panels: [(title, {method: (line, band)})]; one shared y range so panels compare directly."""
    values = [v for _, series in panels for line, band in series.values()
              for v in (line + (band[0] + band[1] if band else []))]
    lo = math.floor(min(values) / 0.05) * 0.05
    hi = min(math.ceil(max(values) / 0.05) * 0.05, 1.0)
    if hi - lo < 0.1:
        lo = max(hi - 0.1, 0.0)
    image = Image.new("RGBA", (PANEL_W * len(panels), PANEL_H + (40 if shared_legend else 0)), "white")
    for k, (title, series) in enumerate(panels):
        draw_panel(image, (k * PANEL_W, 0), title, series, (lo, hi), generations, legend=not shared_legend)
    if shared_legend:
        methods = list(dict.fromkeys(m for _, series in panels for m in series))
        draw = ImageDraw.Draw(image)
        for k, method in enumerate(methods):
            x = image.width/2 - len(methods)*110 + k*220
            draw.line((x,PANEL_H+18,x+32,PANEL_H+18),fill=COLORS[method],width=3)
            draw.text((x+42,PANEL_H+18),LABELS[method],font=ImageFont.load_default(16),fill="black",anchor="lm")
    image.convert("RGB").save(path)
