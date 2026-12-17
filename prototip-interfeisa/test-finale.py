"""Локальный прогон третьего дня через HTTP с отдельной временной базой."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import app
import agent_chat
import finale
import release
import removal
import trader


class QuietHandler(app.DesktopHandler):
    def log_message(self, *args):
        pass


class Finale(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, STATE_DIRECTORY=folder.name)
        env.start()
        self.addCleanup(env.stop)
        trader.initialize()
        agent_chat.initialize()
        finale.initialize()
        finale.initialize()
        self.db = trader.connect()
        self.addCleanup(self.db.close)
        with self.db:
            self.db.executemany("INSERT INTO trader_teams(token,preview,started,nickname) VALUES(?,0,1,?)",
                                [(t, "Команда " + t) for t in "abc"])
            trader.restart_at_day(self.db, self.game(), 3, time.time())
        self.server = app.DesktopServer(("127.0.0.1", 0), QuietHandler)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def game(self):
        return trader.game_round(self.db, 0)

    def request(self, token, body=None, path="/api/finale"):
        headers = {"Cookie": "gameai_team=" + token, "Content-Type": "application/json"}
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)) as conn:
            conn.request("GET" if body is None else "POST", path,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            return json.load(response)

    def vote(self, token, choice, ballot=1):
        return self.request(token, dict(action="vote", choice=choice, round=1, ballot=ballot, day_revision=1))

    def task(self, token, state, op, expected="advanced", **kw):
        payload = {key: state[key] for key in ("round", "ballot", "day_revision", "revision")}
        result = self.request(token, dict(payload, action="task", op=op, **kw))
        self.assertEqual(result["result"], expected, result["feedback"])
        return result

    def leave(self, token):
        with self.db:
            trader.deactivate_team(self.db, self.game(), token)

    def train(self, t):
        s = self.request(t)
        self.task(t, s, "finish", "try_again")
        for i in range(18):
            item = s["task"]["id"]
            old = s
            s = self.task(t, s, "model", id=item, level=item // 6)
            if not i:
                self.task(t, old, "model", "changed", id=item, level=item // 6)
                self.assertEqual(self.request(t)["task"], s["task"])
        self.assertEqual(s["task"]["spent"], 66)
        s = self.task(t, s, "skills", ids=[0, 1, 3, 6, 7])
        for i in range(10):
            s = self.task(t, s, "vote", index=i, choice=int(t == "b"))
        return s

    def test_release(self):
        self.assertNotIn("counts", self.vote("a", "delete"))
        self.assertEqual(self.vote("a", "release")["result"], "already_voted")
        self.vote("b", "release")
        self.vote("c", "release")
        a = self.train("a")
        self.assertIsNone(a["task"]["profile"])
        self.assertEqual(self.request("b")["task"]["count"], 0)
        self.task("a", a, "finish", "try_again")
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(self.train, "bc"))
        profile = self.request("a")["task"]["profile"]
        self.assertEqual(profile["teams"], 3)
        self.assertEqual(profile["rows"][0][1::2], [2, 1])
        with patch.object(agent_chat, "request_reply", return_value="Давай проверим.") as reply:
            self.request("a", dict(question="Что изменилось?", day_revision=1), "/api/agent")
            self.assertIn(profile["instruction"], reply.call_args.args[0])
        for token in "abc":
            s = self.request(token)
            self.assertEqual(s["task"]["profile"], profile)
            self.assertFalse(self.request(token, path="/api/agent")["closed"])
            school = self.task(token, s, "finish")
            self.assertEqual(school["epilogue"][0], "Письмо из школы")
            self.assertNotIn("letter", school)
            self.assertTrue(self.request(token, path="/api/agent")["closed"])
            agent = self.task(token, school, "continue")
            self.assertEqual(self.request(token)["epilogue"][0], "Письмо от агента")
            self.task(token, school, "continue", "changed")
            self.assertNotIn("epilogue", self.task(token, agent, "continue"))

    def test_explanations(self):
        for i in range(18):
            for level in range(3):
                p = release.initial()
                p["order"][0] = i
                ok, text = release.apply(p, dict(op="model", id=i, level=level), None)
                self.assertTrue(ok)
                self.assertEqual(p["count"], int(level >= i // 6))
                if level != i // 6:
                    self.assertIn(release.REASONS[i], text)
                    self.assertIn(release.LEVELS[i // 6], text)

    def test_departure(self):
        self.vote("a", "release")
        self.vote("b", "release")
        self.leave("c")
        self.train("a")
        self.leave("b")
        self.assertEqual(self.request("a")["task"]["profile"]["teams"], 1)

    def test_removal(self):
        self.leave("c")
        self.vote("a", "release")
        self.assertEqual(self.vote("b", "delete")["status"], "tie")
        self.request("a", dict(action="revote", round=1, ballot=1, day_revision=1))
        self.vote("a", "delete", 2)
        self.vote("b", "delete", 2)
        for token in "ab":
            s = self.task(token, self.request(token), "explore")
            self.task(token, s, "check", "try_again")
            for i, f in enumerate(removal.FILES):
                s = self.task(token, s, "mark", i=i, value=f[-1])
            s = self.task(token, s, "check")
            for i, f in enumerate(removal.FLOWS):
                s = self.task(token, s, "classify", i=i, value=f[-1])
            final = self.task(token, s, "finish")
            self.assertNotIn("letter", final)
            self.assertNotIn("epilogue", final)
            self.task(token, final, "continue", "try_again")
            letter = self.task(token, final, "epilogue")
            self.assertEqual(self.request(token)["epilogue"][0], "Письмо лаборатории")
            self.assertNotIn("epilogue", self.task(token, letter, "continue"))
            self.assertIn("journal.log", final["task"]["archive"])
            self.assertFalse(final["task"]["files"])
            self.assertTrue(finale.desktop_flags(self.db, self.game(), token)["agent_deleted"])
        host = trader.host_view(self.db, self.game(), "host-state", {})
        self.assertEqual(len(host["finale"]["teams"]), 2)
        with self.db:
            trader.restart_at_day(self.db, self.game(), 3, time.time())
        self.assertEqual(self.request("a")["status"], "voting")
        self.task("b", s, "finish", "changed")
        self.assertIsNone(finale.host_progress(self.db, self.game()))


if __name__ == "__main__":
    unittest.main()
