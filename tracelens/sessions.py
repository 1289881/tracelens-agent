"""Loopback-only sessions and a separate operator credential for the local demo."""
from collections import OrderedDict
from http.cookies import SimpleCookie, CookieError
import secrets

from .desk import Desk


class Sessions:
    def __init__(self, db, queue, model=False, demo=True, graph=False):
        self.db, self.queue = db, queue
        self.model, self.demo, self.graph = model, demo, graph
        self.clients = OrderedDict()
        self.staff_key = secrets.token_urlsafe(12)

    def resolve(self, cookie):
        cookies = SimpleCookie()
        try:
            cookies.load(cookie or "")
        except CookieError:
            cookies.clear()
        item = cookies.get("tl_session")
        sid = item.value if item else ""
        if sid not in self.clients:
            sid = secrets.token_urlsafe(24)
            self.clients[sid] = Desk(self.db, owner=sid, queue=self.queue, model=self.model,
                                     demo=self.demo, graph=self.graph)
            if len(self.clients) > 64:
                self.clients.popitem(last=False)
        self.clients.move_to_end(sid)
        return sid, self.clients[sid]

    def handle(self, cookie, body):
        if not isinstance(body, dict):
            raise ValueError("需要 JSON 对象。")
        sid, desk = self.resolve(cookie)
        key = body.pop("operator", "")
        if not isinstance(key, str) or (key and not secrets.compare_digest(key.encode(), self.staff_key.encode())):
            raise ValueError("客服口令错误，请查看本地终端。")
        return sid, desk.dispatch(body, staff=bool(key))
