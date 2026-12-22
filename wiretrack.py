import io
import os
from contextlib import closing
import sqlite3
import tkinter as tk
from tempfile import NamedTemporaryFile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from inventory import Inventory, compress_photo
from pdf_report import export_pdf

DB_NAME = "wiretrack.sqlite3"
LEGACY = Path(__file__).resolve().parent / "data" / DB_NAME
SETTING = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "WireTrack" / "database.txt"
INK = "#172c40"
TEAL = "#007264"
PALE = "#edf4f5"
MUTED = "#496274"


def button(parent, label, command, color=PALE, fg=INK):
    return tk.Button(parent, text=label, command=command, bg=color, fg=fg,
                     activebackground="#bfe8dd", activeforeground=INK, cursor="hand2",
                     relief="flat", bd=0, padx=14, pady=7, font=("Segoe UI", 10, "bold"))


def label(parent, text, size=10, color=INK, bold=False):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=("Segoe UI", size, "bold" if bold else "normal"))


class Editor(tk.Toplevel):
    def __init__(self, app, item=None):
        super().__init__(app.root)
        self.app = app
        self.item_id = item["id"] if item else None
        self.photo = item["photo"] if item else None
        self.title("Карточка" if item else "Новая запись")
        self.transient(app.root)
        self.configure(bg="white", padx=22, pady=20)
        self.columnconfigure(1, weight=1)
        left = tk.Frame(self, bg="white")
        left.grid(row=0, column=0, sticky="n", padx=(0, 24))
        box = tk.Frame(left, width=240, height=240, bg=PALE)
        box.pack()
        box.pack_propagate(False)
        self.preview = label(box, "Нет фото", color=MUTED)
        self.preview.pack(fill="both", expand=True)
        button(left, "Выбрать фото…", self.choose).pack(fill="x", pady=(10, 2))
        self.remove = button(left, "Убрать фото", lambda: self.show(None), "white", MUTED)
        self.remove.pack(fill="x")
        self.show(self.photo)

        form = tk.Frame(self, bg="white")
        form.grid(row=0, column=1, sticky="nsew")
        self.fields = {}
        for key, title in [("kind", "Тип *"), ("name", "Название *"),
                           ("length", "Длина с единицей измерения"),
                           ("quantity", "Количество *"), ("usage", "Применение")]:
            label(form, title, color=MUTED).pack(anchor="w")
            if key == "kind":
                kinds = dict.fromkeys(["Кабель", "Переходник", "Устройство", *app.db.kinds()])
                field = ttk.Combobox(form, values=list(kinds))
            else:
                field = ttk.Entry(form)
            field.pack(fill="x", pady=(1, 7), ipady=3)
            field.insert(0, item[key] if item else {"quantity": "1"}.get(key, ""))
            self.fields[key] = field
        label(form, "Комментарий", color=MUTED).pack(anchor="w")
        self.comment = tk.Text(form, width=38, height=4, wrap="word", relief="flat",
                               highlightthickness=1, highlightbackground="#adbcc4")
        self.comment.pack(fill="both", expand=True)
        if item:
            self.comment.insert("1.0", item["comment"])
        actions = tk.Frame(self, bg="white")
        actions.grid(row=1, columnspan=2, sticky="ew", pady=(18, 0))
        button(actions, "Сохранить", self.save, TEAL, "white").pack(side="right")
        button(actions, "Отмена", self.destroy).pack(side="right", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Control-Return>", lambda e: self.save())
        self.grab_set()
        self.fields["kind"].focus_set()

    def show(self, data):
        self.photo = data
        self.remove.configure(state="normal" if data else "disabled")
        if data:
            with Image.open(io.BytesIO(data)) as img:
                img.thumbnail((240, 240))
                self.image = ImageTk.PhotoImage(img.convert("RGB"))
            self.preview.configure(image=self.image, text="")
        else:
            self.preview.configure(image="", text="Нет фото")

    def choose(self):
        path = filedialog.askopenfilename(parent=self, title="Выберите фото",
            filetypes=[("Фото", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Все файлы", "*")])
        if path:
            try:
                self.show(compress_photo(path))
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                messagebox.showerror("Не удалось открыть фото", str(exc), parent=self)

    def save(self):
        try:
            key = self.app.db.save(self.item_id, **{k: f.get() for k, f in self.fields.items()},
                                   comment=self.comment.get("1.0", "end-1c"), photo=self.photo)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Не удалось сохранить", str(exc), parent=self)
            return
        self.destroy()
        self.app.refresh()
        if not self.app.table.exists(str(key)):
            self.app.clear()
        self.app.table.selection_set(str(key))
        self.app.table.see(str(key))


class Settings(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Настройки WireTrack")
        self.transient(app.root)
        self.configure(bg="white", padx=24, pady=20)
        label(self, "База и фотографии", 15, bold=True).pack(anchor="w")
        label(self, "Текущий файл базы", color=MUTED).pack(anchor="w", pady=(14, 4))
        self.path = tk.StringVar(self, str(app.db.path))
        entry = ttk.Entry(self, textvariable=self.path, state="readonly", width=65)
        entry.pack(fill="x", ipady=5)
        actions = tk.Frame(self, bg="white")
        actions.pack(fill="x", pady=(10, 16))
        button(actions, "Создать новую базу…", self.create, TEAL, "white").pack(side="left")
        button(actions, "Открыть существующую базу…", self.switch).pack(side="left", padx=(8, 0))
        ttk.Separator(self).pack(fill="x")
        self.keep = tk.BooleanVar(self, False)
        tk.Checkbutton(self, text="Оставить резервную копию в прежней папке",
                       variable=self.keep, bg="white", fg=INK,
                       activebackground="white").pack(anchor="w", pady=14)
        button(self, "Перенести базу и фото…", self.move, TEAL, "white").pack(side="left")
        button(self, "Закрыть", self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        entry.focus_set()

    def create(self):
        chosen = filedialog.asksaveasfilename(
            parent=self, title="Создать пустую базу WireTrack",
            initialdir=str(self.app.db.path.parent), defaultextension=".sqlite3",
            filetypes=[("База WireTrack", "*.sqlite3"), ("SQLite", "*.sqlite"), ("SQLite DB", "*.db")],
            confirmoverwrite=False)
        if not chosen:
            return
        target = Path(chosen)
        if target.suffix.lower() not in {".sqlite3", ".sqlite", ".db"}:
            target = Path(chosen + ".sqlite3")
        try:
            new = create_catalog(target, self.app.setting)
        except FileExistsError:
            messagebox.showerror("Имя занято",
                                 f"Файл уже существует.\n{target}\n\nВыберите другое имя.", parent=self)
            return
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Не удалось создать базу",
                                 f"{target}\n{exc}\n\nТекущая база осталась открытой.", parent=self)
            return
        self.activate(new)

    def switch(self):
        chosen = filedialog.askopenfilename(
            parent=self, title="Открыть существующую базу WireTrack",
            initialdir=str(self.app.db.path.parent),
            filetypes=[("Базы SQLite", "*.sqlite3 *.sqlite *.db"), ("Все файлы", "*")])
        if not chosen:
            return
        target = Path(chosen)
        try:
            if self.app.db.path.exists() and target.samefile(self.app.db.path):
                return
            new = connect_catalog(target, self.app.setting)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Не удалось открыть базу",
                                 f"{target}\n{exc}\n\nТекущая база осталась открытой.", parent=self)
            return
        self.activate(new)

    def activate(self, new):
        previous = self.app.db
        self.app.db = new
        previous.close()
        self.path.set(str(new.path))
        self.app.clear()

    def move(self):
        source = self.app.db.path
        folder = filedialog.askdirectory(parent=self, initialdir=str(source.parent),
            title="Выберите новую папку для базы и фотографий", mustexist=True)
        if not folder:
            return
        target = Path(folder) / DB_NAME
        keep = self.keep.get()
        note = ("Исходный файл останется как резервная копия." if keep else
                "После проверки новой базы исходный файл будет удалён.")
        try:
            if target.parent.samefile(source.parent):
                raise ValueError("Это текущая папка базы. Выберите другую папку.")
            if target.exists():
                raise ValueError(f"Файл уже существует. Выберите другую папку.\n{target}")
            if not messagebox.askyesno("Перенос базы и фотографий",
                    f"Перенести все записи и фото?\n\nИз файла\n{source}\n\nВ файл\n{target}\n\n{note}",
                    parent=self, default="no"):
                return
            self.app.db = relocate(self.app.db, target, self.app.setting)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Не удалось перенести базу", str(exc), parent=self)
            return
        self.path.set(str(target))
        self.app.refresh()
        if not keep:
            try:
                source.unlink()
            except OSError as exc:
                messagebox.showwarning("Новая база подключена",
                    f"База и фото перенесены. Не удалось удалить прежний файл.\n{exc}", parent=self)
                return
        messagebox.showinfo("Готово", f"База и фото перенесены. Активный файл\n{target}", parent=self)


class App:
    def __init__(self, root, db, setting=SETTING):
        self.setting = setting
        self.root, self.db = root, db
        root.title("WireTrack 0.1   •   Домашний каталог")
        root.geometry("1080x650")
        root.minsize(780, 460)
        root.configure(bg=PALE)
        root.option_add("*Font", "{Segoe UI} 10")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", rowheight=42, background="white", fieldbackground="white",
                        foreground=INK, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background="#dfeaec", foreground=INK,
                        relief="flat", padding=8, font=("Segoe UI", 10, "bold"))
        style.map("Treeview", background=[("selected", "#bde9dd")],
                  foreground=[("selected", INK)])
        header = tk.Frame(root, bg=INK, padx=24, pady=16)
        header.pack(fill="x")
        label(header, "WireTrack", 19, "white", True).pack(side="left")
        label(header, "Домашний каталог", 11, "#c5dcdf").pack(side="left", padx=16)
        button(header, "＋  Добавить", lambda: Editor(self), "#73e1c3").pack(side="right")
        button(header, "Настройки", lambda: Settings(self), INK, "white").pack(side="right", padx=8)
        button(header, "Экспорт в PDF", self.export, INK, "white").pack(side="right")
        body = tk.Frame(root, bg=PALE, padx=22, pady=16)
        body.pack(fill="both", expand=True)
        filters = tk.Frame(body, bg=PALE)
        filters.pack(fill="x", pady=(0, 14))
        label(filters, "Поиск", bold=True).pack(side="left", padx=(0, 8))
        self.query = tk.StringVar()
        search = ttk.Entry(filters, textvariable=self.query)
        search.pack(side="left", fill="x", expand=True, ipady=5)
        self.kind = ttk.Combobox(filters, state="readonly", width=20)
        self.kind.pack(side="left", padx=(12, 2), ipady=4)
        button(filters, "Сбросить", self.clear, fg=TEAL).pack(side="left")
        footer = tk.Frame(body, bg=PALE)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        self.status = label(footer, "", color=MUTED)
        self.status.pack(side="left")
        self.edit = button(footer, "Открыть карточку", self.open, TEAL, "white")
        self.edit.pack(side="right")
        self.delete = button(footer, "Удалить", self.drop, fg="#aa3640")
        self.delete.pack(side="right", padx=8)
        columns = [("kind", "Тип", 125), ("name", "Название", 210),
                   ("length", "Длина", 90), ("quantity", "Кол-во", 78),
                   ("usage", "Применение", 165), ("comment", "Комментарий", 180),
                   ("has_photo", "Фото", 66)]
        self.table = ttk.Treeview(body, columns=[c[0] for c in columns],
                                  show="headings", selectmode="browse")
        for key, title, width in columns:
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=width, minwidth=min(width, 85))
        for axis, side in [("x", "bottom"), ("y", "right")]:
            bar = ttk.Scrollbar(body, orient="horizontal" if axis == "x" else "vertical",
                                command=getattr(self.table, axis + "view"))
            bar.pack(side=side, fill=axis)
            self.table[axis + "scrollcommand"] = bar.set
        self.table.pack(fill="both", expand=True)
        self.table.tag_configure("odd", background="#f6fafa")
        self.empty = tk.Label(self.table, bg="white", fg=MUTED, font=("Segoe UI", 12))
        self.table.bind("<<TreeviewSelect>>", self.selection)
        self.table.bind("<Double-1>", lambda e: self.open() if self.table.identify_row(e.y) else None)
        self.table.bind("<Return>", lambda e: self.open())
        self.query.trace_add("write", self.refresh)
        self.kind.bind("<<ComboboxSelected>>", self.refresh)
        root.bind("<Control-f>", lambda e: search.focus_set())
        self.refresh()
        search.focus_set()

    def export(self):
        visible = self.table.get_children()
        total = self.db.db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        dialog = tk.Toplevel(self.root)
        dialog.title("Экспорт в PDF")
        dialog.transient(self.root)
        dialog.configure(bg="white", padx=22, pady=18)
        label(dialog, "Что включить в отчёт?", 14, bold=True).pack(anchor="w")
        label(dialog, "Фотографии включены в оба варианта.", color=MUTED).pack(
            anchor="w", pady=(4, 14))

        def choose(ids):
            dialog.destroy()
            self.save_report(ids)

        button(dialog, f"Вся база ({total})", lambda: choose(None), TEAL, "white").pack(fill="x")
        results = button(dialog, f"Результаты поиска с фильтрами ({len(visible)})",
                         lambda: choose(visible))
        results.pack(fill="x", pady=8)
        if not visible:
            results.configure(state="disabled")
        button(dialog, "Отмена", dialog.destroy, "white", MUTED).pack(anchor="e")
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        dialog.grab_set()
        dialog.focus_set()

    def save_report(self, ids):
        scope = "Вся база" if ids is None else "Результаты поиска"
        chosen = filedialog.asksaveasfilename(
            parent=self.root, title=f"Экспорт в PDF — {scope}",
            initialfile=f"{self.db.path.stem} — {scope}.pdf",
            defaultextension=".pdf", filetypes=[("Документ PDF", "*.pdf")])
        if not chosen:
            return
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            skipped = export_pdf(self.db, chosen, ids=ids)
        except Exception as exc:
            messagebox.showerror("Не удалось сохранить отчёт", str(exc), parent=self.root)
            return
        finally:
            self.root.configure(cursor="")
        if skipped:
            messagebox.showwarning("Отчёт сохранён",
                f"{chosen}\n\nНе удалось прочитать фото: {skipped}. Эти записи отмечены в отчёте.",
                parent=self.root)
        else:
            messagebox.showinfo("Отчёт сохранён", f"PDF сохранён. {scope}.\n{chosen}",
                                parent=self.root)

    def clear(self):
        self.kind.current(0)
        self.query.set("")

    def refresh(self, *_):
        kinds = self.db.kinds()
        selected = self.kind.get() if self.kind.current() > 0 else None
        self.kind["values"] = ["Все типы", *kinds]
        self.kind.current(kinds.index(selected) + 1 if selected in kinds else 0)
        self.table.delete(*self.table.get_children())
        total = count = 0
        for row in self.db.search(self.query.get(), selected if selected in kinds else None):
            values = [str(v).replace("\n", " ") for v in tuple(row)[1:-1]]
            values.append("Есть" if row["has_photo"] else "—")
            self.table.insert("", "end", iid=str(row["id"]), values=values,
                              tags=("odd",) if count % 2 else ())
            total += row["quantity"]
            count += 1
        self.status.configure(text=f"Записей найдено  {count}      •      Всего единиц  {total}")
        if count:
            self.empty.place_forget()
        else:
            self.empty.configure(text="Ничего не найдено. Измените запрос или сбросьте фильтры."
                                 if kinds else "Каталог пуст. Нажмите «Добавить», чтобы внести первую запись.")
            self.empty.place(relx=.5, rely=.5, anchor="center")
        self.selection()

    def selection(self, *_):
        state = "normal" if self.table.selection() else "disabled"
        self.edit.configure(state=state)
        self.delete.configure(state=state)

    def open(self):
        if self.table.selection():
            item = self.db.get(self.table.selection()[0])
            if item:
                Editor(self, item)
            else:
                self.refresh()

    def drop(self):
        if self.table.selection():
            key = self.table.selection()[0]
            name = self.table.set(key, "name")
            if messagebox.askyesno("Удаление", f"Удалить «{name}» вместе с фото?", parent=self.root):
                try:
                    self.db.delete(key)
                except sqlite3.Error as exc:
                    messagebox.showerror("Ошибка удаления", str(exc), parent=self.root)
                self.refresh()


def copy_catalog(source, target):
    # Reserve a new file so an existing catalog is never overwritten.
    with target.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old:
            with closing(sqlite3.connect(target)) as new:
                old.backup(new)
    except (OSError, sqlite3.Error):
        target.unlink(missing_ok=True)
        raise


def save_path(setting, path):
    setting.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=setting.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_text(str(path), encoding="utf-8")
        temp.replace(setting)
    finally:
        temp.unlink(missing_ok=True)


def create_catalog(path, setting):
    # Reserve the name before SQLite opens it, even if another process just created it.
    with path.open("xb"):
        pass
    try:
        return connect_catalog(path, setting, existing=False)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def connect_catalog(path, setting, *, existing=True):
    new = Inventory(path, existing=existing)
    try:
        save_path(setting, new.path)
    except Exception:
        new.close()
        raise
    return new


def relocate(current, target, setting):
    # Keep other writers out while the independent backup connection reads.
    with current.db:
        current.db.execute("BEGIN IMMEDIATE")
        copy_catalog(current.path, target)
        try:
            new = connect_catalog(target, setting)
        except Exception:
            target.unlink(missing_ok=True)
            raise
    current.close()
    return new


def open_catalog(parent, setting=SETTING, legacy=LEGACY):
    previous = None
    try:
        if setting.exists():
            previous = Path(setting.read_text(encoding="utf-8").strip())
            if not previous.is_absolute():
                raise ValueError("Некорректный путь к базе.")
            if previous.is_file():
                return Inventory(previous, existing=True)
            messagebox.showwarning("База недоступна",
                f"Файл не найден:\n{previous}\n\nВыберите папку базы или отмените запуск.",
                parent=parent)
    except (OSError, ValueError, sqlite3.Error) as exc:
        messagebox.showerror("Не удалось открыть каталог", str(exc), parent=parent)

    source = legacy if previous is None and legacy.is_file() else None
    while True:
        folder = filedialog.askdirectory(
            parent=parent, title="WireTrack — выберите папку для базы и фотографий",
            initialdir=str(source.parent if source else Path.home()), mustexist=True)
        if not folder:
            return None
        path = Path(folder) / DB_NAME
        try:
            if not path.parent.is_dir():
                raise OSError("Папка недоступна.")
            if not path.exists():
                if source:
                    answer = messagebox.askyesnocancel(
                        "Найдена прежняя база",
                        f"Скопировать записи и фото из файла\n{source}\nв папку\n{folder}?\n\n"
                        "Да — создать копию. Нет — начать с пустой базы.\n"
                        "Отмена — вернуться к выбору папки.", parent=parent)
                    if answer is None:
                        continue
                    if answer:
                        copy_catalog(source, path)
                elif previous is not None and not messagebox.askyesno(
                        "Создание базы", f"База не найдена. Создать пустую базу в папке\n{folder}?",
                        parent=parent):
                    continue
            catalog = Inventory(path)
            try:
                save_path(setting, path)
            except OSError:
                catalog.close()
                raise
            return catalog
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror("Ошибка открытия базы или сохранения настроек",
                                 f"{path}\n{exc}", parent=parent)


if __name__ == "__main__":
    window = tk.Tk()
    window.withdraw()
    inventory = open_catalog(window)
    if inventory is None:
        window.destroy()
    else:
        app = App(window, inventory)
        try:
            window.deiconify()
            window.mainloop()
        finally:
            app.db.close()
