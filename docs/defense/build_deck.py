"""Сборка презентации защиты RubleGuard (10 слайдов строго по структуре шаблона).

Запуск из корня RubleGuard/:
    ./.venv/bin/python docs/defense/build_deck.py

Использует template-example.pptx как Keynote-совместимую базу (включая notesMaster),
подтягивает заметки спикера из SPEECH.md и палитру из frontend/tokens.css.
"""
import re
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
TEMPLATE = HERE / "template-example.pptx"
OUT = HERE / "RubleGuard-Defense.pptx"

# Палитра сайта (frontend/tokens.css)
BG = RGBColor(0xF3, 0xF7, 0xF5)
SURFACE = RGBColor(0xFF, 0xFF, 0xFF)
SUBTLE = RGBColor(0xEA, 0xF1, 0xED)
MINT = RGBColor(0xE5, 0xF2, 0xE8)
LINE = RGBColor(0xDC, 0xE6, 0xE0)
LINE_STRONG = RGBColor(0xC2, 0xD1, 0xC8)

INK = RGBColor(0x0C, 0x1A, 0x13)
MUTED = RGBColor(0x4B, 0x5D, 0x53)
HERO = RGBColor(0x08, 0x5D, 0x3D)
HERO_LINE = RGBColor(0x2E, 0x7D, 0x5E)
DARK = RGBColor(0x0A, 0x1B, 0x13)
ACCENT = RGBColor(0x0D, 0x73, 0x22)
SBER = RGBColor(0x21, 0xA0, 0x38)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
MINT_TEXT = RGBColor(0xD4, 0xEC, 0xDC)

AMBER_INK = RGBColor(0x8A, 0x4B, 0x06)

FONT = "Helvetica Neue"
SW = 13.333
SH = 7.5
TOTAL_SLIDES = 10

prs = Presentation(TEMPLATE)
# Удаляем исходные слайды шаблона, сохраняя совместимый notesMaster и layouts
for rId in [s.rId for s in list(prs.slides._sldIdLst)]:
    prs.part.drop_rel(rId)
    prs.slides._sldIdLst.remove(prs.slides._sldIdLst[0])

BLANK = next(l for l in prs.slide_layouts if l.name == "BLANK")


def rect(s, x, y, w, h, fill=None, line=None, line_w=1.0):
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is not None:
        r.fill.solid()
        r.fill.fore_color.rgb = fill
    else:
        r.fill.background()
    if line is not None:
        r.line.color.rgb = line
        r.line.width = Pt(line_w)
    else:
        r.line.fill.background()
    r.shadow.inherit = False
    return r


def hline(s, x, y, w, color=LINE_STRONG, thickness=0.014):
    return rect(s, x, y, w, thickness, fill=color)


def vline(s, x, y, h, color=LINE_STRONG, thickness=0.014):
    return rect(s, x, y, thickness, h, fill=color)


def text(s, x, y, w, h, paras, size=15, color=INK, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.18, gap=0):
    """paras: str или список (str | (str, dict)) с ключами size, color, bold, gap, align."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if isinstance(paras, str):
        paras = [paras]
    for i, item in enumerate(paras):
        txt, opts = (item, {}) if isinstance(item, str) else item
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = opts.get("align", align)
        p.line_spacing = spacing
        p.space_after = Pt(opts.get("gap", gap))
        run = p.add_run()
        run.text = txt
        f = run.font
        f.name = opts.get("font", FONT)
        f.size = Pt(opts.get("size", size))
        f.bold = opts.get("bold", bold)
        f.color.rgb = opts.get("color", color)
    return tb


def inline_runs(s, x, y, w, h, runs, anchor=MSO_ANCHOR.TOP, spacing=1.18, align=PP_ALIGN.LEFT):
    """Один абзац из нескольких разнородных фрагментов текста."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = spacing
    for txt, opts in runs:
        run = p.add_run()
        run.text = txt
        f = run.font
        f.name = opts.get("font", FONT)
        f.size = Pt(opts.get("size", 14))
        f.bold = opts.get("bold", False)
        f.color.rgb = opts.get("color", INK)
    return tb


def picture_exact(s, path, x, y, w, h, border_color=LINE_STRONG, border_w=1.0):
    """Вставляет изображение в заданный прямоугольник с сохранением пропорций (с подгонкой рамки)."""
    with Image.open(path) as im:
        pw, ph = im.size
    ratio = pw / ph
    box_ratio = w / h
    if abs(ratio - box_ratio) > 0.02:
        if ratio > box_ratio:
            h = w / ratio
        else:
            w = h * ratio
    pic = s.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    if border_color is not None:
        rect(s, x, y, w, h, fill=None, line=border_color, line_w=border_w)
    return pic, w, h


