import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from wiretrack import open_catalog, relocate, Settings, App, Editor, Inventory, compress_photo, tk


class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "test.sqlite3"
        self.db = Inventory(self.path)
        self.addCleanup(self.db.close)

    def test_catalog(self):
        key = self.db.save(None, "Кабель", "USB-C", "2 м", "3", "Монитор", "Разъём", None)
        self.db.save(None, "Устройство", "USB-C", "", 1, "", "", None)
        self.assertEqual([r["id"] for r in self.db.search("разъем МОНИТОР usb 2")], [key])
        self.assertEqual(len(list(self.db.search("USB", "Кабель"))), 1)
        self.assertEqual(list(self.db.search("%")), [])
        self.db.save(key, "Кабель", "HDMI", "", 2, "", "", None)
        self.assertEqual(self.db.get(key)["quantity"], 2)
        self.db.delete(key)
        self.assertIsNone(self.db.get(key))

    def test_invalid(self):
        for count in ("", "0", "-1", "1.5", "abc"):
            with self.assertRaises(ValueError):
                self.db.save(None, "A", "B", "", count, "", "", None)
        with self.assertRaises(ValueError):
            self.db.save(None, "A", " ", "", 1, "", "", None)
        self.assertFalse(list(self.db.search()))

    def test_photo(self):
        path = self.path.with_suffix(".png")
        Image.linear_gradient("L").resize((1400, 700)).save(path)
        data = compress_photo(path)
        key = self.db.save(None, "A", "B", "", 1, "", "", data)
        other = Inventory(self.path)
        self.addCleanup(other.close)
        with Image.open(io.BytesIO(other.get(key)["photo"])) as saved:
            self.assertEqual(saved.size, (640, 320))
            self.assertLessEqual(len(saved.getcolors()), 64)
        with Image.open(path) as original:
            self.assertEqual(original.size, (1400, 700))

    def test_window(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = App(root, self.db)
        editor = Editor(app)
        editor.withdraw()
        editor.fields["kind"].insert(0, "Кабель")
        editor.fields["name"].insert(0, "HDMI")
        photo = self.path.with_suffix(".jpg")
        Image.new("RGB", (30, 40), "red").save(photo)
        editor.show(compress_photo(photo))
        editor.save()
        root.update()
        self.assertEqual(app.table.selection(), ("1",))
        app.open()
        editor = next(c for c in root.winfo_children() if isinstance(c, Editor))
        editor.withdraw()
        self.assertTrue(editor.photo)
        editor.show(None)
        editor.save()
        self.assertIsNone(self.db.get(1)["photo"])
        app.query.set("VGA")
        self.assertFalse(app.table.get_children())
        app.clear()
        app.table.selection_set("1")
        with patch("wiretrack.messagebox.askyesno", return_value=True):
            app.drop()
        self.assertFalse(app.table.get_children())

    @patch("wiretrack.filedialog.askdirectory")
    def test_storage_choice(self, choose):
        setting = self.path.parent / "settings" / "database.txt"
        folder = self.path.parent / "Мой каталог"
        folder.mkdir()
        missing = folder / "wiretrack.sqlite3"
        choose.side_effect = ["", str(folder), ""]
        self.assertIsNone(open_catalog(None, setting, missing))
        self.assertFalse(setting.exists())
        self.assertFalse(missing.exists())
        open_catalog(None, setting, missing).close()
        self.assertTrue(missing.exists())
        open_catalog(None, setting, missing).close()
        self.assertEqual(choose.call_count, 2)
        missing.rename(folder / "backup.sqlite3")
        with patch("wiretrack.messagebox.showwarning") as warning:
            self.assertIsNone(open_catalog(None, setting, missing))
            warning.assert_called_once()
        self.assertFalse(missing.exists())

    @patch("wiretrack.filedialog.askdirectory")
    @patch("wiretrack.messagebox.askyesnocancel", return_value=True)
    def test_copy_previous_catalog(self, confirm, choose):
        setting = self.path.parent / "database.txt"
        folder = self.path.parent / "new"
        folder.mkdir()
        choose.return_value = str(folder)
        key = self.db.save(None, "A", "B", "", 1, "", "", b"photo")
        copied = open_catalog(None, setting, self.path)
        self.addCleanup(copied.close)
        self.assertEqual(copied.get(key)["photo"], b"photo")
        copied.delete(key)
        self.assertIsNotNone(self.db.get(key))
        setting.unlink()
        reopened = open_catalog(None, setting, self.path)
        self.addCleanup(reopened.close)
        self.assertIsNone(reopened.get(key))
        confirm.assert_called_once()

    def test_settings_move(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        setting = self.path.parent / "database.txt"
        app = App(root, self.db, setting)
        self.addCleanup(lambda: app.db.close())
        dialog = Settings(app)
        dialog.withdraw()
        root.update_idletasks()
        self.assertEqual(dialog.path.get(), str(self.path))
        photo = self.path.with_suffix(".png")
        Image.new("RGB", (12, 12), "blue").save(photo)
        data = compress_photo(photo)
        key = self.db.save(None, "A", "B", "", 1, "", "", data)
        with patch("wiretrack.filedialog.askdirectory") as choose, \
             patch("wiretrack.messagebox.askyesno") as confirm, \
             patch("wiretrack.messagebox.showinfo"), \
             patch("wiretrack.messagebox.showerror") as error:
            choose.return_value = str(self.path.parent)
            dialog.move()
            error.assert_called_once()
            for keep in (False, True):
                old = app.db.path
                folder = self.path.parent / f"Папка {keep}"
                folder.mkdir()
                target = folder / "wiretrack.sqlite3"
                choose.return_value = str(folder)
                dialog.keep.set(keep)
                confirm.return_value = False
                dialog.move()
                self.assertFalse(target.exists())
                confirm.return_value = True
                dialog.move()
                self.assertEqual(old.exists(), keep)
                self.assertEqual(dialog.path.get(), str(target))
                self.assertEqual(app.db.get(key)["photo"], data)
                self.assertEqual(app.table.get_children(), (str(key),))
        reopened = open_catalog(None, setting, self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.path, target)
        self.assertEqual(reopened.get(key)["photo"], data)

    def test_relocation_failure(self):
        folder = self.path.parent / "other"
        folder.mkdir()
        target = folder / "wiretrack.sqlite3"
        setting = self.path.parent / "database.txt"
        setting.write_text(str(self.path), encoding="utf-8")
        key = self.db.save(None, "A", "B", "", 1, "", "", b"photo")
        with patch("wiretrack.save_path", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                relocate(self.db, target, setting)
        self.assertFalse(target.exists())
        target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            relocate(self.db, target, setting)
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertEqual(setting.read_text(encoding="utf-8"), str(self.path))
        self.assertEqual(self.db.get(key)["photo"], b"photo")
        self.assertFalse(self.db.db.in_transaction)

    @patch("wiretrack.messagebox.showerror")
    @patch("wiretrack.filedialog.askopenfilename")
    def test_switch_existing(self, choose, error):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        setting = self.path.parent / "database.txt"
        setting.write_text(str(self.path), encoding="utf-8")
        key = self.db.save(None, "Кабель", "HDMI", "", 1, "", "", None)
        app = App(root, self.db, setting)
        self.addCleanup(lambda: app.db.close())
        dialog = Settings(app)
        dialog.withdraw()
        root.update_idletasks()
        app.query.set("HDMI")
        app.kind.current(1)
        target = self.path.parent / "Другой каталог.db"
        other = Inventory(target)
        other.save(None, "Мышь", "USB", "", 2, "", "", b"photo")
        other.close()
        choose.return_value = str(target)
        dialog.switch()
        error.assert_not_called()
        self.assertEqual(dialog.path.get(), str(target))
        self.assertEqual(app.query.get(), "")
        self.assertEqual(app.kind.current(), 0)
        self.assertEqual(app.table.set("1", "name"), "USB")
        reopened = open_catalog(None, setting, self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get(1)["photo"], b"photo")
        choose.return_value = str(self.path)
        dialog.switch()
        self.assertEqual(app.db.get(key)["name"], "HDMI")
        self.assertTrue(target.exists())

    @patch("wiretrack.messagebox.showerror")
    @patch("wiretrack.filedialog.askopenfilename")
    def test_switch_rejected(self, choose, error):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        setting = self.path.parent / "database.txt"
        setting.write_text(str(self.path), encoding="utf-8")
        app = App(root, self.db, setting)
        dialog = Settings(app)
        dialog.withdraw()
        root.update_idletasks()
        for selected in ("", str(self.path)):
            choose.return_value = selected
            dialog.switch()
        error.assert_not_called()
        target = self.path.parent / "other.sqlite"
        choose.return_value = str(target)
        dialog.switch()
        self.assertFalse(target.exists())
        for content in (b"", b"invalid"):
            target.write_bytes(content)
            dialog.switch()
            self.assertEqual(target.read_bytes(), content)
        target.unlink()
        Inventory(target).close()
        with patch("wiretrack.save_path", side_effect=PermissionError):
            dialog.switch()
        self.assertEqual(error.call_count, 4)
        self.assertIs(app.db, self.db)
        self.assertEqual(self.db.kinds(), [])
        self.assertEqual(setting.read_text(encoding="utf-8"), str(self.path))

    @patch("wiretrack.messagebox.showerror")
    @patch("wiretrack.filedialog.asksaveasfilename")
    def test_create_named_catalog(self, choose, error):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        setting = self.path.parent / "database.txt"
        key = self.db.save(None, "Кабель", "HDMI", "", 1, "", "", b"photo")
        app = App(root, self.db, setting)
        self.addCleanup(lambda: app.db.close())
        dialog = Settings(app)
        dialog.withdraw()
        root.update_idletasks()
        app.query.set("HDMI")
        app.kind.current(1)
        choose.return_value = str(self.path.parent / "Моя мастерская")
        dialog.create()
        error.assert_not_called()
        target = self.path.parent / "Моя мастерская.sqlite3"
        self.assertEqual(dialog.path.get(), str(target))
        self.assertEqual(app.db.path, target)
        self.assertEqual(app.query.get(), "")
        self.assertEqual(app.kind.current(), 0)
        self.assertEqual(app.table.get_children(), ())
        self.assertEqual(list(app.db.search()), [])
        app.db.save(None, "Мышь", "USB", "", 2, "", "", None)
        reopened = open_catalog(None, setting, self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.path, target)
        self.assertEqual(reopened.get(1)["name"], "USB")
        old = Inventory(self.path, existing=True)
        self.addCleanup(old.close)
        self.assertEqual(old.get(key)["photo"], b"photo")

    @patch("wiretrack.messagebox.showerror")
    @patch("wiretrack.filedialog.asksaveasfilename")
    def test_create_cancel_collision_and_failure(self, choose, error):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        setting = self.path.parent / "database.txt"
        setting.write_text(str(self.path), encoding="utf-8")
        app = App(root, self.db, setting)
        dialog = Settings(app)
        dialog.withdraw()
        root.update_idletasks()
        choose.return_value = ""
        dialog.create()
        error.assert_not_called()
        target = self.path.parent / "Дача.db"
        target.write_bytes(b"existing")
        choose.return_value = str(target)
        dialog.create()
        self.assertEqual(target.read_bytes(), b"existing")
        target.unlink()
        with patch("wiretrack.save_path", side_effect=PermissionError):
            dialog.create()
        self.assertFalse(target.exists())
        self.assertEqual(error.call_count, 2)
        self.assertIs(app.db, self.db)
        self.assertEqual(app.db.kinds(), [])
        self.assertEqual(setting.read_text(encoding="utf-8"), str(self.path))
