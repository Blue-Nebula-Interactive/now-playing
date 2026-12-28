"""Song cache paging. Run in the container: docker compose exec nowplaying python -m unittest"""
import json
import tempfile
import unittest
from contextlib import closing

import server


class Paging(unittest.TestCase):
    def test_pages(self):
        with tempfile.TemporaryDirectory() as server.DATA:
            self.assertEqual(server.cached_songs()["pages"], 1)  # empty cache
            count = server.PAGE_SIZE * 2 + 1
            with closing(server.wave_db()) as db, db:
                db.executemany("INSERT INTO waves (key, bins, updated) VALUES (?, '[1]', ?)",
                               [(json.dumps([str(i), "", 60]), i) for i in range(count)])
            pages = [server.cached_songs(p) for p in (1, 2, 3)]
            self.assertEqual([s["title"] for p in pages for s in p["songs"]], [str(i) for i in reversed(range(count))])
            self.assertEqual([len(p["songs"]) for p in pages], [server.PAGE_SIZE, server.PAGE_SIZE, 1])
            self.assertEqual(server.cached_songs(99), pages[2])
            self.assertEqual(server.cached_songs(-1), pages[0])
