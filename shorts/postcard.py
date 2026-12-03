"""Карточки фильмов для постов-подборок в Telegram: фирменный стиль KinoMir360 и защита от копирования.

Формат 4:5 (1080×1350) — в ленте Telegram он крупнее квадрата. Сверху — рейтинг и место в подборке,
снизу — название, год и жанр, актёры и плашка KinoMir360; по центру — едва заметный знак канала.
"""

from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .cards import ASSETS, _cover, _font, _gradient

W, H = 1080, 1350
ACCENT = (255, 184, 28)  # жёлто-оранжевый, как субтитры в роликах
INK = (14, 14, 18)
BRAND = "KinoMir360"


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, lines: int) -> list[str]:
    out: list[str] = []
    for word in text.split():
        if out and draw.textlength(f"{out[-1]} {word}", font=font) <= max_w:
            out[-1] += f" {word}"
        else:
            out.append(word)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1].rstrip(",.:;") + "…"
    return out


# Essential text stays in the central area of cropped Telegram album tiles.
SAFE_W = 640
SAFE_X = (W - SAFE_W) // 2


def _measure(draw, text, font, stroke=0):
    left, _, right, _ = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    return right - left


def _full_rows(draw, text, font, max_w, stroke=0, split_long=False):
    rows = []
    for word in text.split():
        if rows and _measure(draw, rows[-1] + " " + word, font, stroke) <= max_w:
            rows[-1] += " " + word
            continue
        if _measure(draw, word, font, stroke) > max_w:
            if not split_long:
                return None
            while _measure(draw, word, font, stroke) > max_w:
                cut = len(word) - 1
                while cut > 1 and _measure(draw, word[:cut], font, stroke) > max_w:
                    cut -= 1
                rows.append(word[:cut])
                word = word[cut:]
        if word:
            rows.append(word)
    return rows


def _fit_rows(draw, text, family, variation, max_size, min_size, max_w, max_rows, stroke=0):
    text = " ".join(str(text or "").split())
    for size in range(max_size, min_size - 1, -2):
        font = _font(family, size, variation)
        rows = _full_rows(draw, text, font, max_w, stroke)
        if rows is not None and len(rows) <= max_rows:
            return font, rows
    font = _font(family, min_size, variation)
    rows = _full_rows(draw, text, font, max_w, stroke, split_long=True) or []
    if len(rows) > max_rows:
        rows = rows[:max_rows]
        last = rows[-1]
        while last and _measure(draw, last + "…", font, stroke) > max_w:
            last = last[:-1]
        rows[-1] = last.rstrip() + "…"
    return font, rows


def _title_font(draw, title):
    return _fit_rows(draw, title, "Oswald.ttf", "Bold", 96, 24, SAFE_W - 16, 3, 2)


def _card_text(draw, title, meta, extra, episode):
    font, rows = _title_font(draw, title.upper())
    meta_font, meta_rows = _fit_rows(draw, meta, "Montserrat.ttf", "SemiBold", 34, 20, SAFE_W - 16, 2)
    extra_font, extra_rows = _fit_rows(draw, extra, "Montserrat.ttf", "Medium", 30, 18, SAFE_W - 16, 2)
    ep_font, ep_rows = _fit_rows(draw, str(episode or "").upper(), "Oswald.ttf", "Bold", 52, 24, SAFE_W - 16, 2, 2)
    blocks = [(ep_font, ep_rows, ACCENT, 2), (font, rows, "white", 2),
              (meta_font, meta_rows, ACCENT, 0), (extra_font, extra_rows, (235, 235, 235), 0)]
    height = sum(round(f.size * 1.24) * len(rr) for f, rr, _, _ in blocks) + 52
    return blocks, H - 155 - height


