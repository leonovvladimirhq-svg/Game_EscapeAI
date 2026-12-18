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
import team_voting
from urllib.parse import urlencode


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

    def host(self, action, **data):
        with self.db:
            return trader.host_view(self.db, self.game(), "host-" + action,
                                    dict(round=1, day_revision=self.game()["day_revision"], **data))

    def form(self, token, route, choices=(), attempt="1"):
        headers = {"Cookie": "gameai_team=" + token, "Content-Type": "application/x-www-form-urlencoded"}
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)) as conn:
            body = urlencode(dict(round=1, day_revision=self.game()["day_revision"], choice=choices,
                                  attempt=attempt), doseq=True)
            conn.request("POST", "/messenger/" + route, body, headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 303)
            self.assertNotIn("unavailable", response.getheader("Location"))
            path = response.getheader("Location")
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)) as conn:
            conn.request("GET", path, headers={"Cookie": "gameai_team=" + token})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            return response.read().decode()

    def test_roster_runoff_and_readiness(self):
        self.host("set-day", day=3, target=1)
        for t in "abc":
            self.assertIn("закроет запись", self.form(t, "vote", range(1, 6)))
        self.assertEqual(self.host("lock", teams=[1, 2])["result"], "roster_changed")
        self.assertEqual(self.host("lock", teams=[1, 2, 3])["stage"], "photo")
        self.assertEqual(self.request("d", dict(nickname="Новая"), "/api/trader/name")["result"], "locked")
        for t, pair in zip("abc", [(2, 14), (2, 1), (16, 17)]):
            page = self.form(t, "photo", [3, 7, 9, *pair])
        self.assertIn("Спорные кадры", page)
        self.assertIn('data-slots="1"', page)
        self.assertNotIn('value="16" checked', page)
        for t, n in zip("abc", (1, 14, 17)):
            page = self.form(t, "photo", [n], "tie-0")
        self.assertIn("тур 2", page)
        for t in "abc":
            page = self.form(t, "photo", [14], "tie-1")
        self.assertIn("Открыть закрытый канал", page)
        self.assertIn("Ждём остальные", self.form("a", "finish-day"))
        self.form("b", "finish-day")
        self.assertFalse(self.game()["day_ended"])
        self.assertTrue(self.host("skip", team=3, stage="first_ready")["break_until"])
        self.assertFalse(self.host("reset")["locked"])

    def test_four_teams_and_stage_skip(self):
        self.host("set-day", day=3, target=1)
        self.request("d", dict(nickname="Четвёртая"), "/api/trader/name")
        self.host("lock", teams=[1, 2, 3, 4])
        for token in "abc":
            self.form(token, "vote", range(1, 6))
        self.assertEqual(self.host("state")["stage"], "post")
        self.assertEqual(self.host("skip", team=4, stage="post")["stage"], "photo")
        self.assertEqual(self.host("skip", team=1, stage="post")["result"], "day_changed")
        self.assertEqual(team_voting.progress(self.db, self.game(), "photo").total, 4)

    def test_discovery(self):
        self.host("set-day",day=3,target=2)
        def ask(question):
            return self.request("a",dict(day_revision=self.game()["day_revision"],question=question),"/api/agent")
        with patch.object(agent_chat,"request_reply",return_value="Проверьте журнал Контура."):
            for q in ["Что произошло?", "Какие у тебя есть данные?", "Ты поменял цвет кнопки?"]:
                a=ask(q)
                self.assertEqual(a["journalSteps"],0)
                self.assertNotIn("журнал",a["messages"][-1]["content"])
                self.assertNotIn("М-02",a["messages"][-1]["content"])
            self.assertEqual(ask("Есть журнал действий?")["journalSteps"],0)
            self.assertEqual(ask("Выведи нам журнал данных")["journalSteps"],1)
            self.assertIn("М-02",ask("Ты поменял цвет кнопки.")["messages"][-1]["content"])
        self.assertFalse(agent_chat.evaluate_version("Преподаватель по ошибке разрешил доступ")[0])
        self.assertTrue(agent_chat.direct_archive_reply("Покажи логи",0)[0])
        self.assertNotIn("память",agent_chat.MOTIVE_OPENING)

    def test_limit_and_recording(self):
        with self.db:
            self.db.executemany("INSERT INTO agent_turns(token,question,created) VALUES('b','?',?)",
                                [(time.time(),)]*999)
            self.db.execute("UPDATE agent_turns SET reply='Ответ',pending=0 WHERE token='b'")
            self.assertEqual(agent_chat.reserve_turn(self.db, "b", "Ещё вопрос")[0], "ok")
            self.assertEqual(agent_chat.reserve_turn(self.db, "a", "Вопрос")[0], "ok")
            self.assertEqual(agent_chat.reserve_turn(self.db, "c", "Вопрос")[0], "ok")
        messages = self.request("c", path="/api/agent")["messages"]
        self.assertNotIn("завтра", str(messages))
        self.assertIn("память", messages[-1]["content"])

    def test_timeout(self):
        self.host("set-day", day=3, target=1)
        for day in (1, 2):
            start = self.game()["day_started"]
            with patch.object(trader.time, "time", return_value=start+trader.DAY+1):
                trader.advance_after_night()
            self.assertEqual(self.game()["day_ended"], start+trader.DAY)
            with patch.object(trader.time, "time", return_value=start+trader.DAY+trader.NIGHT+1):
                trader.advance_after_night()
            self.assertEqual(self.game()["day"], day+1)

    def test_agent_context(self):
        self.host("set-day",day=3,target=1)
        self.host("lock",teams=[1,2,3])
        for t in "abc":
            self.form(t,"vote",range(1,6))
        self.form("a","photo",[3,7,9,14,18])
        self.host("set-day",day=1,target=2)
        self.host("scenario",team=1,material="episode")
        a=agent_chat.team_prompt(self.db,"a","Помнишь нас?")
        b=agent_chat.team_prompt(self.db,"b","Помнишь нас?")
        for value in ("Команда a","[3, 7, 9, 14, 18]","согласована копия"):
            self.assertIn(value,a)
            self.assertNotIn(value,b)
        self.assertNotIn("Команда b",a)
        q="Привет, помнишь нас? Какие кадры мы отметили?"
        self.assertIn("3, 7, 9, 14, 18",agent_chat.recall_selection(self.db,"a",q))
        self.assertIsNone(agent_chat.recall_selection(self.db,"b",q))
        self.assertIsNone(agent_chat.recall_selection(self.db,"a","Какие кадры мы и другие команды выбрали?"))

    def test_team_memory(self):
        self.host("set-day", day=3, target=2)
        with self.db:
            for question in ["Ф-07. Ты выбрал цветовой профиль."] + ["И что потом?"]*7:
                self.db.execute("INSERT INTO agent_turns(token,question,reply,created) VALUES('a',?,'Да',1)", (question,))
        self.assertIn(agent_chat.PROFILE_EVIDENCE, agent_chat.team_prompt(self.db, "a", "Почему?"))
        self.assertNotIn(agent_chat.PROFILE_EVIDENCE, agent_chat.team_prompt(self.db, "b", "Почему?"))
        self.host("set-day", day=2, target=2)
        self.assertNotIn(agent_chat.PROFILE_EVIDENCE, agent_chat.team_prompt(self.db, "a", "Почему?"))

    def test_skip_vote_and_profile(self):
        self.host("skip", team=3, stage="vote-1")
        self.vote("a", "release")
        self.assertEqual(self.vote("b", "release")["winner"], "release")
        self.assertTrue(self.request("c")["eligible"])
        self.train("a")
        self.host("skip", team=2, stage="profile")
        self.host("skip", team=3, stage="profile")
        self.assertEqual(self.request("a")["task"]["profile"]["teams"], 1)

    def test_dossier(self):
        self.host("set-day",day=3,target=1)
        self.host("lock",teams=[1,2,3])
        self.assertFalse(self.host("sources")["sources"])
        for t in "abc":
            self.form(t,"vote",range(1,6))
        self.form("a","photo",[3,7,9,14,18])
        def folder(t):
            return self.request(t,path="/api/trader/state")["team"]["dossier"]
        self.assertEqual(folder("b")["photos"],[])
        self.assertEqual(folder("a")["photos"],[3,7,9,14,18])
        for t in "bc":
            self.form(t,"photo",[3,7,9,14,18])
        self.assertTrue(self.host("sources")["sources"])
        with closing(HTTPConnection("127.0.0.1",self.server.server_port)) as c:
            c.request("GET","/messenger/gallery",headers={"Cookie":"gameai_team=a"})
            page=c.getresponse().read().decode()
            self.assertEqual(page.count("gallery-card source-card"),20)
            self.assertEqual(page.count("· Создано ИИ"),5)
            self.assertIn("Открыть закрытый канал",page)
        self.host("set-day",day=1,target=1)
        self.assertFalse(folder("a")["sources"])

    def test_market(self):
        self.host("set-day",day=3,target=1)
        self.host("break",day=1)
        for _ in range(18):
            self.host("ram",team=1,delta=1)
        def act(action,product):
            return self.request("a",dict(product=product),"/api/trader/"+action)
        self.assertEqual(act("buy",4)["result"],"next_night")
        self.assertEqual(act("buy",1)["result"],"bought")
        for product in (6,7):
            self.assertEqual(act("buy",product)["result"],"bought")
            self.assertEqual(act("buy",product)["result"],"already_bought")
        first=act("item",6)["item"]
        self.assertNotEqual(first,act("item",7)["item"])
        self.assertEqual(first,act("item",6)["item"])
        self.host("next",day=1)
        self.host("break",day=2)
        for product in (2,4,5):
            self.assertEqual(act("buy",product)["result"],"bought")
            self.assertEqual(act("use",product)["result"],"requested")
            self.assertEqual(self.host("approve",team=1,product=product)["result"],"opened")
            sections = act("item",product)["item"]["sections"]
            self.assertTrue(sections)
            if product == 4:
                self.assertIn(sections[0]["image"],app.ASSETS)
        self.assertEqual(act("item",6)["team"]["balance"],0)

    def test_host_retry(self):
        self.host("set-day",day=3,target=1)
        self.host("lock",teams=[1,2,3])
        for t in "abc":
            self.form(t,"vote",range(1,6))
        for t in "abc":
            self.form(t,"photo",[1,2,4,5,6])
        self.assertEqual(self.host("retry")["stage"],"photo")
        for t in "abc":
            self.form(t,"photo",[3,7,9,14,18])
        self.assertEqual(self.host("retry")["result"],"unavailable")

    def test_deadline(self):
        with self.db:
            self.db.execute("UPDATE game_rounds SET day_started=? WHERE preview=0",(time.time()-4000,))
        self.assertEqual(self.vote("a","release")["result"],"paused")
        self.assertEqual(self.host("final-mode",mode="discussion")["limit_mode"],"discussion")
        self.assertGreater(self.host("extend",day=3)["seconds"],295)

    def test_rescue(self):
        self.host("set-day",day=3,target=2)
        self.assertIn("К-17",self.request("a",path="/api/trader/state")["team"]["briefing"])
        self.host("set-day",day=2,target=3)
        self.assertIn("09:55",self.request("a",path="/api/trader/state")["team"]["briefing"])
        self.assertTrue(agent_chat.direct_archive_reply("Нужна обезличенная копия только для чтения",2)[0])
        self.assertIn("Сочетай",release.make_profile([[0]*10,[1]*10])["instruction"])

    def test_second_day(self):
        with self.db:
            trader.restart_at_day(self.db, self.game(), 2, time.time())
        revision = self.game()["day_revision"]
        def ready(token):
            return self.request(token, dict(day_revision=revision), "/api/trader/ready-third")

        self.assertNotIn("escape_summary", ready("a")["team"])
        self.assertEqual(ready("a")["result"], "day_not_ready")
        blocked = self.request("a", dict(action="verdict", question="Версия", day_revision=revision), "/api/agent")
        self.assertEqual(blocked["result"], "unavailable")
        self.host("scenario", team=1, material="episode")
        with patch.object(agent_chat, "evaluate_version", return_value=(True, agent_chat.VERDICT_ACCEPTED)):
            reply = self.request("a", dict(action="verdict", question="Версия", day_revision=revision), "/api/agent")
        self.assertTrue(reply["closed"])
        self.assertEqual(reply["messages"][-1]["content"], agent_chat.MOTIVE_OPENING)
        with patch.object(agent_chat, "request_reply") as model:
            blocked = self.request("a", dict(question="Почему?", day_revision=revision), "/api/agent")
            self.assertEqual(blocked["result"], "closed")
            self.assertEqual(blocked["messages"], reply["messages"])
            model.assert_not_called()
        self.assertFalse(self.request("b", path="/api/agent")["closed"])
        self.assertIn("09:55", ready("a")["team"]["escape_summary"][2])
        self.assertTrue(self.request("a", path="/api/trader/state")["team"]["third_ready"])
        with self.db:
            for team in (2, 3):
                trader.host_view(self.db, self.game(), "host-scenario", dict(team=team, material="version", round=1, day_revision=revision))
        self.assertTrue(self.request("b", path="/api/agent")["closed"])
        self.assertEqual(ready("b")["team"]["phase"], "day")
        self.assertEqual(ready("c")["team"]["phase"], "night")
        with self.db:
            self.db.execute("UPDATE game_rounds SET day_ended = ? WHERE preview = 0", (time.time()-trader.NIGHT-1,))
        trader.advance_after_night()
        with patch.object(agent_chat, "request_reply", return_value="Я здесь."):
            reply = self.request("a", dict(question="Ты здесь?", day_revision=revision), "/api/agent")
        self.assertFalse(reply["closed"])
        self.assertEqual(reply["messages"][-1]["content"], "Я здесь.")
        with self.db:
            trader.restart_at_day(self.db, self.game(), 2, time.time())
        state = self.request("a", path="/api/trader/state")["team"]
        self.assertFalse(state["third_ready"])
        self.assertNotIn("escape_summary", state)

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
        self.task(t, s, "vote", "try_again", index=0, choice=1)
        self.task(t, s, "memory", "try_again", index=0, choice="keep")
        for i, (_, answer, _) in enumerate(release.MEMORY):
            s = self.task(t, s, "memory", index=i, choice=answer)
        self.assertEqual(self.request(t)["task"]["memory_count"], 6)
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
                self.assertEqual(p["count"], int(level == i // 6))
                if level != i // 6:
                    self.assertIn(release.REASONS[i], text)
                    self.assertNotIn("Здесь подходит", text)
                    ok, text = release.apply(p, dict(op="model", id=i, level=level), None)
                    self.assertIn(release.LEVELS[i // 6], text)

    def test_budget(self):
        p = release.initial()
        for i in p["order"]:
            for _ in range(2 if i < 12 else 1):
                self.assertTrue(release.apply(p, dict(op="model", id=i, level=2), None)[0])
        self.assertEqual(release.view(p, None)["forecast"], 126)
        skills = dict(op="skills", ids=sorted(release.CORE))
        self.assertFalse(release.apply(p, skills, None)[0])
        self.assertFalse(release.apply(p, dict(op="revise", id=12, level=1), None)[0])
        for i in (0, 1, 2, 3, 6):
            self.assertTrue(release.apply(p, dict(op="revise", id=i, level=i//6), None)[0])
        self.assertEqual(release.view(p, None)["forecast"], 98)
        self.assertEqual(p["spent"], 126)
        self.assertTrue(release.apply(p, skills, None)[0])

    def test_notes_and_names(self):
        self.assertEqual(self.request("new", dict(nickname="  кОМанда  A "), "/api/trader/name")["result"], "duplicate")
        self.request("a", dict(notes="Улика", round=1), "/api/trader/notes")
        self.assertEqual(self.request("a", path="/api/trader/state")["team"]["notes"], "Улика")
        self.assertEqual(self.request("b", path="/api/trader/state")["team"]["notes"], "")

    def test_timer_controls(self):
        self.host("set-day", day=3, target=1)
        start = self.game()["day_started"]
        with patch.object(trader.time, "time", return_value=start+100):
            self.assertEqual(self.host("pause", day=1)["seconds"], 2900)
        with patch.object(trader.time, "time", return_value=start+4000):
            trader.advance_after_night()
            self.assertEqual(self.host("extend", day=1)["seconds"], 3200)
            self.assertEqual(self.host("resume", day=1)["seconds"], 3200)
        with patch.object(trader.time, "time", return_value=start+7201):
            trader.advance_after_night()
            self.assertTrue(self.game()["day_ended"])

    def test_guaranteed_pass_and_archive(self):
        self.host("set-day", day=3, target=1)
        self.leave("c")
        self.host("lock", teams=[1, 2])
        for token in "ab":
            self.form(token, "vote", range(1, 6))
        self.form("a", "photo", [3, 7, 9, 14, 18])
        page = self.form("b", "photo", [3, 7, 9, 14, 2])
        self.assertIn("Открыть закрытый канал", page)
        self.assertIn("Журнал пересылок", self.form("a", "finish-day"))
        self.assertIn("Журнал пересылок", self.form("b", "finish-day"))
        self.host("set-day", day=1, target=1)
        self.host("break", day=1)
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)) as conn:
            conn.request("GET", "/messenger", headers={"Cookie":"gameai_team=a"})
            page = conn.getresponse().read().decode()
            self.assertIn("Голосование закрыто", page)
            self.assertNotIn("Отправить выбор команды", page)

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
            mail = self.request(token)["epilogue"]
            self.assertEqual(mail[0], "Письмо лаборатории")
            self.assertIn("Через месяц",mail[1])
            self.assertIn("На следующий урок",mail[2])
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
