import json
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


if __name__ == "__main__":
    unittest.main()