def make_post_card(img: Image.Image, title: str, place: int = 0, total: int = 0, rating: float | None = None,
                   rating_label: str = "", year: int | str | None = None, genres: list[str] | None = None,
                   actors: list[str] | None = None, pill: tuple[str, str] | None = None,
                   meta: str | None = None, extra: str | None = None, episode: str | None = None,
                   portrait: bool = False) -> Image.Image:
    """Карточка фильма для подборки; без данных (фильм не с Кинопоиска) — только название и знак канала.
    pill — своя плашка вместо рейтинга (например («🎂», «51»)); meta и extra — свои строки вместо
    «год · жанр» и «В ролях: …» (например «Роль: Нео»)."""
    if meta is None:
        meta = " · ".join(x for x in [str(year or ""), ", ".join((genres or [])[:2])] if x)
    if extra is None and actors:
        extra = "В ролях: " + ", ".join(actors[:3])
    probe = ImageDraw.Draw(Image.new("RGB", (W, H)))
    blocks, text_top = _card_text(probe, title, meta, extra, episode)
    if portrait:
        ph = max(420, text_top + 36)
        card = _cover(img.convert("RGB"), W, H, 0.3).filter(ImageFilter.GaussianBlur(40)).convert("RGBA")
        card.alpha_composite(Image.new("RGBA", (W, H), INK + (150,)))
        # портрет целиком по высоте (лицо не увеличиваем до подбородка под текстом), по бокам — размытый фон
        pw = min(W, max(round(img.width * ph / img.height), 780))
        photo = _cover(img.convert("RGB"), pw, ph, y_bias=0.1).convert("RGBA")
        mask = Image.new("L", (pw, ph), 255)
        mask.paste(Image.linear_gradient("L").resize((pw, 200)).point(lambda v: 255 - v), (0, ph - 200))
        if pw < W:  # мягкие края слева и справа
            ramp = Image.linear_gradient("L").transpose(Image.ROTATE_90).resize((90, ph))  # слева направо: 255→0
            edges = Image.new("L", (pw, ph), 255)
            edges.paste(ramp.transpose(Image.FLIP_LEFT_RIGHT) if ramp.getpixel((0, 0)) > 128 else ramp, (0, 0))
            edges.paste(ramp if ramp.getpixel((0, 0)) > 128 else ramp.transpose(Image.FLIP_LEFT_RIGHT), (pw - 90, 0))
            mask = ImageChops.darker(mask, edges)
        photo.putalpha(mask)
        card.alpha_composite(photo, ((W - pw) // 2, 0))
    else:
        card = _cover(img.convert("RGB"), W, H, y_bias=0.3).convert("RGBA")
    card.alpha_composite(_gradient(W, 300, 170, 0))
    card.alpha_composite(_gradient(W, 900, 0, 250, INK), (0, H - 900))
    draw = ImageDraw.Draw(card)

    # знак канала по центру — едва заметный, чтобы картинку не выдали за свою
    _center_mark(card, 150, 28, H // 2 - 120)

    # Keep badges and numbering inside the same safe region.
    if rating or pill:
        label, value = pill or ((rating_label or "★").upper(), f"{rating:.1f}")
        available = SAFE_W - (154 if place and total else 0)
        value_font = _font("Oswald.ttf", 52, "Bold")
        vw = _measure(draw, value, value_font) if value else 0
        label_font, label_rows = _fit_rows(draw, label, "Montserrat.ttf", "Bold", 28, 16,
                                           max(80, available - 48 - vw - (12 if value else 0)), 1)
        label = label_rows[0] if label_rows else ""
        lw = _measure(draw, label, label_font)
        width = 48 + lw + (12 + vw if value else 0)
        box = (SAFE_X, 68, SAFE_X + width, 148)
        draw.rounded_rectangle(box, radius=40, fill=ACCENT)
        draw.text((SAFE_X + 24, 108), label, font=label_font, fill=INK, anchor="lm")
        if value:
            draw.text((SAFE_X + 24 + lw + 12, 108), value, font=value_font, fill=INK, anchor="lm")
    if place and total:
        font, rr = _fit_rows(draw, f"{place}/{total}", "Oswald.ttf", "Bold", 52, 26, 142, 1, 2)
        draw.text((W - SAFE_X, 108), rr[0], font=font, fill="white", anchor="rm",
                  stroke_width=2, stroke_fill=INK)

    y = text_top
    for i, (font, rows, color, stroke) in enumerate(blocks):
        for row in rows:
            draw.text((W // 2, y), row, font=font, fill=color, anchor="mt",
                      stroke_width=stroke, stroke_fill=INK)
            y += round(font.size * 1.24)
        if i == 1:
            y += 14
            draw.rounded_rectangle((W // 2 - 60, y, W // 2 + 60, y + 7), radius=3, fill=ACCENT)
            y += 38

    _brand_pill(card, H - 118)
    return card.convert("RGB")


def _center_mark(card: Image.Image, size: int, angle: float, cy: int) -> None:
    """Едва заметная надпись KinoMir360 наискосок с центром в (середина, cy)."""
    font = _font("Oswald.ttf", size, "Bold")
    tw = round(ImageDraw.Draw(card).textlength(BRAND, font=font)) + 40
    mark = Image.new("RGBA", (tw, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((tw // 2, size), BRAND, font=font, fill=(255, 255, 255, 34), anchor="mm")
    mark = mark.rotate(angle, expand=True, resample=Image.BICUBIC)
    card.alpha_composite(mark, ((card.width - mark.width) // 2, cy - mark.height // 2))


def _brand_pill(card: Image.Image, y0: int, scale: float = 1.0) -> None:
    """Плашка канала с логотипом по центру по горизонтали."""
    draw = ImageDraw.Draw(card)
    W_ = card.width
    brand_font = _font("Montserrat.ttf", round(36 * scale), "Bold")
    bw = draw.textlength(BRAND, font=brand_font)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA")
    h = round(74 * scale)
    logo.thumbnail((round(56 * scale), round(56 * scale)))
    pill_w = 28 * scale + logo.width + 14 * scale + bw + 30 * scale
    x0 = (W_ - pill_w) // 2
    draw.rounded_rectangle((x0, y0, x0 + pill_w, y0 + h), radius=h // 2, fill=(0, 0, 0, 170), outline=ACCENT,
                           width=3)
    card.alpha_composite(logo, (int(x0 + 28 * scale), int(y0 + (h - logo.height) // 2)))
    draw.text((x0 + 28 * scale + logo.width + 14 * scale, y0 + h // 2), BRAND, font=brand_font, fill="white",
              anchor="lm")


def watermark(img: Image.Image, max_w: int = 1280) -> Image.Image:
    """Кадр для поста со знаками KinoMir360: плашка канала внизу и едва заметная надпись по центру."""
    frame = img.convert("RGB")
    if frame.width > max_w:
        frame = frame.resize((max_w, round(frame.height * max_w / frame.width)), Image.LANCZOS)
    card = frame.convert("RGBA")
    scale = max(0.5, card.width / W)
    band = round(200 * scale)
    card.alpha_composite(_gradient(card.width, band, 0, 150), (0, card.height - band))
    _center_mark(card, round(130 * scale), 20, card.height // 2)
    _brand_pill(card, card.height - round(100 * scale), scale)
    return card.convert("RGB")


def _backdrop(img: Image.Image, dim: float) -> Image.Image:
    """Фон 4:5 из картинки: размытый и затемнённый."""
    from PIL import ImageFilter
    bg = _cover(img.convert("RGB"), W, H).filter(ImageFilter.GaussianBlur(18))
    return Image.blend(bg, Image.new("RGB", (W, H), INK), dim).convert("RGBA")


def make_quote_card(img: Image.Image, quote: str, character: str, film: str) -> Image.Image:
    """«Цитата дня»: крупная цитата на затемнённом кадре, кто сказал и из какого фильма, знак канала."""
    card = _backdrop(img, 0.62)
    draw = ImageDraw.Draw(card)
    _center_mark(card, 150, 28, H // 2)
    draw.text((W // 2, 150), "ЦИТАТА ДНЯ", font=_font("Montserrat.ttf", 34, "Bold"), fill=ACCENT, anchor="mm")
    draw.text((W // 2, 300), "“", font=_font("PTSerif-Bold.ttf", 260), fill=ACCENT, anchor="mm")
    for size in range(78, 40, -4):
        font = _font("PTSerif-Bold.ttf", size)
        rows = _wrap(draw, quote, font, W - 160, 7)
        if "…" not in rows[-1] and len(rows) * size * 1.25 <= 620:
            break
    line_h = round(font.size * 1.25)
    y = 410 + max(0, (520 - line_h * len(rows)) // 2)
    for row in rows:
        draw.text((W // 2, y), row, font=font, fill="white", anchor="mt")
        y += line_h
    y += 30
    draw.rounded_rectangle((W // 2 - 70, y, W // 2 + 70, y + 8), radius=4, fill=ACCENT)
    y += 40
    if character:
        draw.text((W // 2, y), f"— {character}", font=_font("Montserrat.ttf", 38, "SemiBold"), fill="white", anchor="mt")
        y += 56
    film_font = _font("Montserrat.ttf", 34, "Medium")
    while draw.textlength(film, font=film_font) > W - 120 and len(film) > 10:
        film = film[:-2].rstrip() + "…"
    draw.text((W // 2, y), film, font=film_font, fill=ACCENT, anchor="mt")
    _brand_pill(card, H - 118)
    return card.convert("RGB")


def make_quiz_card(img: Image.Image) -> Image.Image:
    """«Угадай фильм по кадру»: кадр целиком по центру на размытом фоне, вопрос сверху, знак канала."""
    card = _backdrop(img, 0.55)
    frame = img.convert("RGB")
    frame = frame.resize((W - 80, round(frame.height * (W - 80) / frame.width)), Image.LANCZOS)
    if frame.height > 800:
        frame = _cover(frame, W - 80, 800)
    top = (H - frame.height) // 2 + 10
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((34, top - 6, W - 34, top + frame.height + 6), radius=18, fill=ACCENT)
    card.paste(frame, (40, top))
    _center_mark(card, 110, 20, top + frame.height // 2)
    draw = ImageDraw.Draw(card)
    title_font = _font("Oswald.ttf", 96, "Bold")
    draw.text((W // 2, top - 150), "УГАДАЙ ФИЛЬМ", font=title_font, fill="white", anchor="mm",
              stroke_width=2, stroke_fill=(0, 0, 0))
    draw.text((W // 2, top - 62), "ПО ОДНОМУ КАДРУ", font=_font("Montserrat.ttf", 38, "Bold"), fill=ACCENT,
              anchor="mm")
    draw.text((W // 2, top + frame.height + 70), "Ответ — в опросе под постом",
              font=_font("Montserrat.ttf", 36, "SemiBold"), fill="white", anchor="mm")
    _brand_pill(card, H - 118)
    return card.convert("RGB")


def make_promo_card(posters: list[Image.Image], tagline: str = "Новинки · подборки · факты · трейлеры",
                    link: str = "t.me/KinoMir360") -> Image.Image:
    """Рекламная картинка канала для взаимного пиара: логотип, название, 4 свежих постера, ссылка."""
    card = (_backdrop(posters[0], 0.7) if posters else Image.new("RGBA", (W, H), INK + (255,)))
    draw = ImageDraw.Draw(card)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA")
    logo.thumbnail((150, 150))
    card.alpha_composite(logo, ((W - logo.width) // 2, 36))
    y = 46 + logo.height
    draw.text((W // 2, y), BRAND.upper(), font=_font("Oswald.ttf", 96, "Bold"), fill="white", anchor="mt",
              stroke_width=2, stroke_fill=(0, 0, 0))
    y += 120
    draw.text((W // 2, y), tagline, font=_font("Montserrat.ttf", 34, "SemiBold"), fill=ACCENT, anchor="mt")
    # 2×2 постера в рамках цвета канала
    pw, ph, gap = 290, 390, 26
    x0, y0 = (W - 2 * pw - gap) // 2, y + 70
    for k, img in enumerate(posters[:4]):
        x, yy = x0 + (k % 2) * (pw + gap), y0 + (k // 2) * (ph + gap)
        draw.rounded_rectangle((x - 5, yy - 5, x + pw + 5, yy + ph + 5), radius=16, fill=ACCENT)
        card.paste(_cover(img.convert("RGB"), pw, ph, 0.3), (x, yy))
    rows = (min(len(posters), 4) + 1) // 2
    link_y = y0 + rows * (ph + gap) + 20
    draw = ImageDraw.Draw(card)
    font = _font("Montserrat.ttf", 44, "Bold")
    lw = draw.textlength(link, font=font)
    draw.rounded_rectangle(((W - lw) // 2 - 40, link_y - 10, (W + lw) // 2 + 40, link_y + 70), radius=40, fill=ACCENT)
    draw.text((W // 2, link_y + 30), link, font=font, fill=INK, anchor="mm")
    return card.convert("RGB")


def make_battle_card(left: Image.Image, right: Image.Image, left_title: str, right_title: str) -> Image.Image:
    """«Битва фильмов»: два постера рядом, круг VS между ними, названия, знак канала."""
    card = _backdrop(left, 0.7)
    draw = ImageDraw.Draw(card)
    draw.text((W // 2, 120), "БИТВА ФИЛЬМОВ", font=_font("Oswald.ttf", 104, "Bold"), fill="white", anchor="mm",
              stroke_width=2, stroke_fill=(0, 0, 0))
    draw.text((W // 2, 215), "Какой лучше? Голосуй в опросе", font=_font("Montserrat.ttf", 34, "SemiBold"),
              fill=ACCENT, anchor="mm")
    pw, ph, gap, top = 470, 700, 40, 290
    for k, (img, title) in enumerate(((left, left_title), (right, right_title))):
        x = (W - 2 * pw - gap) // 2 + k * (pw + gap)
        draw.rounded_rectangle((x - 5, top - 5, x + pw + 5, top + ph + 5), radius=18, fill=ACCENT)
        card.paste(_cover(img.convert("RGB"), pw, ph, 0.3), (x, top))
        font, rows = None, []
        for size in range(56, 30, -4):
            font = _font("Oswald.ttf", size, "Bold")
            rows = _wrap(draw, title.upper(), font, pw - 10, 2)
            if "…" not in rows[-1]:
                break
        y = top + ph + 30
        for row in rows:
            draw.text((x + pw // 2, y), row, font=font, fill="white", anchor="mt")
            y += round(font.size * 1.1)
    cx, cy, r = W // 2, top + ph // 2, 78
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ACCENT, outline=INK, width=6)
    draw.text((cx, cy), "VS", font=_font("Oswald.ttf", 80, "Bold"), fill=INK, anchor="mm")
    _brand_pill(card, H - 118)
    return card.convert("RGB")
