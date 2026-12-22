import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

from inventory import Inventory
from pdf_report import export_pdf
from wiretrack import App, tk


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pdf = Path(folder.name) / "Отчёт.pdf"
        self.db = Inventory(self.pdf.with_name("Мастерская.sqlite3"))
        self.addCleanup(self.db.close)

    def read(self):
        pages = PdfReader(io.BytesIO(self.pdf.read_bytes())).pages
        return pages, "\n".join(page.extract_text() for page in pages)

    def choose_export(self, app, prefix):
        app.export()
        dialog = next(w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel))
        option = next(w for w in dialog.winfo_children()
                      if isinstance(w, tk.Button) and w["text"].startswith(prefix))
        option.invoke()
        return option

    def test_export_all_even_when_filtered(self):
        buf = io.BytesIO()
        Image.new("RGB", (30, 60), "blue").save(buf, "PNG")
        self.db.save(None, "Кабель", "HDMI", "2 м", 3, "Монитор", "Ящик", buf.getvalue())
        self.db.save(None, "Мышь", "USB", "", 1, "", "Без провода", None)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = App(root, self.db)
        app.query.set("USB")
        with patch("wiretrack.filedialog.asksaveasfilename", return_value=str(self.pdf)), \
             patch("wiretrack.messagebox.showinfo") as info, \
             patch("wiretrack.messagebox.showerror") as error:
            self.choose_export(app, "Вся база (2)")
            error.assert_not_called()
            info.assert_called_once()
        self.assertEqual(app.query.get(), "USB")
        pages, text = self.read()
        self.assertEqual(len(pages[0].images), 1)
        for field in ("Мастерская", "Записей: 2", "Всего единиц: 4", "HDMI", "2 м",
                      "Кабель", "Монитор", "Ящик", "USB", "Без провода", "Нет фото"):
            self.assertIn(field, text)

    def test_search_with_type_and_photo(self):
        buf = io.BytesIO()
        Image.new("RGB", (15, 30), "green").save(buf, "PNG")
        self.db.save(None, "Кабель", "USB-C", "1 м", 3, "Разъём", "", buf.getvalue())
        self.db.save(None, "Кабель", "USB-A", "", 2, "", "Разъём", None)
        self.db.save(None, "Кабель", "HDMI", "", 7, "Разъём", "", b"bad")
        self.db.save(None, "Мышь", "USB-B", "", 8, "Разъём", "", b"bad")
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = App(root, self.db)
        app.kind.set("Кабель")
        app.query.set("разъем usb")
        with patch("wiretrack.filedialog.asksaveasfilename", return_value=str(self.pdf)), \
             patch("wiretrack.messagebox.showinfo") as info, \
             patch("wiretrack.messagebox.showwarning") as warning, \
             patch("wiretrack.messagebox.showerror") as error:
            self.choose_export(app, "Результаты поиска с фильтрами (2)")
            error.assert_not_called()
            warning.assert_not_called()
            info.assert_called_once()
        self.assertEqual(app.kind.get(), "Кабель")
        self.assertEqual(app.query.get(), "разъем usb")
        pages, text = self.read()
        self.assertEqual(len(pages[0].images), 1)
        for value in ("Результаты поиска", "Записей: 2", "Всего единиц: 5", "USB-C", "USB-A"):
            self.assertIn(value, text)
        self.assertNotIn("HDMI", text)
        self.assertNotIn("USB-B", text)
        self.assertLess(text.index("USB-A"), text.index("USB-C"))

    def test_empty_search_and_cancel(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = App(root, self.db)
        app.query.set("missing")
        with patch("wiretrack.filedialog.asksaveasfilename") as save:
            option = self.choose_export(app, "Результаты поиска с фильтрами (0)")
            self.assertEqual(option["state"], "disabled")
            cancel = next(w for w in option.master.winfo_children()
                          if isinstance(w, tk.Button) and w["text"] == "Отмена")
            cancel.invoke()
            save.assert_not_called()
        root.update_idletasks()

    def test_long_comment(self):
        self.db.save(None, "Кабель", "Модель", "", 1, "",
                     "Ж" * 5000 + "\nКонец описания", None)
        export_pdf(self.db, self.pdf)
        pages, text = self.read()
        self.assertGreater(len(pages), 1)
        self.assertEqual(text.count("Ж"), 5000)
        self.assertIn("Продолжение", text)
        self.assertIn("Конец описания", text)

    def test_empty_and_damaged_photo(self):
        export_pdf(self.db, self.pdf)
        self.assertIn("Каталог пуст", self.read()[1])
        self.db.save(None, "Кабель", "USB", "", 1, "", "", b"invalid")
        self.assertEqual(export_pdf(self.db, self.pdf), 1)
        self.assertIn("Ошибка фото", self.read()[1])

    def test_failed_save_preserves_file(self):
        self.pdf.write_bytes(b"previous")
        with patch("pdf_report.Canvas.save", side_effect=OSError):
            with self.assertRaises(OSError):
                export_pdf(self.db, self.pdf)
        self.assertEqual(self.pdf.read_bytes(), b"previous")
        self.assertFalse(self.db.db.in_transaction)
        with self.assertRaises(ValueError):
            export_pdf(self.db, self.db.path)
