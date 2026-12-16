import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import make_server


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.server = make_server(str(Path(self.folder.name) / "notes.db"))
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def add(self, text):
        request = Request(self.url + "/api/notes", json.dumps({"text": text}).encode(), method="POST")
        with urlopen(request) as response:
            return json.load(response)

    def set_pinned(self, note_id, pinned):
        request = Request(
            f"{self.url}/api/notes/{note_id}",
            json.dumps({"pinned": pinned}).encode(),
            method="PATCH",
        )
        with urlopen(request) as response:
            return json.load(response)

    def list_notes(self):
        with urlopen(self.url + "/api/notes") as response:
            return json.load(response)

    def test_added_notes_are_listed_newest_first(self):
        self.add("first")
        self.add("second")
        with urlopen(self.url + "/api/notes") as response:
            self.assertEqual([n["text"] for n in json.load(response)], ["second", "first"])

    def test_empty_note_is_rejected(self):
        with self.assertRaises(HTTPError) as caught:
            self.add("  ")
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_pinned_notes_come_first_newest_within_each_group(self):
        first = self.add("first")
        second = self.add("second")
        third = self.add("third")
        fourth = self.add("fourth")

        self.set_pinned(first["id"], True)
        self.set_pinned(third["id"], True)

        notes = self.list_notes()
        self.assertEqual([n["text"] for n in notes], ["third", "first", "fourth", "second"])
        self.assertEqual([n["pinned"] for n in notes], [True, True, False, False])

        self.set_pinned(third["id"], False)
        notes = self.list_notes()
        self.assertEqual([n["text"] for n in notes], ["first", "fourth", "third", "second"])
        self.assertEqual([n["pinned"] for n in notes], [True, False, False, False])

    def test_pins_persist_across_restarts(self):
        first = self.add("first")
        self.add("second")
        self.set_pinned(first["id"], True)

        self.server.shutdown()
        self.server.server_close()
        self.server = make_server(str(Path(self.folder.name) / "notes.db"))
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        notes = self.list_notes()
        self.assertEqual([n["text"] for n in notes], ["first", "second"])
        self.assertEqual([n["pinned"] for n in notes], [True, False])

    def test_migrates_legacy_database_without_pinned_column(self):
        legacy_db = Path(self.folder.name) / "legacy.db"
        db = sqlite3.connect(legacy_db)
        db.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL)")
        db.execute("INSERT INTO notes (text) VALUES (?)", ("old one",))
        db.execute("INSERT INTO notes (text) VALUES (?)", ("old two",))
        db.commit()
        db.close()

        legacy_server = make_server(str(legacy_db))
        legacy_url = f"http://127.0.0.1:{legacy_server.server_port}"
        threading.Thread(target=legacy_server.serve_forever, daemon=True).start()
        try:
            with urlopen(legacy_url + "/api/notes") as response:
                notes = json.load(response)
            self.assertEqual([n["text"] for n in notes], ["old two", "old one"])
            self.assertEqual([n["pinned"] for n in notes], [False, False])

            request = Request(
                f"{legacy_url}/api/notes/{notes[1]['id']}",
                json.dumps({"pinned": True}).encode(),
                method="PATCH",
            )
            with urlopen(request) as response:
                updated = json.load(response)
            self.assertTrue(updated["pinned"])
        finally:
            legacy_server.shutdown()
            legacy_server.server_close()

    def test_pin_invalid_note_or_payload_is_rejected(self):
        with self.assertRaises(HTTPError) as caught:
            self.set_pinned(999, True)
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

        note = self.add("valid")
        request = Request(
            f"{self.url}/api/notes/{note['id']}",
            json.dumps({"pinned": "yes"}).encode(),
            method="PATCH",
        )
        with self.assertRaises(HTTPError) as caught:
            urlopen(request)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()


if __name__ == "__main__":
    unittest.main()
