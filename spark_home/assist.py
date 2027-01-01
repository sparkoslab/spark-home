"""Timers, alarms and the shopping list. Kept in one small SQLite file next to home.yaml; nothing is sent anywhere.

The bell rings in the browser, so a page has to be open somewhere at home: a wall screen, an old tablet, the kitchen laptop."""
import datetime
import sqlite3
import threading
import time

from .web import Error

RINGS = {"timer": 180, "alarm": 600}                         # seconds it rings before it gives up and says missed
LATE = 900                                                   # an alarm that was due while the app was off still rings this many seconds later
LONGEST = 366 * 86400                                        # a timer past a year is a typing mistake
SHAPE = """create table if not exists clock (id integer primary key, kind text not null, label text not null, due real, at text, days text not null default '', ringing real, missed integer not null default 0);
create table if not exists list (id integer primary key, text text not null, done integer not null default 0)"""
DEMO = (("Oat milk", 0), ("Coffee filters", 0), ("AA batteries", 0), ("Dish soap", 1))


def next_time(at, days, now):
    """The next moment the clock on the wall shows at, on one of these days (0 is Monday, none is any day)."""
    h, m = map(int, at.split(":"))
    today = datetime.datetime.fromtimestamp(now)
    for n in range(8):
        day = today.date() + datetime.timedelta(days=n)
        t = datetime.datetime.combine(day, datetime.time(h, m)).timestamp()
        if t > now and (not days or str(day.weekday()) in days):
            return t
    return None


class Assist:
    def __init__(self, path, changed, demo=False):
        self.path, self.changed, self.lock, self.stopped, self.wake = path, changed, threading.RLock(), threading.Event(), threading.Event()
        if not demo:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(":memory:" if demo else str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SHAPE)
        if demo:
            self.db.executemany("insert into list (text, done) values (?, ?)", DEMO)
            self.db.execute("insert into clock (kind, label, at, days, due) values ('alarm', 'Wake up', '06:45', '01234', ?)", (next_time("06:45", "01234", time.time()),))

    def begin(self):
        threading.Thread(target=self.tick, daemon=True).start()

    def stop(self):
        self.stopped.set()
        self.wake.set()

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # ---- the bell ----
    def tick(self):
        while not self.stopped.is_set():
            self.look(time.time())
            due = self.rows("select min(due) as t from clock where due is not null and ringing is null")[0]["t"]
            ringing = self.rows("select 1 from clock where ringing is not null")
            self.wake.wait(1 if ringing else max(0.05, min(30, (due or 1e12) - time.time())))      # at most 30 s, in case somebody sets the computer's clock
            self.wake.clear()

    def look(self, now):
        news = False
        with self.lock:
            for r in self.rows("select * from clock"):
                if r["ringing"] and now - r["ringing"] > RINGS[r["kind"]]:
                    self.over(r, now, missed=1)
                elif not r["ringing"] and r["due"] and r["due"] <= now:
                    if now - r["due"] > LATE:
                        self.over(r, now, missed=1)
                    else:
                        self.db.execute("update clock set ringing = ?, missed = 0 where id = ?", (now, r["id"]))
                else:
                    continue
                news = True
        if news:
            self.changed()

    def over(self, r, now, missed=0):
        """Done ringing. A timer goes away, a repeating alarm waits for its next day, any other alarm switches itself off."""
        if r["kind"] == "timer" and not missed:
            self.db.execute("delete from clock where id = ?", (r["id"],))
        else:
            self.db.execute("update clock set ringing = null, due = ?, missed = ? where id = ?", (next_time(r["at"], r["days"], now) if r["days"] else None, missed, r["id"]))

    # ---- what the page shows ----
    def view(self):
        return {"now": time.time(), "clock": self.rows("select id, kind, label, due, at, days, ringing is not null as ringing, missed from clock order by kind desc, due is null, due"),
                "list": self.rows("select id, text, done from list order by done, id")}

    # ---- orders ----
    def command(self, r):
        b, do = r.body, r.body.get("do")
        fn = {"timer": self.timer, "alarm": self.alarm, "stop": self.end, "snooze": self.snooze, "remove": self.remove, "switch": self.switch, "add": self.add, "tick": self.done, "clear": self.clear}.get(do) if isinstance(do, str) else None
        if not fn:
            raise Error(400, "do what?")
        with self.lock:
            fn(b)
        self.wake.set()
        self.changed()
        return self.view()

    @staticmethod
    def text(b, key, other=""):
        v = b.get(key, other)
        if not isinstance(v, str) or len(v) > 200 or not (v.strip() or other):
            raise Error(400, "that needs a few words")
        return v.strip() or other

    def one(self, b, table="clock"):
        id = b.get("id")
        got = self.rows("select * from %s where id = ?" % table, id) if type(id) is int else []
        if not got:
            raise Error(404, "that one is gone already")
        return got[0]

    def timer(self, b):
        s = b.get("seconds")
        if isinstance(s, bool) or not isinstance(s, (int, float)) or not 1 <= s <= LONGEST:
            raise Error(400, "how long should the timer run?")
        self.db.execute("insert into clock (kind, label, due) values ('timer', ?, ?)", (self.text(b, "label", "Timer"), time.time() + s))

    def alarm(self, b):
        at, days = b.get("at"), b.get("days") or []
        try:
            at = datetime.datetime.strptime(at, "%H:%M").strftime("%H:%M")
        except (ValueError, TypeError):
            raise Error(400, "when should it ring? Like 06:45") from None
        if not isinstance(days, list) or not all(type(d) is int and 0 <= d <= 6 for d in days):
            raise Error(400, "days go from 0, Monday, to 6, Sunday")
        days = "".join(str(d) for d in sorted(set(days)))
        self.db.execute("insert into clock (kind, label, at, days, due) values ('alarm', ?, ?, ?, ?)", (self.text(b, "label", "Alarm"), at, days, next_time(at, days, time.time())))

    def end(self, b):
        r = self.one(b)
        if r["ringing"]:
            self.over(r, time.time())

    def snooze(self, b):
        r = self.one(b)
        if r["ringing"]:
            self.db.execute("update clock set ringing = null, due = ? where id = ?", (time.time() + 540, r["id"]))

    def remove(self, b):
        self.db.execute("delete from clock where id = ?", (self.one(b)["id"],))

    def switch(self, b):
        r = self.one(b)
        if r["kind"] != "alarm" or not isinstance(b.get("on"), bool):
            raise Error(400, "on or off?")
        self.db.execute("update clock set ringing = null, missed = 0, due = ? where id = ?", (next_time(r["at"], r["days"], time.time()) if b["on"] else None, r["id"]))

    def add(self, b):
        text = self.text(b, "text")
        same = [r for r in self.rows("select * from list") if r["text"].casefold() == text.casefold()]
        if same:                                             # milk twice is still milk
            self.db.execute("update list set done = 0 where id = ?", (same[0]["id"],))
        else:
            self.db.execute("insert into list (text) values (?)", (text,))

    def done(self, b):
        if not isinstance(b.get("done"), bool):
            raise Error(400, "done or not?")
        self.db.execute("update list set done = ? where id = ?", (int(b["done"]), self.one(b, "list")["id"]))

    def clear(self, b):
        self.db.execute("delete from list where done = 1")
