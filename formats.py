"""Print formats: a photo laid out as a postcard, instant print, film frame and so on.

Pure drawing code used by core.render_ratio_image. Every measurement is a fraction of the photo's
short side, so a small preview matches the full-size export. The photo is scaled, never cropped.

A format is a pair of functions:
  measure(pw, ph, t, text) -> (width, height, photo_x, photo_y) of the whole print
  paint(p)                 -> draws the print around the already pasted photo (see Print)
"""
import math

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageStat

FILL = 0.92          # share of the canvas the print may take up
TEXT_SCALE = 1.3     # keeps lettering about as large as on a classic frame, where sizes follow the canvas
BACKDROPS = {"white": (255, 255, 255), "cream": (236, 230, 218), "black": (14, 14, 14)}
POSTCARDS = ("caption", "letters", "map")     # postcard designs
LOCATED = ("postcard", "instant", "postage")   # formats that print where the photo was taken
# Bundled fonts for lettering that belongs to the object rather than to the user's stamp.
BLOCK, SCRIPT, MARK = "ArchivoBlack.ttf", "BetaniaPatmos.ttf", "RobotoCondensed.ttf"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


class Text:
    """What the stamp says. Falsy when there is nothing to print.

    town, area, country: where the photo was taken ("Moab", "Utah", "United States"), or empty.
    dots: towns around it, see places.dots. value: the figure on a postage stamp.
    title and details are the two usual lines, the place included; own_title and facts leave it out.
    """

    def __init__(self, title="", details=(), divider="   ", date=(), number="", town="", area="", country="",
                 position="", dots=(), value="", design="caption", covered=(BLOCK, SCRIPT)):
        self.own_title, self.date, self.number = title, date, number
        self.town, self.area, self.country = town, area, country
        self.position, self.dots, self.value, self.design = position, dots, value, design
        self.where = ", ".join(dict.fromkeys(v for v in (town, area) if v))
        self.covered = covered          # which of the lettering fonts have every character of the title
        self.title = title or self.where
        self.facts = divider.join(d for d in details if d)
        self.details = divider.join(v for v in (self.where if title else "", self.facts) if v)

    def __bool__(self):
        return bool(self.title or self.details or self.position)

    def height(self, t):
        """Height of the title and details stacked, at text size t."""
        return (1.7 * t if self.title else 0) + (1.25 * t if self.details else 0)

    def day(self):
        year, month, day = self.date
        return f"{day} {MONTHS[month - 1].title()} {year}"


class Print:
    """The print being drawn: its image, outline mask and helpers."""

    def __init__(self, photo, box, t, text, load_font, color):
        self.w, self.h, self.x, self.y = box
        self.pw, self.ph = photo.size
        self.s, self.t, self.text = min(photo.size), t, text
        self.load_font = load_font
        self.shrunk = False
        self.image = Image.new("RGB", (self.w, self.h), color)
        self.mask = None                      # None: the full rectangle
        self.draw = ImageDraw.Draw(self.image)
        self.photo = photo

    def paste_photo(self, radius=0):
        self.image.paste(self.photo, (self.x, self.y), rounded(self.photo.size, radius) if radius else None)

    def write(self, value, xy, size, color, anchor="mm", max_width=None, font_file=None):
        """Draw one line, shrinking it until it fits. Returns its width. font_file: other than the stamp font."""
        if not value:
            return 0
        size = max(6, int(round(size)))
        font = self.load_font(size, font_file)
        while max_width and size > 6 and font.getlength(value) > max_width:
            size -= 1
            font = self.load_font(size, font_file)
            self.shrunk = True
        self.draw.text(xy, value, font=font, fill=color, anchor=anchor)
        return font.getlength(value)

    def write_block(self, x, top, height, width, ink, soft, align="m"):
        """Title over details, centred vertically in a band."""
        t, text = self.t, self.text
        y = top + (height - text.height(t)) / 2
        if text.title:
            self.write(text.title, (x, y + 0.85 * t), 1.3 * t, ink, align + "m", width)
            y += 1.7 * t
        self.write(text.details, (x, y + 0.62 * t), 0.9 * t, soft, align + "m", width)


def smooth_mask(size, paint):
    """An anti-aliased L mask: paint(draw, k) draws at k times the size. Large exports don't need it."""
    k = 2 if max(size) < 2600 else 1
    mask = Image.new("L", (size[0] * k, size[1] * k), 0)
    paint(ImageDraw.Draw(mask), k)
    return mask.resize(size, Image.Resampling.BOX) if k > 1 else mask