def slide(num, heading=None, subtitle=None, dark=False):
    s = prs.slides.add_slide(BLANK)
    rect(s, 0, 0, SW, SH, HERO if dark else BG)
    if dark:
        rect(s, 0, SH - 0.54, SW, 0.54, DARK)
        text(s, 0.75, SH - 0.54, 9.5, 0.54,
             "RubleGuard · Кейс Сбера №7 · Учебный прототип (все суммы виртуальные)",
             size=10, color=MINT_TEXT, anchor=MSO_ANCHOR.MIDDLE)
        text(s, 11.7, SH - 0.54, 0.88, 0.54, f"{num} / {TOTAL_SLIDES}",
             size=10, color=MINT_TEXT, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    else:
        if heading:
            text(s, 0.75, 0.46, 11.83, 0.54, heading, size=31, color=INK, bold=True, spacing=1.05)
        if subtitle:
            text(s, 0.75, 1.05, 11.83, 0.38, subtitle, size=14.5, color=MUTED, spacing=1.15)
        hline(s, 0.75, SH - 0.56, SW - 1.50, color=LINE_STRONG, thickness=0.012)
        text(s, 0.75, SH - 0.48, 9.8, 0.34,
             "RubleGuard · учебный прототип · все суммы виртуальные, без подключения к Банку России",
             size=9.5, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)
        text(s, 11.7, SH - 0.48, 0.88, 0.34, f"{num} / {TOTAL_SLIDES}",
             size=9.5, color=MUTED, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    return s


def set_cell_border(cell, color_hex="DCE6E0", width_pt=0.75, top=False, bottom=True, left=False, right=False):
    """Задаёт границы ячейки в строгом порядке OOXML CT_TableCellProperties: lnL, lnR, lnT, lnB до fill."""
    tcPr = cell._tc.get_or_add_tcPr()
    w_emu = str(int(width_pt * 12700))
    for side in ("lnL", "lnR", "lnT", "lnB"):
        existing = tcPr.find(qn(f"a:{side}"))
        if existing is not None:
            tcPr.remove(existing)
    for pos, (side, active) in enumerate((("lnL", left), ("lnR", right), ("lnT", top), ("lnB", bottom))):
        ln = OxmlElement(f"a:{side}")
        ln.set("w", w_emu)
        if active:
            sf = OxmlElement("a:solidFill")
            srgb = OxmlElement("a:srgbClr")
            srgb.set("val", color_hex)
            sf.append(srgb)
            ln.append(sf)
            dash = OxmlElement("a:prstDash")
            dash.set("val", "solid")
            ln.append(dash)
        else:
            ln.append(OxmlElement("a:noFill"))
        tcPr.insert(pos, ln)


# ==============================================================================
# СЛАЙД 1 — ТИТУЛ
# ==============================================================================
s = slide(1, dark=True)
s.shapes.add_picture(str(ASSETS / "brand-emblem.png"), Inches(0.75), Inches(0.55), Inches(0.48), Inches(0.48))
text(s, 1.34, 0.57, 4.0, 0.44, "RubleGuard", size=18, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)

text(s, 0.75, 1.50, 5.55, 0.92, "RubleGuard", size=58, color=WHITE, bold=True, spacing=1.0)
text(s, 0.75, 2.54, 5.35, 1.65,
     "Помощник, который проверяет правила оплаты до того, как вы отправите деньги",
     size=21.5, color=MINT_TEXT, spacing=1.22)

hline(s, 0.75, 4.42, 5.15, color=HERO_LINE, thickness=0.015)

text(s, 0.75, 4.66, 5.45, 1.85, [
    ("Кейс Сбера №7 · Программируемый цифровой рубль", {"size": 14, "bold": True, "color": WHITE, "gap": 10}),
    ("Команда «Летающая зелёная маска и кодеры вокруг»", {"size": 14.5, "color": MINT_TEXT, "gap": 6}),
    ("rubleguard.ru   ·   github.com/Vyacheslav08G/RubleGuard", {"size": 13, "color": WHITE}),
], spacing=1.18)

# Скриншот чистого зелёного hero-экрана (2880x1088 = 2.647:1 -> 6.08 x 2.30 in)
picture_exact(s, ASSETS / "site-hero-cover.png", 6.50, 1.72, 6.08, 2.30, border_color=HERO_LINE, border_w=1.2)
text(s, 6.50, 4.24, 6.08, 0.70,
     "На экране — главная страница сервиса: сразу находит скрытую ловушку в условиях сделки и предлагает рабочее правило",
     size=12.5, color=MINT_TEXT, spacing=1.25)


# ==============================================================================
# СЛАЙД 2 — ЦЕЛЕВАЯ АУДИТОРИЯ ПРОЕКТА
# ==============================================================================
s = slide(2,
          "Целевая аудитория проекта",
          "Для кого мы создаём ценность — кто переводит деньги незнакомцу и боится их потерять")

# Левая контрастная панель: живая ситуация без вложенных карточек
rect(s, 0.75, 1.66, 4.85, 5.00, fill=HERO)
text(s, 1.12, 1.98, 4.10, 0.30, "Пример из жизни", size=12.5, color=MINT_TEXT, bold=True)
text(s, 1.12, 2.34, 4.10, 0.85, "45 000 ₽", size=52, color=WHITE, bold=True, spacing=1.0)
text(s, 1.12, 3.24, 4.10, 0.56, "Покупка ноутбука с рук с доставкой в другой город", size=16.5, color=WHITE, bold=True)
hline(s, 1.12, 3.88, 4.10, color=HERO_LINE, thickness=0.014)
text(s, 1.12, 4.08, 4.10, 2.35, [
    ("Покупатель", {"size": 14, "bold": True, "color": WHITE, "gap": 2}),
    ("боится перевести предоплату и не получить товар.", {"size": 13.5, "color": MINT_TEXT, "gap": 10}),
    ("Продавец", {"size": 14, "bold": True, "color": WHITE, "gap": 2}),
    ("боится отправить посылку без гарантии оплаты.", {"size": 13.5, "color": MINT_TEXT, "gap": 10}),
    ("Обычный перевод не умеет держать деньги под условием.", {"size": 13.5, "bold": True, "color": WHITE}),
])

# Правая зона: чистая типографическая структура на холсте #F3F7F5
rx = 6.08
rw = 6.50
text(s, rx, 1.66, rw, 0.96, [
    ("1. Покупатели и продавцы с рук (главный сегмент)", {"size": 16, "bold": True, "color": INK, "gap": 4}),
    ("Авито, Юла, Telegram-каналы · сделки от 10 000 ₽ с пересылкой между городами.", {"size": 13.5, "color": MUTED}),
])
hline(s, rx, 2.70, rw)

text(s, rx, 2.86, rw, 0.92, [
    ("2. Фрилансеры и малый бизнес", {"size": 16, "bold": True, "color": INK, "gap": 4}),
    ("Заказ услуг, дизайна, ремонта и поэтапных работ с предоплатой.", {"size": 13.5, "color": MUTED}),
])
hline(s, rx, 3.86, rw)

text(s, rx, 4.04, rw, 0.32, "Главные задачи аудитории", size=15, color=ACCENT, bold=True)
text(s, rx, 4.40, rw, 1.18, [
    "• Не платить незнакомому человеку вслепую и не ждать возврат неделями.",
    "• За 2 минуты превратить договорённость словами в понятное правило.",
    "• Заранее видеть оба исхода: когда платят продавцу и когда возвращают деньги.",
], size=13.5, color=INK, gap=5)
hline(s, rx, 5.72, rw)

inline_runs(s, rx, 5.88, rw, 0.72, [
    ("Проверка спроса: ", {"size": 13.5, "bold": True, "color": ACCENT}),
    ("подготовлены анкета и 4 сценария испытаний с людьми (research/PROTOCOL.md), сбор полевых ответов в работе.",
     {"size": 13.5, "color": MUTED}),
])


# ==============================================================================
# СЛАЙД 3 — АНАЛОГИ И КОНКУРЕНТЫ
# ==============================================================================
s = slide(3,
          "Аналоги и конкуренты",
          "Достоинства и недостатки 6 категорий решений и киллер-фича RubleGuard")

headers = ["Решение", "Достоинство", "Недостаток", "Обычными\nсловами", "Проверка\nдо оплаты"]
rows_data = [
    ["Авито Доставка / Озон / Юла", "Удобно внутри площадки", "Только доставка и свой сайт", "нет", "нет"],
    ["Сбер «Безопасная сделка» / ЮKassa", "Надёжные расчёты", "Жёсткие шаблоны, не для всех", "нет", "нет"],
    ["Банковский эскроу и аккредитив", "Юридическая защита", "Дорого и долго для малых сумм", "нет", "ручная"],
    ["Наложенный платёж / «гарант»", "Понятно для чатов", "Нет проверки сложных условий", "да", "нет"],
    ["Смарт-контракты (Ethereum / Remix)", "Гибкие правила в коде", "Нужен программист и аудит", "нет", "вручную"],
    ["ChatGPT / GigaChat («договор»)", "Быстрый текст за секунду", "Не видит логических ловушек", "да", "нет"],
    ["RubleGuard", "Понятно и безопасно", "Учебный статус прототипа", "да", "да (авто)"],
]
col_w = [3.45, 2.35, 3.08, 1.45, 1.50]
t_shape = s.shapes.add_table(len(rows_data) + 1, 5, Inches(0.75), Inches(1.62), Inches(sum(col_w)), Inches(4.40))
tbl = t_shape.table
for idx, cw in enumerate(col_w):
    tbl.columns[idx].width = Inches(cw)

tbl.rows[0].height = Inches(0.56)
for c_idx, h_txt in enumerate(headers):
    cell = tbl.cell(0, c_idx)
    set_cell_border(cell, "C2D1C8", width_pt=1.2, bottom=True)
    cell.fill.solid()
    cell.fill.fore_color.rgb = SUBTLE
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = cell.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT if c_idx < 3 else PP_ALIGN.CENTER
    run = p.add_run()
    run.text = h_txt
    run.font.name, run.font.size, run.font.bold, run.font.color.rgb = FONT, Pt(11.5), True, MUTED

for r_idx, row in enumerate(rows_data, start=1):
    is_last = r_idx == len(rows_data)
    tbl.rows[r_idx].height = Inches(0.54 if not is_last else 0.60)
    for c_idx, val in enumerate(row):
        cell = tbl.cell(r_idx, c_idx)
        set_cell_border(cell, "0D7322" if is_last else "DCE6E0", width_pt=1.4 if is_last else 0.75, top=is_last, bottom=True)
        cell.fill.solid()
        cell.fill.fore_color.rgb = MINT if is_last else SURFACE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if c_idx < 3 else PP_ALIGN.CENTER
        run = p.add_run()
        run.text = val
        run.font.name = FONT
        run.font.size = Pt(13 if is_last or c_idx == 0 else 12)
        if is_last:
            run.font.bold = True
            run.font.color.rgb = ACCENT
        elif c_idx == 0:
            run.font.bold = True
            run.font.color.rgb = INK
        elif c_idx >= 3 and val.startswith("да"):
            run.font.bold = True
            run.font.color.rgb = SBER
        elif c_idx >= 3 and val == "нет":
            run.font.color.rgb = MUTED
        elif c_idx >= 3:
            run.font.color.rgb = AMBER_INK
        else:
            run.font.color.rgb = INK if c_idx == 1 else MUTED

inline_runs(s, 0.75, 6.24, 11.83, 0.45, [
    ("Киллер-фича: ", {"size": 14.5, "bold": True, "color": ACCENT}),
    ("описание обычными словами + автоматическая проверка до перевода, что деньги гарантированно дойдут или вернутся.",
     {"size": 14.5, "color": INK}),
])


# ==============================================================================
# СЛАЙД 4 — УТП ПРОДУКТА
# ==============================================================================
s = slide(4,
          "УТП продукта",
          "Чат-бот пишет красивый договор. RubleGuard находит ловушку до оплаты и гарантирует выход для денег")

# Полоса живого примера
rect(s, 0.75, 1.62, 11.83, 0.80, fill=SUBTLE)
inline_runs(s, 1.05, 1.62, 11.23, 0.80, [
    ("Пример с подвохом: ", {"size": 14.5, "bold": True, "color": AMBER_INK}),
    ("«Продавец отгрузит товар только после оплаты. Покупатель оплатит только после получения товара».",
     {"size": 15, "bold": True, "color": INK}),
], anchor=MSO_ANCHOR.MIDDLE)

# Двухколоночный разбор через тонкую вертикальную линию (без карточек)
text(s, 0.75, 2.74, 5.45, 0.40, "Обычный ИИ-чат (ChatGPT / GigaChat)", size=19, color=AMBER_INK, bold=True)
text(s, 0.75, 3.24, 5.45, 1.95, [
    "• Вежливо переписывает оба условия в текст договора.",
    "• Не замечает, что стороны попали в замкнутый круг.",
    "• Никто не может сделать первый шаг — при споре деньги зависнут.",
], size=14.5, color=MUTED, gap=10)

vline(s, 6.66, 2.72, 2.55, color=LINE_STRONG)

text(s, 7.12, 2.74, 5.46, 0.40, "RubleGuard", size=19, color=ACCENT, bold=True)
text(s, 7.12, 3.24, 5.46, 1.95, [
    "• Сразу останавливает сделку до оплаты и объясняет конфликт простым языком.",
    "• Предлагает рабочую схему: условная заморозка суммы до приёмки.",
    "• Гарантирует два исхода: выплата после получения или автовозврат через 7 дней.",
], size=14.5, color=INK, gap=10)

hline(s, 0.75, 5.56, 11.83, color=LINE_STRONG)

# 3 преимущества, привязанных к боли ЦА, в одну чистую строку
benefits = [
    ("2 минуты", "от договорённости словами до проверенного правила"),
    ("Без кода и юриста", "понятное объяснение без технических терминов"),
    ("Никаких тупиков", "всегда достижима либо выплата, либо возврат"),
]
bw = 3.65
for idx, (bh, bd) in enumerate(benefits):
    bx = 0.75 + idx * 4.09
    text(s, bx, 5.74, bw, 0.36, bh, size=17, color=ACCENT, bold=True)
    text(s, bx, 6.12, bw, 0.56, bd, size=13, color=MUTED)
    if idx < 2:
        vline(s, bx + bw + 0.22, 5.78, 0.85, color=LINE_STRONG)


# ==============================================================================
# СЛАЙД 5 — ПОЛЬЗА ОТ ИСПОЛЬЗОВАНИЯ ИИ
# ==============================================================================
s = slide(5,
          "Польза от использования ИИ",
          "Обоснованность языковой модели и измеримый результат связки с проверкой правил")

# 3 крупные цифры прямо на холсте с тонкими верхними линиями
ai_stats = [
    ("50 / 50", "верных вердиктов на корпусе", "30 корректных сделок и 20 с подвохами; 300/300 проверок правил"),
    ("20 / 20", "ловушек остановлены", "круговые условия, противоречия и сделки без возврата денег"),
    ("10 / 10", "черновиков исправлены", "преднамеренно повреждённых условий восстановлены в локальном тесте"),
]
for idx, (val, lbl, sub) in enumerate(ai_stats):
    x = 0.75 + idx * 4.09
    hline(s, x, 1.72, 3.65, color=ACCENT, thickness=0.028)
    text(s, x, 1.88, 3.65, 0.76, val, size=44, color=ACCENT, bold=True, spacing=1.0)
    text(s, x, 2.68, 3.65, 0.34, lbl, size=15.5, color=INK, bold=True)
    text(s, x, 3.04, 3.65, 0.58, sub, size=12.5, color=MUTED)

# Нижнее разделение: вклад ИИ и границы модели
rect(s, 0.75, 3.92, 5.72, 2.72, fill=SURFACE, line=LINE, line_w=1.0)
text(s, 1.05, 4.18, 5.12, 0.36, "Зачем здесь ИИ (GigaChat + ревизор)", size=17, color=INK, bold=True)
text(s, 1.05, 4.64, 5.12, 1.78, [
    "• Снимает порог входа: понимает обычное описание сделки и голос.",
    "• Выявляет пропуски (забытый срок или кто подтверждает получение) и уточняет их в диалоге.",
    "• Второй независимый ИИ-ревизор ищет скрытые смысловые дыры и предлагает правку.",
], size=13.5, color=INK, gap=8)

rect(s, 6.86, 3.92, 5.72, 2.72, fill=MINT, line=LINE_STRONG, line_w=1.0)
text(s, 7.16, 4.18, 5.12, 0.36, "Почему не отдаём решение нейросети", size=17, color=ACCENT, bold=True)
text(s, 7.16, 4.64, 5.12, 1.78, [
    "• Финальный вердикт «безопасно или нет» выносит не ИИ, а строгий перебор исходов на Python.",
    "• Если модель ошибётся или сервис ИИ недоступен, деньги не уйдут по битым правилам.",
    "• Учёт токенов RG_USAGE_LOG и методика TOKENOMICS.md готовы; до финала — живой A/B на квоте и цена в ₽.",
], size=13.5, color=INK, gap=8)


# ==============================================================================
# СЛАЙД 6 — ДЕМОНСТРАЦИЯ РАБОТАЮЩЕГО РЕШЕНИЯ
# ==============================================================================
s = slide(6,
          "Демонстрация работающего решения",
          "Ключевой сценарий на rubleguard.ru в реальном времени — покупка ноутбука за 45 000 ₽")

# Чистый полноразмерный скриншот 1.6:1 (7.20 x 4.50 in) без рамки браузера и без пустых полей
picture_exact(s, ASSETS / "site-hero-demo.png", 0.75, 1.72, 7.20, 4.50, border_color=LINE_STRONG, border_w=1.0)
text(s, 0.75, 6.32, 7.20, 0.32,
     "Экран rubleguard.ru: сравнение «С ловушкой / После проверки» и быстрый ввод сделки",
     size=11.5, color=MUTED)

demo_steps = [
    ("1. Ввод своими словами", "«Ноутбук с рук за 45 000 ₽, оплата после получения, возврат через 7 дней»."),
    ("2. Проверка и заморозка", "Помощник уточняет детали; система подтверждает безопасность. Запускаем виртуальный резерв."),
    ("3. Два честных финала", "Подтвердили получение → выплата продавцу. Прошло 7 дней или открыт спор → возврат покупателю."),
    ("4. Защита от хитрости", "Продавец не может подтвердить вместо покупателя; повторное нажатие не платит дважды."),
]
sx = 8.32
sw = 4.26
for idx, (st_h, st_d) in enumerate(demo_steps):
    y = 1.72 + idx * 1.24
    text(s, sx, y, sw, 0.32, st_h, size=15, color=ACCENT, bold=True)
    text(s, sx, y + 0.34, sw, 0.76, st_d, size=12.5, color=INK)
    if idx < 3:
        hline(s, sx, y + 1.14, sw, color=LINE)


# ==============================================================================
# СЛАЙД 7 — АРХИТЕКТУРА РЕШЕНИЯ И ТЕХНОЛОГИЧЕСКИЙ СТЕК
# ==============================================================================
s = slide(7,
          "Архитектура решения и технологический стек",
          "Сквозной путь сделки и почему каждый компонент выбран именно так")

# Верхняя цепочка из 5 узлов (выделено только ядро строгой проверки)
nodes = [
    ("Веб-интерфейс", "HTML / CSS / JS\n+ голос Vosk", False),
    ("API-сервер", "Python 3.12\nHTTP + права", False),
    ("ИИ-агент", "GigaChat\nдиалог + ревизор", False),
    ("Ядро проверки", "перебор исходов\nрасчёт в копейках", True),
    ("Хранение и фон", "PostgreSQL 16\nфоновая служба", False),
]
nw, ng = 2.13, 0.295
for idx, (nh, nd, hi) in enumerate(nodes):
    x = 0.75 + idx * (nw + ng)
    rect(s, x, 1.62, nw, 1.12, fill=HERO if hi else SURFACE, line=None if hi else LINE_STRONG, line_w=1.0)
    text(s, x + 0.14, 1.74, nw - 0.28, 0.32, nh, size=13.5, color=WHITE if hi else INK, bold=True, align=PP_ALIGN.CENTER)
    text(s, x + 0.14, 2.08, nw - 0.28, 0.56, nd, size=11.5, color=MINT_TEXT if hi else MUTED, align=PP_ALIGN.CENTER, spacing=1.15)
    if idx < 4:
        text(s, x + nw, 1.62, ng, 1.12, "→", size=17, color=ACCENT, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

# Нижняя зона: слева чистый скрин «Лаборатории» (5.76 x 3.60 in = 1.6:1), справа обоснование стека
picture_exact(s, ASSETS / "site-lab-crop.png", 0.75, 3.00, 5.76, 3.60, border_color=LINE_STRONG, border_w=1.0)

rx = 6.85
rw = 5.73
stack_items = [
    ("Python 3.12 и строгая проверка", "Суммы хранятся в копейках, все переходы проверяются математически — ошибка ИИ не сломает баланс."),
    ("PostgreSQL 16 и фоновая служба", "Состояние сделки и журнал операций сохраняются после перезагрузки; просрочка сработает при закрытой вкладке."),
    ("GigaChat только на сервере", "Ключи модели и база изолированы от браузера; предусмотрен резервный локальный режим без сети."),
    ("Надёжность и запуск", "625 локальных автотестов (42 файла, в т.ч. 11/11 слепых ТЗ; +131 для БД и ИИ), Docker Compose + Caddy."),
]
for idx, (sh, sd) in enumerate(stack_items):
    y = 3.00 + idx * 0.92
    text(s, rx, y, rw, 0.28, sh, size=14, color=ACCENT, bold=True)
    text(s, rx, y + 0.30, rw, 0.52, sd, size=12, color=INK, spacing=1.15)
    if idx < 3:
        hline(s, rx, y + 0.85, rw, color=LINE)


# ==============================================================================
# СЛАЙД 8 — СТРУКТУРА КОМАНДЫ ПРОЕКТА
# ==============================================================================
s = slide(8,
          "Структура команды проекта",
          "Команда «Летающая зелёная маска и кодеры вокруг» — роли, ответственность и вклад")

team_rows = [
    ("Тимлид и ИИ-архитектор", "@Vyacheslav08G", "Схема работы ИИ, интеграция, релизы и развёртывание", "Общий сценарий и защита"),
    ("UI/UX-дизайнер", "@grmasutin-jpg", "Интерфейс сайта и «Лаборатории», понятные формулировки", "Экран ввода и объяснение отказа"),
    ("ИИ-инженер", "@idntc4r3", "Диалог с GigaChat, второй ИИ-ревизор, замеры качества", "Работа помощника и разбор ошибок"),
    ("Разработчик сервера", "@Trickboy67", "Правила сделок, строгая проверка, БД и фоновая служба", "Симуляция выплаты, возврата и журнал"),
    ("Тестировщик (QA)", "@vanyakuku", "625 автотестов (42 файла, 11/11 слепых ТЗ), корпус 50 сделок, протокол испытаний", "Сводка проверок и отчёты"),
]
t_cols = [2.85, 2.05, 4.28, 2.65]
t_shape = s.shapes.add_table(len(team_rows) + 1, 4, Inches(0.75), Inches(1.68), Inches(sum(t_cols)), Inches(4.15))
tt = t_shape.table
for i, w in enumerate(t_cols):
    tt.columns[i].width = Inches(w)

tt.rows[0].height = Inches(0.52)
for c_idx, h_txt in enumerate(["Роль", "Участник GitHub", "Зона ответственности", "Показывает на защите"]):
    cell = tt.cell(0, c_idx)
    set_cell_border(cell, "C2D1C8", width_pt=1.2, bottom=True)
    cell.fill.solid()
    cell.fill.fore_color.rgb = SUBTLE
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = cell.text_frame.paragraphs[0]
    run = p.add_run()
    run.text = h_txt
    run.font.name, run.font.size, run.font.bold, run.font.color.rgb = FONT, Pt(11.5), True, MUTED

for r_idx, row in enumerate(team_rows, start=1):
    tt.rows[r_idx].height = Inches(0.72)
    for c_idx, val in enumerate(row):
        cell = tt.cell(r_idx, c_idx)
        set_cell_border(cell, "DCE6E0", width_pt=0.75, bottom=True)
        cell.fill.solid()
        cell.fill.fore_color.rgb = SURFACE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        run = p.add_run()
        run.text = val
        run.font.name = FONT
        run.font.size = Pt(13 if c_idx in (0, 2) else 12.5)
        if c_idx == 0:
            run.font.bold = True
            run.font.color.rgb = INK
        elif c_idx == 1:
            run.font.bold = True
            run.font.color.rgb = ACCENT
        elif c_idx == 3:
            run.font.color.rgb = MUTED
        else:
            run.font.color.rgb = INK

inline_runs(s, 0.75, 6.12, 11.83, 0.56, [
    ("Процесс и вклад: ", {"size": 13.5, "bold": True, "color": ACCENT}),
    ("работа через ветки, Issues и pull request (с поддержкой ИИ-ассистентов); до финала все личные задачи и PR оформляем в GitHub.",
     {"size": 13.5, "color": INK}),
])


# ==============================================================================
# СЛАЙД 9 — РЕПОЗИТОРИЙ
# ==============================================================================
s = slide(9,
          "Репозиторий",
          "Организация командной разработки в GitHub, бэклог и ближайшие шаги до финала")

# Строка процесса без коробок
inline_runs(s, 0.75, 1.64, 7.60, 0.42, [
    ("Процесс:  ", {"size": 13.5, "bold": True, "color": ACCENT}),
    ("Backlog  →  Ready  →  In Progress  →  Review (PR + CI)  →  Done", {"size": 13.5, "bold": True, "color": INK}),
])
text(s, 8.50, 1.64, 4.08, 0.42, "github.com/Vyacheslav08G/RubleGuard",
     size=13.5, color=ACCENT, bold=True, align=PP_ALIGN.RIGHT)
hline(s, 0.75, 2.16, 11.83, color=LINE_STRONG)

# Левая колонка: что уже в репозитории
text(s, 0.75, 2.40, 5.55, 0.38, "Что уже выстроено в репозитории", size=18, color=INK, bold=True)
text(s, 0.75, 2.90, 5.55, 3.60, [
    ("12 задач в GitHub Issues (RG-01..RG-12)", {"size": 14.5, "bold": True, "color": ACCENT, "gap": 2}),
    ("У каждой задачи есть приоритет P0/P1, владелец и критерии приёмки.", {"size": 13, "color": MUTED, "gap": 12}),
    ("Автопроверки при изменениях (CI)", {"size": 14.5, "bold": True, "color": ACCENT, "gap": 2}),
    ("Проверка синтаксиса Python/JS, 625 локальных тестов (42 файла, 11/11 слепых ТЗ) и браузерный QA.", {"size": 13, "color": MUTED, "gap": 12}),
    ("Связь «требование → тест → код»", {"size": 14.5, "bold": True, "color": ACCENT, "gap": 2}),
    ("Трассировка зафиксирована в specs/ACCEPTANCE.md, протокол испытаний — в research/.", {"size": 13, "color": MUTED}),
])

vline(s, 6.66, 2.42, 4.15, color=LINE_STRONG)

# Правая колонка: план до финала
text(s, 7.05, 2.40, 5.53, 0.38, "План до финальной защиты", size=18, color=ACCENT, bold=True)
text(s, 7.05, 2.90, 5.53, 3.60, [
    ("1. Опрос и 2 раунда тестов с людьми", {"size": 14.5, "bold": True, "color": INK, "gap": 2}),
    ("Заполнить research/interviews.csv (цель 10–15) и сценарии U1–U4 в usability.csv.", {"size": 13, "color": MUTED, "gap": 12}),
    ("2. Живой A/B с GigaChat и замер цены в ₽", {"size": 14.5, "bold": True, "color": INK, "gap": 2}),
    ("Прогон на квоте с RG_USAGE_LOG и расчёт стоимости через scripts/usage_report.py.", {"size": 13, "color": MUTED, "gap": 12}),
    ("3. Финализация защиты", {"size": 14.5, "bold": True, "color": INK, "gap": 2}),
    ("Объединить ветку релизов в main и подготовить резервное демо-видео.", {"size": 13, "color": MUTED}),
])


# ==============================================================================
# СЛАЙД 10 — СПАСИБО ЗА ВНИМАНИЕ!
# ==============================================================================
s = slide(10, dark=True)
s.shapes.add_picture(str(ASSETS / "brand-emblem.png"), Inches(0.75), Inches(1.10), Inches(0.60), Inches(0.60))
text(s, 1.48, 1.14, 5.0, 0.52, "RubleGuard", size=24, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)

text(s, 0.75, 2.02, 7.80, 0.85, "Спасибо за внимание!", size=44, color=WHITE, bold=True, spacing=1.05)
text(s, 0.75, 3.04, 7.40, 1.15,
     "Готовы прямо сейчас показать работу сервиса на живом сайте или проверить вашу сделку с подвохом.",
     size=18.5, color=MINT_TEXT, spacing=1.24)

hline(s, 0.75, 4.52, 7.20, color=HERO_LINE, thickness=0.015)

text(s, 0.75, 4.76, 7.40, 1.55, [
    ("https://rubleguard.ru/", {"size": 17, "bold": True, "color": WHITE, "gap": 8}),
    ("github.com/Vyacheslav08G/RubleGuard", {"size": 15, "color": MINT_TEXT, "gap": 10}),
    ("Учебный прототип · реальные деньги и банковские карты не используются.", {"size": 12.5, "color": MINT_TEXT}),
])

rect(s, 8.95, 1.48, 3.63, 4.56, fill=SURFACE)
s.shapes.add_picture(str(ASSETS / "qr-rubleguard.png"), Inches(9.31), Inches(1.80), Inches(2.90), Inches(2.90))
text(s, 9.15, 4.86, 3.23, 0.95, [
    ("Открыть RubleGuard", {"size": 15.5, "bold": True, "color": INK, "gap": 4}),
    ("Наведите камеру, чтобы открыть демо на телефоне", {"size": 12, "color": MUTED}),
], align=PP_ALIGN.CENTER)


# ==============================================================================
# ЗАМЕТКИ СПИКЕРА ИЗ SPEECH.MD
# ==============================================================================
speech = (HERE / "SPEECH.md").read_text(encoding="utf-8")
parts = re.split(r"^## Слайд (\d+)\.", speech, flags=re.M)
for i in range(1, len(parts), 2):
    n = int(parts[i])
    if 1 <= n <= len(prs.slides):
        body = parts[i + 1].split("\n---")[0].strip()
        prs.slides[n - 1].notes_slide.notes_text_frame.text = body

prs.save(OUT)
print(f"Saved {OUT} ({len(prs.slides)} slides)")
