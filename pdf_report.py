"""Printable inventory report, for a full catalog or selected row IDs."""
import io
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

WIDTH, HEIGHT = A4
LEFT, RIGHT = 36, WIDTH - 36
TEXT_X = 161
INK, MUTED, TEAL = "#172C40", "#496274", "#007264"
REG, BOLD = "WTArial", "WTArialBold"


def fonts():
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name, file in [(REG, "arial.ttf"), (BOLD, "arialbd.ttf")]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(folder / file)))


def wrap(value, font, size, width):
    """Break on spaces when possible, including overlong model numbers."""
    for para in str(value).expandtabs(4).split("\n"):
        start = space = 0
        used = 0
        for i, char in enumerate(para):
            used += pdfmetrics.stringWidth(char, font, size)
            if used > width:
                end = space if space > start else i
                yield para[start:end].rstrip()
                start = end
                used = pdfmetrics.stringWidth(para[start:i+1], font, size)
            if char.isspace():
                space = i + 1
        yield para[start:]


def details(row):
    fields = (
        (row["name"], BOLD, 13, INK, 19),
        (f'{row["kind"]}    •    Длина: {row["length"] or "—"}    •    '
         f'Количество: {row["quantity"]} шт.', BOLD, 10, TEAL, 17),
        ("Применение: " + (row["usage"] or "—"), REG, 10, INK, 14),
        ("Комментарий: " + (row["comment"] or "—"), REG, 10, MUTED, 14),
    )
    for value, font, size, color, step in fields:
        for line in wrap(value, font, size, RIGHT - TEXT_X):
            yield line, font, size, color, step


class Report:
    def __init__(self, output, name, count, total, filtered):
        self.canvas = Canvas(output, pagesize=A4, pageCompression=1)
        self.canvas.setTitle(f"WireTrack — {name}")
        self.canvas.setAuthor("WireTrack")
        self.name = name
        self.scope = "Результаты поиска" if filtered else "Полный каталог"
        self.date = datetime.now().strftime("%d.%m.%Y  %H:%M")
        self.summary = f"Записей: {count}     •     Всего единиц: {total}"
        self.skipped = 0
        self.header()
        self.first_y = self.y

    def text(self, x, y, value, font=REG, size=10, color=INK, right=False):
        c = self.canvas
        c.setFillColor(color)
        c.setFont(font, size)
        (c.drawRightString if right else c.drawString)(x, y, value)

    def header(self):
        c = self.canvas
        c.setFillColor(INK)
        c.rect(0, HEIGHT - 58, WIDTH, 58, fill=1, stroke=0)
        self.text(LEFT, HEIGHT - 37, "WireTrack", BOLD, 20, "#73E1C3")
        self.text(RIGHT, HEIGHT - 34, self.date, REG, 10, "#FFFFFF", True)
        y = HEIGHT - 84
        for line in wrap(self.name, BOLD, 15, RIGHT - LEFT):
            self.text(LEFT, y, line, BOLD, 15)
            y -= 19
        self.text(LEFT, y, self.summary, REG, 10, MUTED)
        self.rule(y - 12)
        self.y = y - 25
        self.rule(42)
        self.text(LEFT, 25, f"WireTrack   /   {self.scope}", REG, 9, MUTED)
        self.text(RIGHT, 25, f"Стр. {c.getPageNumber()}", BOLD, 9, TEAL, True)

    def rule(self, y):
        self.canvas.setStrokeColor("#C9DADC")
        self.canvas.setLineWidth(0.6)
        self.canvas.line(LEFT, y, RIGHT, y)

    def next_page(self):
        self.canvas.showPage()
        self.header()

    def photo(self, data):
        c = self.canvas
        c.setFillColor("#EDF4F5")
        c.roundRect(LEFT, self.y - 85, 108, 85, 5, fill=1, stroke=0)
        if data is not None:
            try:
                with Image.open(io.BytesIO(data)) as image:
                    pic = ImageReader(image.convert("RGB"))
            except (OSError, ValueError, TypeError, Image.DecompressionBombError):
                self.skipped += 1
            else:
                c.drawImage(pic, LEFT, self.y - 85, 108, 85, preserveAspectRatio=True,
                            anchor="c")
                return
        self.text(LEFT + 12, self.y - 45, "Нет фото" if data is None else "Ошибка фото",
                  REG, 9, MUTED)

    def item(self, row):
        lines = list(details(row))
        height = max(103, sum(line[-1] for line in lines))
        if self.y - height < 52 and self.y < self.first_y:
            self.next_page()
        self.photo(row["photo"])
        self.text(LEFT, self.y - 100, f'№ {row["id"]}', BOLD, 9, MUTED)
        bottom = self.y - 103
        for line, font, size, color, step in lines:
            if self.y - step < 52:
                self.next_page()
                self.text(LEFT, self.y - 11, f'№ {row["id"]}', BOLD, 9, TEAL)
                self.text(LEFT, self.y - 25, "Продолжение", REG, 9, MUTED)
                bottom = self.y - 30
            self.text(TEXT_X, self.y - size, line, font, size, color)
            self.y -= step
        self.y = min(bottom, self.y) - 10
        self.rule(self.y)
        self.y -= 12


def export_pdf(inventory, target, *, ids=None):
    """Write from one SQLite snapshot. Replace the destination only on success."""
    target = Path(target)
    if target.suffix.lower() != ".pdf" or (target.exists() and target.samefile(inventory.path)):
        raise ValueError("Выберите отдельный файл с расширением .pdf.")
    fonts()
    with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        with inventory.db as db:
            db.execute("BEGIN")
            filtered = ids is not None
            if filtered:
                selected = set(map(int, ids))
                quantities = {row["id"]: row["quantity"] for row in
                              db.execute("SELECT id, quantity FROM items") if row["id"] in selected}
                if len(quantities) != len(selected):
                    raise ValueError("Состав базы изменился. Обновите поиск и повторите экспорт.")
                count, total = len(quantities), sum(quantities.values())
                rows = (inventory.get(key) for key in ids)
            else:
                count = total = 0
                for row in db.execute("SELECT quantity FROM items"):
                    count += 1
                    total += row[0]
                rows = db.execute("SELECT * FROM items ORDER BY id DESC")
            report = Report(str(temp), inventory.path.stem, count, total, filtered)
            if not count:
                empty = "Ничего не найдено" if filtered else "Каталог пуст"
                report.text(LEFT, report.y - 20, empty, BOLD, 12, MUTED)
            for row in rows:
                report.item(row)
        report.canvas.save()
        temp.replace(target)
        return report.skipped
    finally:
        temp.unlink(missing_ok=True)