def rounded(size, radius):
    return smooth_mask(size, lambda d, k: d.rounded_rectangle((0, 0, size[0] * k - 1, size[1] * k - 1), radius * k, fill=255))


def ints(*values):
    return tuple(int(round(v)) for v in values)


def bottom_margin(s, t, text, plain, pad):
    """Room below the photo: a plain margin, or enough for the text."""
    return max(plain * s, text.height(t) + pad * s) if text else plain * s


# --- Postmark: town around the ring, date across the middle ---------------------------------------

def postmark_mask(p, r):
    """The round date stamp as an L mask, 2r wide plus a little air."""
    k = 2 if r < 260 else 1
    line = max(1.0, r * 0.05) * k
    side = int(round(2 * (r * k + line)))
    c, R = side / 2, r * k
    mask = Image.new("L", (side, side), 0)
    draw = ImageDraw.Draw(mask)
    located = bool(p.text.town)
    inner = 0.6 if located else 0.82
    for radius, width in ((R, line), (R * inner, line * 0.6)):
        draw.ellipse((c - radius, c - radius, c + radius, c + radius), outline=255, width=max(1, int(width)))
    if located:
        # A short bottom line leaves the town more of the ring.
        ends = p.text.area if p.text.area != p.text.town else ""
        ring_text(mask, p, ends.upper(), c, R * 0.8, R * 0.25, 105, True)
        ring_text(mask, p, p.text.town.upper(), c, R * 0.8, R * 0.32, 215 if ends else 330, False)
    if p.text.date:
        year, month, day = p.text.date
        for value, dy, size in ((f"{day} {MONTHS[month - 1]}", -0.15 if located else -0.2, 0.34 if located else 0.5),
                                (str(year), 0.22 if located else 0.3, 0.3 if located else 0.4)):
            draw.text((c, c + dy * R), value, font=p.load_font(max(6, int(size * R)), MARK), fill=255, anchor="mm")
    return mask.resize((side // k, side // k), Image.Resampling.BOX) if k > 1 else mask


def ring_text(mask, p, value, c, radius, size, most, below):
    """Write along a circle, letter by letter, over at most `most` degrees. below: along the bottom, still upright."""
    if not value:
        return
    size = max(5, int(size))
    while True:
        font = p.load_font(size, MARK)
        gap = 0.12 * size
        widths = [font.getlength(ch) + gap for ch in value]
        if size <= 5 or math.degrees(sum(widths) / radius) <= most:
            break
        size -= 1
    tile = int(size * 2.2)
    angle = -sum(widths) / radius / 2
    for ch, width in zip(value, widths):
        middle = angle + width / radius / 2
        angle += width / radius
        glyph = Image.new("L", (tile, tile), 0)
        ImageDraw.Draw(glyph).text((tile / 2, tile / 2 + 0.36 * size), ch, font=font, fill=255, anchor="ms")
        turn = math.degrees(middle) * (1 if below else -1)
        glyph = glyph.rotate(turn, Image.Resampling.BICUBIC)
        x = c + radius * math.sin(middle)
        y = c + radius * math.cos(middle) * (1 if below else -1)
        at = ints(x - tile / 2, y - tile / 2)
        box = (*at, at[0] + tile, at[1] + tile)
        mask.paste(ImageChops.lighter(mask.crop(box), glyph), at)


def postmark(p, cy, r):
    """A cancellation: the date stamp and its wavy lines, at the right end of the band. Returns its width."""
    ink = (66, 78, 112)
    line = max(1, int(round(r * 0.055)))
    cx = p.x + p.pw - r
    stamp = postmark_mask(p, r)
    p.image.paste(ink, ints(cx - stamp.width / 2, cy - stamp.height / 2), stamp)
    length = r * (1.7 if p.text.town else 2.6)
    wave = ints(length, 1.3 * r)

    def waves(d, k):
        for i in range(4):
            y0 = (0.2 + 0.3 * i) * r
            points = [(x * k, (y0 + 0.075 * r * math.sin(x / r * 5.2)) * k) for x in range(0, wave[0], max(1, int(r / 14)))]
            d.line(points, fill=255, width=max(1, int(line * k)), joint="curve")
    p.image.paste(ink, ints(cx - r - length - 0.05 * r, cy - 0.65 * r), smooth_mask(wave, waves))
    return 2 * r + length


# --- Postcard: cream card with a deckled edge, in three designs -----------------------------------
# caption: the white-border card, a printed caption and a postmark
# letters: "Greetings from" over block letters filled with the photo, after the linen cards
# map:     a caption beside a small map of the towns around, with the spot marked

INK, SOFT, RED = (52, 47, 42), (120, 111, 100), (178, 52, 40)


def postcard_design(text):
    if text.design == "letters" and (text.town or text.own_title and BLOCK in text.covered):
        return "letters"
    return "map" if text.design == "map" and len(text.dots) > 20 else "caption"


def letters_size(pw, s, text):
    """Height of the block letters: as wide as the photo, up to a limit."""
    return min(0.2 * s, 0.9 * pw / (max(3, len(text.town or text.own_title)) * 1.12))


def postcard_measure(pw, ph, t, text):
    s = min(pw, ph)
    m = 0.055 * s
    bottom = bottom_margin(s, t, text, 0.055, 0.06)
    design = postcard_design(text)
    if design == "letters":
        bottom = letters_size(pw, s, text) + max(2.6 * t, 0.085 * s) + 0.1 * s
    elif design == "map":
        bottom = max(bottom + 1.25 * t, 0.3 * s)
    elif text and text.date:
        bottom = max(bottom, (0.21 if text.town else 0.17) * s)
    return ints(pw + 2 * m, ph + m + bottom, m, m)


def postcard_paint(p):
    p.paste_photo()
    s, w, h = p.s, p.w, p.h

    def edge(d, k):
        depth = 0.0045 * s * k
        step = max(1.0, 0.006 * s) * k
        W, H = w * k, h * k

        def wobble(u, phase):
            u = u / (s * k)
            return depth * (1 + 0.55 * math.sin(u * 61 + phase) + 0.45 * math.sin(u * 143 + phase * 2.3))
        top = [(x * step, wobble(x * step, 0.4)) for x in range(int(W / step) + 1)]
        right = [(W - 1 - wobble(y * step, 1.9), y * step) for y in range(int(H / step) + 1)]
        bottom = [(W - x * step, H - 1 - wobble(x * step, 3.1)) for x in range(int(W / step) + 1)]
        left = [(wobble(y * step, 4.7), H - y * step) for y in range(int(H / step) + 1)]
        d.polygon(top + right + bottom + left, fill=255)
    p.mask = smooth_mask((w, h), edge)
    if not p.text:
        return
    top = p.y + p.ph
    band = h - top
    design = postcard_design(p.text)
    if design == "letters":
        return postcard_letters(p, top, band)
    if design == "map":
        return postcard_map(p, top, band)
    width = p.pw
    if p.text.date:
        r = min(0.08 * s, band * 0.4) if p.text.town else min(0.062 * s, band * 0.38)
        width -= postmark(p, top + band / 2, r) + 0.04 * s
    p.write_block(p.x, top, band, width, INK, SOFT, "l")


def postcard_letters(p, top, band):
    s, t, text = p.s, p.t, p.text
    word = (text.town or text.own_title).upper()
    tall = letters_size(p.pw, s, text)
    row = max(2.6 * t, 0.085 * s)
    y = top + 0.03 * s
    greeting = p.write("Greetings from", (p.x + 0.01 * s, y + row / 2), row * 0.62, RED, "lm", p.pw * 0.5, SCRIPT)
    # Beside the greeting: the title (or the wider area) and the camera details.
    side = [v for v in (text.own_title if text.town else "", "" if text.town == text.area else text.area) if v]
    room = p.pw - greeting - 0.06 * s
    if side and text.facts:
        p.write("  ·  ".join(side), (p.x + p.pw, y + row / 2 - 0.62 * t), 1.05 * t, INK, "rm", room)
        p.write(text.facts, (p.x + p.pw, y + row / 2 + 0.68 * t), 0.8 * t, SOFT, "rm", room)
    else:
        p.write("  ·  ".join(side) or text.facts, (p.x + p.pw, y + row / 2), t, INK, "rm", room)

    # Letters as large as the width allows, measured at a reference size.
    probe = p.load_font(200, BLOCK)
    left, up, right, down = probe.getbbox(word, anchor="ls")
    depth = 0.075 * tall
    size = max(6, int(200 * min(tall / -up, (p.pw - 2 * depth) / max(1, right - left))))
    font = p.load_font(size, BLOCK)
    left, up, right, down = font.getbbox(word, anchor="ls")
    stroke = max(1, int(round(0.028 * tall)))
    pad = stroke + int(depth) + 2
    mask = Image.new("L", (right - left + 2 * pad, down - up + 2 * pad), 0)
    outline = mask.copy()
    ImageDraw.Draw(mask).text((pad - left, pad - up), word, font=font, fill=255, anchor="ls")
    ImageDraw.Draw(outline).text((pad - left, pad - up), word, font=font, fill=255, anchor="ls", stroke_width=stroke)
    x0 = int(p.x + (p.pw - mask.width) / 2)
    y0 = int(y + row + 0.015 * s + (tall + up) / 2 - pad)
    steps = max(1, int(depth))
    for i in range(steps, 0, -1):                      # the letters' sides, drawn back to front
        p.image.paste(RED, (x0 + i, y0 + i), outline)
    p.image.paste((255, 253, 246), (x0, y0), outline)
    # The photo again, inside the letters: its middle band, a little livelier.
    high = min(p.ph, max(1, round(p.pw * mask.height / mask.width)))
    crop = p.photo.crop((0, int((p.ph - high) * 0.55), p.pw, int((p.ph - high) * 0.55) + high))
    fill = ImageEnhance.Color(crop.resize(mask.size, Image.Resampling.BILINEAR)).enhance(1.25)
    light = ImageStat.Stat(fill.convert("L")).mean[0]
    if light > 150:                                    # pale skies would leave the letters empty
        fill = ImageEnhance.Brightness(fill).enhance(150 / light)
    p.image.paste(fill, (x0, y0), mask)


def postcard_map(p, top, band):
    s, t, text = p.s, p.t, p.text
    side = int(min(0.24 * s, band - 0.05 * s))
    x, y = p.x + p.pw - side, int(top + (band - side) / 2)
    p.draw.rectangle((x, y, x + side - 1, y + side - 1), fill=(229, 236, 234))
    for own, color in ((False, (178, 188, 184)), (True, (74, 104, 98))):
        group = [d for d in text.dots if d[2] == own]
        group = group[::len(group) // 2500 + 1]
        size = max(0.0035, min(0.008, 0.3 / math.sqrt(len(group) + 1))) * side

        def towns(d, k):
            for dx, dy, _ in group:
                cx, cy = (dx + 1) / 2 * side * k, (dy + 1) / 2 * side * k
                d.ellipse((cx - size * k, cy - size * k, cx + size * k, cy + size * k), fill=255)
        p.image.paste(color, (x, y), smooth_mask((side, side), towns))

    def ring(d, k):
        for radius, fill in ((0.075, 255), (0.055, 0), (0.026, 255)):
            d.ellipse([(0.5 + sign * radius) * side * k for sign in (-1, -1, 1, 1)], fill=fill)
    p.image.paste(RED, (x, y), smooth_mask((side, side), ring))
    line = max(1, int(0.003 * s))
    p.draw.rectangle((x, y, x + side - 1, y + side - 1), outline=INK, width=line)
    width = p.pw - side - 0.05 * s
    block = text.height(t) + 1.25 * t
    y = top + (band - block) / 2
    p.write_block(p.x, y, text.height(t), width, INK, SOFT, "l")
    p.write(text.position, (p.x, y + block - 0.62 * t), 0.9 * t, RED, "lm", width)


# --- Instant: thin white sides, deep bottom to write on -----------------------------------------

def instant_lines(text):
    """(line, size in text sizes, handwritten) from top to bottom. Located prints are written on by hand."""
    if not text.town:
        return []
    day = text.day() if text.date else ""
    below = ", ".join(v for v in ((text.where if text.own_title else ""), day) if v)
    return [line for line in ((text.own_title or text.where, 2.3, not text.own_title or SCRIPT in text.covered), (below, 1.5, True), (text.facts, 0.8, False)) if line[0]]


def instant_measure(pw, ph, t, text):
    s = min(pw, ph)
    m = 0.065 * s
    lines = instant_lines(text)
    bottom = max(0.24 * s, sum(size for _, size, _ in lines) * 1.3 * t + 0.07 * s) if lines else bottom_margin(s, t, text, 0.24, 0.08)
    return ints(pw + 2 * m, ph + m + bottom, m, m)


def instant_paint(p):
    p.paste_photo()
    p.mask = rounded((p.w, p.h), 0.014 * p.s)
    line = max(1, int(p.s * 0.002))
    p.draw.rectangle((p.x - line, p.y - line, p.x + p.pw + line - 1, p.y + p.ph + line - 1), outline=(222, 220, 214), width=line)
    top = p.y + p.ph
    lines = instant_lines(p.text)
    if not lines:
        p.write_block(p.w / 2, top, p.h - top, p.pw * 0.94, (38, 40, 48), (128, 128, 130))
        return
    y = top + (p.h - top - sum(size for _, size, _ in lines) * 1.3 * p.t) / 2
    for value, size, by_hand in lines:
        row = size * 1.3 * p.t
        p.write(value, (p.w / 2, y + row / 2), size * p.t, (38, 48, 84) if size > 1 else (128, 128, 130), "mm", p.pw * 0.94, SCRIPT if by_hand else None)
        y += row


# --- Film: sprocket holes and amber edge lettering ----------------------------------------------

def film_strip(s, t, text):
    return 0.125 * s + (max(0, t - 0.02 * s) if text else 0)


def film_measure(pw, ph, t, text):
    s = min(pw, ph)
    strip, gap = film_strip(s, t, text), 0.035 * s
    return ints(pw + 2 * gap, ph + 2 * strip, gap, strip)


def film_paint(p):
    p.paste_photo(0.008 * p.s)
    s, strip = p.s, p.y
    hole_w, hole_h = 0.05 * s, 0.05 * s
    count = max(4, round(p.w / (0.1 * s)))
    pitch = p.w / count
    inner = strip - 0.018 * s - hole_h         # top of the holes, measured from the outer edge

    def holes(d, k):
        d.rectangle((0, 0, p.w * k, p.h * k), fill=255)
        for i in range(count):
            x = (i + 0.5) * pitch - hole_w / 2
            for y in (inner, p.h - inner - hole_h):
                d.rounded_rectangle([v * k for v in (x, y, x + hole_w, y + hole_h)], 0.011 * s * k, fill=0)
    p.mask = smooth_mask((p.w, p.h), holes)
    if p.text:
        amber, size = (240, 158, 62), min(p.t, inner * 0.8)
        number = p.write(p.text.number, (p.w - p.x - 0.02 * s, inner / 2), size, amber, "rm")
        p.write(p.text.title, (p.x + 0.02 * s, inner / 2), size, amber, "lm", p.pw - number - 0.1 * s)
        p.write(p.text.details, (p.x + 0.02 * s, p.h - inner / 2), size, amber, "lm", p.pw - 0.04 * s)


# --- Slide: square cardboard mount ----------------------------------------------------------------

def slide_measure(pw, ph, t, text):
    s = min(pw, ph)
    side = max(max(pw, ph) + 0.22 * s, ph + 2 * max(0.11 * s, (text.height(t) + 0.06 * s) if text else 0))
    return ints(side, side, (side - pw) / 2, (side - ph) / 2)


def slide_paint(p):
    s, rim = p.s, max(1, int(0.008 * p.s))
    p.draw.rounded_rectangle((p.x - rim, p.y - rim, p.x + p.pw + rim, p.y + p.ph + rim), 0.03 * s, fill=(205, 199, 186))
    p.paste_photo(0.024 * s)
    p.mask = rounded((p.w, p.h), 0.045 * s)
    if p.text:
        width = p.w - 0.16 * s
        p.write(p.text.title, (p.w / 2, p.y / 2), 1.3 * p.t, (158, 44, 36), "mm", width)
        p.write(p.text.details, (p.w / 2, p.h - p.y / 2), 0.95 * p.t, (92, 86, 78), "mm", width)


# --- Postage: perforated stamp --------------------------------------------------------------------

def postage_measure(pw, ph, t, text):
    s = min(pw, ph)
    m = 0.07 * s
    bottom = bottom_margin(s, t, text, 0.07, 0.085)
    if text.country:
        bottom = max(0.17 * s, (3.15 if text.facts else 2.1) * 1.25 * t + 0.075 * s)
    return ints(pw + 2 * m, ph + m + bottom, m, m)


def postage_paint(p):
    p.paste_photo()
    r = 0.0135 * p.s

    def perforate(d, k):
        d.rectangle((0, 0, p.w * k, p.h * k), fill=255)
        for length, across in ((p.w, False), (p.h, True)):
            n = max(4, round(length / (0.043 * p.s)))
            for i in range(n + 1):
                a = i * length / n
                for b in (0, p.h if not across else p.w):
                    x, y = (b, a) if across else (a, b)
                    d.ellipse([v * k for v in (x - r, y - r, x + r, y + r)], fill=0)
    p.mask = smooth_mask((p.w, p.h), perforate)
    top = p.y + p.ph
    if p.text.country:
        postage_located(p, top, p.h - top - 0.02 * p.s)
    else:
        p.write_block(p.w / 2, top, p.h - top - 0.02 * p.s, p.pw * 0.96, (44, 44, 52), (118, 116, 118))


def postage_located(p, top, band):
    """Country and value like any stamp, and a town cancellation across the corner."""
    s, t, text = p.s, p.t, p.text
    ink, soft = (44, 44, 52), (118, 116, 118)
    value = p.write(text.value, (p.x + p.pw, top + band / 2), min(3.4 * t, band * 0.62), ink, "rm", p.pw * 0.3, BLOCK)
    width = p.pw - value - 0.04 * s
    town = text.where.split(", ")
    if town[-1] == text.country and len(town) > 1:     # the country already has a line of its own
        town.pop()
    second = ", ".join(v for v in (text.own_title, *([] if town == [text.country] else town)) if v)
    lines = [(text.country.upper(), 1.45, ink), (second, 0.95, ink), (text.facts, 0.8, soft)]
    lines = [line for line in lines if line[0]]
    y = top + (band - sum(size for _, size, _ in lines) * 1.25 * t) / 2
    for line, size, color in lines:
        row = size * 1.25 * t
        p.write(line, (p.x, y + row / 2), size * t, color, "lm", width)
        y += row
    if text.town:
        r = 0.135 * s
        stamp = postmark_mask(p, r)
        x, y = ints(p.x + p.pw - 1.45 * r - stamp.width / 2 + 0.6 * r, p.y + 0.8 * r - stamp.height / 2)
        under = p.image.crop((x, y, min(p.w, x + stamp.width), y + stamp.height)).convert("L")
        dark = ImageStat.Stat(under).mean[0] < 120
        p.image.paste((236, 236, 240) if dark else (30, 32, 44), (x, y), stamp.point(lambda v: int(v * 0.8)))


# --- Gallery: thin black frame, white mat, label on the wall below ---------------------------------

def gallery_measure(pw, ph, t, text):
    s = min(pw, ph)
    m = 0.15 * s
    label = text.height(t) + 0.09 * s if text else 0
    return ints(pw + 2 * m, ph + 2 * m + label, m, m)


def gallery_paint(p):
    s = p.s
    bottom = 2 * p.y + p.ph
    frame, bevel = max(2, int(0.02 * s)), max(1, int(0.004 * s))
    p.draw.rectangle((0, 0, p.w, bottom - 1), fill=(24, 23, 22))
    p.draw.rectangle((frame, frame, p.w - frame - 1, bottom - frame - 1), fill=(250, 249, 246))
    p.draw.rectangle((p.x - bevel, p.y - bevel, p.x + p.pw + bevel - 1, p.y + p.ph + bevel - 1), fill=(214, 211, 204))
    p.paste_photo()
    if not p.text:
        return
    longest = max((p.load_font(max(6, int(size))).getlength(v) for v, size in ((p.text.title, 1.3 * p.t), (p.text.details, 0.9 * p.t)) if v), default=0)
    half, top = min(p.w, longest + 0.08 * s) / 2, bottom + 0.05 * s
    p.draw.rectangle(ints(p.w / 2 - half, top, p.w / 2 + half, p.h), fill=(255, 255, 255))
    p.write_block(p.w / 2, top, p.h - top, p.w - 0.06 * s, (34, 33, 32), (122, 120, 116))
    p.mask = Image.new("L", (p.w, p.h), 0)
    outline = ImageDraw.Draw(p.mask)
    outline.rectangle((0, 0, p.w, bottom - 1), fill=255)
    outline.rectangle(ints(p.w / 2 - half, top, p.w / 2 + half, p.h), fill=255)


# --- Album: black page, photo corners, light ink ----------------------------------------------------

def album_measure(pw, ph, t, text):
    s = min(pw, ph)
    m = 0.12 * s
    return ints(pw + 2 * m, ph + m + bottom_margin(s, t, text, 0.12, 0.13), m, m)


def album_paint(p):
    s, edge, c = p.s, int(0.02 * p.s), 0.085 * p.s
    left, top, right, bottom = p.x - edge, p.y - edge, p.x + p.pw + edge, p.y + p.ph + edge
    p.draw.rectangle((left, top, right - 1, bottom - 1), fill=(247, 245, 239))
    p.paste_photo()
    o = 0.008 * s
    corners = smooth_mask((p.w, p.h), lambda d, k: [
        d.polygon([(x * k, y * k), ((x + sx * c) * k, y * k), (x * k, (y + sy * c) * k)], fill=255)
        for x, y, sx, sy in ((left - o, top - o, 1, 1), (right + o, top - o, -1, 1), (left - o, bottom + o, 1, -1), (right + o, bottom + o, -1, -1))])
    p.image.paste((186, 164, 122), (0, 0), corners)
    p.write_block(p.w / 2, bottom, p.h - bottom, p.pw, (240, 236, 226), (168, 162, 150))


# name: (measure, paint, paper colour, file name suffix)
FORMATS = {
    "postcard": (postcard_measure, postcard_paint, (251, 247, 237), "_Postcard"),
    "instant": (instant_measure, instant_paint, (253, 252, 249), "_Instant"),
    "film": (film_measure, film_paint, (30, 23, 19), "_Film"),
    "slide": (slide_measure, slide_paint, (243, 239, 229), "_Slide"),
    "postage": (postage_measure, postage_paint, (254, 253, 250), "_Postage"),
    "gallery": (gallery_measure, gallery_paint, (255, 255, 255), "_Gallery"),
    "album": (album_measure, album_paint, (33, 31, 30), "_Album"),
}


def compose(photo, size, name, backdrop, text, percent, load_font):
    """Lay the photo out as a print, centred on a canvas of the given size.

    percent: text size as a percentage of the photo's short side. load_font(px, file=None) returns a font.
    Returns (image, shrunk), shrunk telling whether text had to be made smaller to fit.
    """
    measure, paint, color, _ = FORMATS[name]
    percent *= TEXT_SCALE
    width, height = size
    # Film runs sideways through a camera: an upright photo is a turned one, lettering included.
    turned = name == "film" and photo.height > photo.width
    if turned:
        photo = photo.transpose(Image.Transpose.ROTATE_90)
        width, height = height, width
    pw, ph = photo.size
    w, h, _, _ = measure(pw, ph, min(pw, ph) * percent / 100, text)
    scale = min(FILL * width / w, FILL * height / h)
    pw, ph = max(1, round(pw * scale)), max(1, round(ph * scale))
    photo = photo.resize((pw, ph), Image.Resampling.LANCZOS)
    t = min(pw, ph) * percent / 100
    if name == "film" and backdrop == "black":
        color = (64, 48, 37)         # or the film would vanish into it
    p = Print(photo, measure(pw, ph, t, text), t, text, load_font, color)
    paint(p)
    image, mask = p.image, p.mask or Image.new("L", p.image.size, 255)
    if turned:
        image, mask = image.transpose(Image.Transpose.ROTATE_270), mask.transpose(Image.Transpose.ROTATE_270)
        width, height = height, width

    canvas = Image.new("RGB", (width, height), BACKDROPS[backdrop])
    x, y = (width - image.width) // 2, (height - image.height) // 2
    # A soft shadow lifts white paper off a white backdrop. Blurred small: it has no detail to lose.
    k = max(1, max(width, height) // 500)
    shade = Image.new("L", (width // k + 1, height // k + 1), 0)
    drop = 0.008 * p.s
    shade.paste(mask.resize((max(1, image.width // k), max(1, image.height // k)), Image.Resampling.BOX), (x // k, int((y + drop) // k)))
    strength = 0.6 if backdrop == "black" else 0.3
    shade = shade.filter(ImageFilter.GaussianBlur(max(1.0, 0.014 * p.s / k))).point(lambda v: int(v * strength))
    canvas.paste((30, 26, 22), (0, 0), shade.resize((width, height), Image.Resampling.BILINEAR))
    canvas.paste(image, (x, y), mask)
    return canvas, p.shrunk
