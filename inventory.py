import io
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps


def compress_photo(path):
    with Image.open(path) as source:
        source.thumbnail((640, 640), Image.Resampling.LANCZOS)
        rgba = ImageOps.exif_transpose(source).convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        output = io.BytesIO()
        background.quantize(colors=64).save(output, format="PNG", optimize=True)
        return output.getvalue()


def normalize(text):
    return text.casefold().replace("ё", "е")


class Inventory:
    def __init__(self, path, *, existing=False):
        self.path = Path(path).absolute()
        if existing:
            self.db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("BEGIN IMMEDIATE")
            if existing:
                self._check_catalog()
            else:
                self._init_schema()
            self.db.commit()
        except sqlite3.Error:
            self.db.close()
            raise

    def _check_catalog(self):
        columns = {row["name"]: row for row in self.db.execute("PRAGMA table_info(items)")}
        required = {"id", "kind", "name", "length", "quantity", "usage", "comment", "photo"}
        if not required <= columns.keys() or not columns["id"]["pk"]:
            raise sqlite3.DatabaseError("Выберите файл базы WireTrack с таблицей items.")
        if self.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("База не прошла проверку целостности.")
        if self.db.execute("""
            SELECT 1 FROM items WHERE typeof(id) != 'integer' OR typeof(kind) != 'text'
                OR typeof(quantity) != 'integer' OR quantity < 1 LIMIT 1
        """).fetchone():
            raise sqlite3.DatabaseError("В базе обнаружены несовместимые записи.")

    def _init_schema(self):
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
            self.db.execute("SELECT id,kind,name,length,quantity,usage,comment,photo FROM items LIMIT 0")
            return
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL, name TEXT NOT NULL, length TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                usage TEXT NOT NULL, comment TEXT NOT NULL, photo BLOB
            )
        """)

    def search(self, query="", kind=None):
        words = normalize(query).split()
        rows = self.db.execute("""
            SELECT id, kind, name, length, quantity, usage, comment,
                   photo IS NOT NULL AS has_photo
            FROM items ORDER BY id DESC
        """)
        for row in rows:
            if kind is not None and row["kind"] != kind:
                continue
            values = normalize(" ".join(map(str, tuple(row)[1:-1])))
            if all(word in values for word in words):
                yield row

    def kinds(self):
        return sorted((r[0] for r in self.db.execute("SELECT DISTINCT kind FROM items")),
                      key=normalize)

    def get(self, item_id):
        return self.db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()

    def save(self, item_id, kind, name, length, quantity, usage, comment, photo):
        if not kind.strip() or not name.strip():
            raise ValueError("Заполните тип и название.")
        try:
            count = int(str(quantity))
        except ValueError:
            count = 0
        if not 1 <= count <= 9223372036854775807:
            raise ValueError("Количество должно быть целым числом от 1 до 9 223 372 036 854 775 807.")
        values = (kind.strip(), name.strip(), length.strip(), count,
                  usage.strip(), comment.strip(), photo)
        with self.db:
            if item_id is None:
                return self.db.execute("""
                    INSERT INTO items(kind,name,length,quantity,usage,comment,photo)
                    VALUES(?,?,?,?,?,?,?)
                """, values).lastrowid
            result = self.db.execute("""
                UPDATE items SET kind=?,name=?,length=?,quantity=?,usage=?,comment=?,photo=?
                WHERE id=?
            """, (*values, item_id))
            if not result.rowcount:
                raise ValueError("Запись уже удалена.")
            return item_id

    def delete(self, item_id):
        with self.db:
            self.db.execute("DELETE FROM items WHERE id=?", (item_id,))

    def close(self):
        self.db.close()
