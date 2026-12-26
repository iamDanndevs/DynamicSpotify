"""Spotify Island for Windows. Click to open, right-click to quit."""
import ctypes, json, math, os, re, sys, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QColor, QFont, QFontMetricsF, QImage, QPen, QTransform, QCursor, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget, QMenu

S = dict(key="", title="", artist="", playing=False, pos=0.0, dur=0.0, stamp=time.time(), art=b"", lyrics=[])
FONT = "Plus Jakarta Sans"
SPOT = {}                      # song key -> Spotify's own timed lines
TAB = None                     # the Spotify tab the island follows
COMMANDS, NEWS = [], threading.Condition()
ALIVE = 0.0                    # visible until this time; the extension keeps renewing it
HERE = os.path.dirname(os.path.abspath(__file__))
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

def fetch_art(key, url):
    try:
        if url.startswith("https://"):
            data = urllib.request.urlopen(url, timeout=8).read(5_000_000)
            if S["key"] == key:
                S["art"] = data
    except Exception as error:
        print(error)

def update(data):
    """One report from the Spotify tab."""
    global TAB, ALIVE
    now = time.time()
    # with two Spotify tabs, stay on one until another is the one playing
    if data["tab"] != TAB and not data["playing"] and now - S["stamp"] < 3:
        return
    if data["tab"] != TAB and S["playing"] and now - S["stamp"] < 3:
        return
    TAB, ALIVE = data["tab"], now + 90
    key = data["key"]
    if key != S["key"]:
        S.update(key=key, title=data["title"], artist=data["artist"], lyrics=[], art=b"", asked=False)
        threading.Thread(target=fetch_art, args=(key, data["art"]), daemon=True).start()
    S.update(playing=data["playing"], pos=float(data["pos"]), dur=float(data["dur"]), stamp=now)
    if data["lines"]:
        SPOT[key] = [(float(t), str(w)) for t, w in data["lines"]]
    elif not S["asked"] and S["dur"]:                # backup while Spotify has none
        S["asked"] = True
        threading.Thread(target=fetch_lyrics, args=(key, S["title"], S["artist"], S["dur"]), daemon=True).start()

class Handler(BaseHTTPRequestHandler):
    """Talks to the extension. Web pages are refused."""
    def do_POST(self):
        global ALIVE
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not self.headers.get("Origin", "").startswith("chrome-extension://") or not 0 < size < 500_000:
                return self.send_error(403)
            data = json.loads(self.rfile.read(size))
            answer = {}
            if self.path == "/state":
                update(data)
            elif self.path == "/closed" and data["tab"] == TAB:
                ALIVE = 0
            elif self.path == "/command":
                answer = next_command(data["tab"])
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(error)

    def log_message(self, *args):                    # pythonw has no console
        pass

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False                      # also prevents a second copy

def next_command(tab):
    """Wait up to 20 s for a button press meant for this tab."""
    with NEWS:
        NEWS.wait_for(lambda: COMMANDS and tab == TAB, timeout=20)
        if not COMMANDS or tab != TAB:
            return {}
        sent, name, value = COMMANDS.pop(0)
        return {"command": name, "value": value} if time.time() - sent < 3 else {}

def autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            exe = sys.executable.replace("python.exe", "pythonw.exe")
            winreg.SetValueEx(key, "SpotifyIsland", 0, winreg.REG_SZ, f'"{exe}" "{os.path.abspath(__file__)}"')
        else:
            winreg.DeleteValue(key, "SpotifyIsland")

def fetch_lyrics(key, title, artist, length):
    """Backup: time-synced lyrics from lrclib.net (free, no account)."""
    try:
        url = "https://lrclib.net/api/search?" + urllib.parse.urlencode(
            {"track_name": title, "artist_name": artist.split(",")[0]})
        req = urllib.request.Request(url, headers={"User-Agent": "SpotifyIsland/1.0"})
        hits = json.load(urllib.request.urlopen(req, timeout=8))
        for hit in sorted(hits, key=lambda h: abs((h.get("duration") or 0) - length)):
            # a different length means a different version, so its timing is wrong
            if hit.get("syncedLyrics") and abs((hit.get("duration") or 0) - length) <= 3:
                found = re.findall(r"\[(\d+):([\d.]+)\] ?(.*)", hit["syncedLyrics"])
                if S["key"] == key:
                    S["lyrics"] = [(int(m)*60 + float(s), text) for m, s, text in found]
                return
    except Exception as error:
        print(error)

def command(name, value=None):
    with NEWS:
        COMMANDS[:] = COMMANDS[-4:] + [(time.time(), name, value)]
        NEWS.notify_all()

PLACE = os.path.join(HERE, "position.json")

class Island(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.p, self.t, self.opened, self.away, self.offset = 0.0, 0.0, False, 0.0, 0.0
        self.page, self.liked, self.art_raw, self.art = 0, set(), None, QImage()
        screen = QApplication.primaryScreen().geometry()
        self.screen_area = screen
        self.press, self.dragging = None, False
        self.song, self.along = "", .5
        try:
            with open(PLACE) as file:
                self.edge, along = json.load(file)
            along = float(along)
            assert self.edge in ("top", "left", "right")
        except (OSError, ValueError, TypeError, AssertionError):
            self.edge, along = "top", .5
        self.along = along
        self.goal = self.dock(self.edge, along)
        self.cx, self.cy = self.goal
        self.v = 0.0 if self.edge == "top" else 1.0    # 1 = standing upright
        self.rect_now = self.shape_rect()
        self.setGeometry(screen.x(), screen.y(), 504, 222)
        self.last, self.raised = time.monotonic(), 0.0
        self.timer = QTimer(self, timeout=self.tick)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.start(8)

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(now - self.last, .05), now
        visible = time.time() < ALIVE
        if visible != self.isVisible():
            self.setVisible(visible)
        if not visible:
            self.opened = False
            return
        if self.press and not self.dragging and now - self.pressed_at > .3:
            self.dragging, self.opened = True, False
        k = 1 - math.exp(-14*dt)                     # smooth glide, also between edges
        self.cx += (self.goal[0] - self.cx)*k
        self.cy += (self.goal[1] - self.cy)*k
        self.v += ((self.edge != "top") - self.v)*k
        self.rect_now = r = self.shape_rect()
        a = self.screen_area
        self.move(round(max(a.x(), min(r.center().x() - 252, a.x() + a.width() - 504))),
                  round(max(a.y(), min(r.center().y() - 111, a.y() + a.height() - 222))))
        inside = r.contains(QPointF(QCursor.pos()))
        self.away = 0 if inside else self.away + dt
        if self.away > 1.2:                          # closes itself after the mouse leaves
            self.opened = False
        self.t = max(0, min(1, self.t + (dt if self.opened else -dt) / .45))
        self.p = self.t*self.t*(3 - 2*self.t)        # ease in and out, 0.45 s
        if sys.platform == "win32" and now - self.raised > .4:
            self.raised = now                        # stay above full-screen windows
            flags = 0x0001 | 0x0002 | 0x0010         # keep size, position and focus
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(int(self.winId())), ctypes.c_void_p(-1), 0, 0, 0, 0, flags)
        if S["key"] != self.song:
            self.song, self.offset = S["key"], 0.0    # a timing nudge is for one song only
        if S["art"] != self.art_raw:
            self.art_raw, self.art = S["art"], QImage.fromData(S["art"])
        self.update()

    def dock(self, edge, along):
        """Centre of the small island; along = 0..1 along that edge."""
        a = self.screen_area
        if edge == "top":
            return (a.x() + 72 + along*(a.width() - 144), a.y() + 18)
        x = a.x() + 18 if edge == "left" else a.x() + a.width() - 18
        return (x, a.y() + 72 + along*(a.height() - 144))

    def nearest(self, x, y):
        """Closest spot on the top, left or right edge; near a corner it snaps in."""
        a = self.screen_area
        near = {"top": y - a.y(), "left": x - a.x(), "right": a.x() + a.width() - x}
        edge = min(near, key=near.get)
        if edge == "top":
            along = (x - a.x() - 72) / (a.width() - 144)
        else:
            along = (y - a.y() - 72) / (a.height() - 144)
        along = max(0, min(along, 1))
        along = 0 if along < .06 else 1 if along > .94 and edge == "top" else along
        return edge, along

    def shape_rect(self):
        a, p, v = self.screen_area, self.p, self.v
        small_w, small_h = 144 - 108*v, 36 + 108*v   # side: the same notch upright
        w, h = small_w + (476 - small_w)*p, small_h + (194 - small_h)*p
        x = max(a.x(), min(self.cx - w/2, a.x() + a.width() - w))
        y = max(a.y(), min(self.cy - h/2, a.y() + a.height() - h))
        return QRectF(x, y, w, h)

    def mouseMoveEvent(self, e):
        if not self.press:
            return
        pos = e.globalPosition()
        if not self.dragging and (pos - self.press[0]).manhattanLength() > 8:
            self.dragging, self.opened = True, False
        if self.dragging:
            self.edge, along = self.nearest(pos.x(), pos.y())
            self.goal = self.dock(self.edge, along)
            self.along = along

    def mouseReleaseEvent(self, e):
        if not self.press:
            return
        click, dragged = self.press[2], self.dragging
        self.press, self.dragging = None, False
        if not dragged:
            self.click(click)
            return
        try:
            with open(PLACE, "w") as file:
                json.dump([self.edge, self.along], file)
        except OSError as error:
            print(error)

    def wheelEvent(self, e):                         # scroll: nudge lyric timing
        self.offset += .25 if e.angleDelta().y() > 0 else -.25

    def position(self):
        pos = S["pos"] + (time.time() - S["stamp"] if S["playing"] else 0)
        return max(0, min(pos, S["dur"] or pos))

    def text(self, q, x, y, width, value, size, color, weight=QFont.Normal):
        font = QFont()
        font.setFamilies([FONT, "Segoe UI"])
        font.setPixelSize(size)
        font.setWeight(weight)
        if hasattr(font, "setVariableAxis"):
            font.setVariableAxis(QFont.Tag("wght"), float(weight.value))
        q.setFont(font)
        q.setPen(QColor(color))
        value = QFontMetricsF(font).elidedText(value, Qt.ElideRight, width)
        q.drawText(QPointF(x, y), value)
        return QFontMetricsF(font).horizontalAdvance(value)

    def cover(self, q, x, y, size, radius):
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, size, size), radius, radius)
        q.save()
        q.setClipPath(path)
        q.fillPath(path, QColor("#333"))
        if not self.art.isNull():
            q.drawImage(QRectF(x, y, size, size), self.art)
        q.restore()

    def bars(self, q, x, bottom, height):
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("white"))
        for i in range(4):
            level = .25 + .75*abs(math.sin(time.time()*(3.1 + i*.9) + i*1.7)) if S["playing"] else .2
            h = max(3.5, height*level)
            q.drawRoundedRect(QRectF(x + i*5.2, bottom - h, 3.5, h), 1.7, 1.7)

    def icon(self, q, points):
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(*point)
        path.closeSubpath()
        q.drawPath(path)

    def paintEvent(self, _):
        q = QPainter(self)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p, box, a = self.p, self.rect_now, self.screen_area
        x0, y0, w, h = box.x() - self.x(), box.y() - self.y(), box.width(), box.height()
        r, f = 18 + 14*p, 10 + 4*p
        docked = {"top": box.y() - a.y(), "left": box.x() - a.x(),
                  "right": a.x() + a.width() - box.right()}[self.edge] < 2
        if docked:                                    # flared notch against that edge
            along, depth = (w, h) if self.edge == "top" else (h, w)
            shape = QPainterPath(QPointF(-f, 0))
            shape.quadTo(0, 0, 0, f)
            shape.lineTo(0, depth - r)
            shape.quadTo(0, depth, r, depth)
            shape.lineTo(along - r, depth)
            shape.quadTo(along, depth, along, depth - r)
            shape.lineTo(along, f)
            shape.quadTo(along, 0, along + f, 0)
            shape.closeSubpath()
            if self.edge == "left":
                shape = QTransform(0, 1, 1, 0, 0, 0).map(shape)
            elif self.edge == "right":
                shape = QTransform(0, 1, -1, 0, w, 0).map(shape)
        else:
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(0, 0, w, h), r, r)
        q.translate(x0, y0)
        q.fillPath(shape, QColor("#08080a"))
        q.setClipPath(shape)
        if p < .5:                                    # collapsed
            q.setOpacity(1 - p*2)
            if self.v > .5:
                self.cover(q, (w - 25)/2, 8, 25, 6)
                self.bars(q, (w - 19)/2, h - 14, 12)
            else:
                self.cover(q, 8, 6, 25, 6)
                self.bars(q, w - 32, 24, 12)
            return
        q.setOpacity((p - .5)*2)
        q.translate((w - 476)/2, 0)
        pos, dur = self.position(), S["dur"]
        self.cover(q, 18, 18, 70, 14)
        self.text(q, 103, 40, 310, S["title"] or "Nothing playing", 17, "white", QFont.DemiBold)
        self.text(q, 103, 59, 310, S["artist"], 15, "#9a9a9f", QFont.Medium)
        spot = SPOT.get(S["key"])
        lines = spot or S["lyrics"]
        i = sum(t <= pos + self.offset for t, _ in lines) - 1
        if i >= 0:
            start, words = lines[i]
            end = lines[i+1][0] if i+1 < len(lines) else start + 5
            sing = min(end - start, max(2.0, len(words)*.13))   # estimated singing time
            done = max(0, min(1, (pos + self.offset - start) / max(.1, sing)))
            words = words or "♪"
            width = self.text(q, 103, 79, 355, words, 14, "#77777c", QFont.DemiBold)
            q.save()                                  # karaoke wipe
            q.setClipRect(QRectF(103, 62, width*done, 24), Qt.IntersectClip)
            self.text(q, 103, 79, 355, words, 14, "white", QFont.DemiBold)
            q.restore()
        self.bars(q, 436, 34, 15)
        if self.page == 0:
            clock = lambda s: f"{int(s)//60}:{int(s)%60:02d}"
            self.text(q, 18, 114, 40, clock(pos), 13, "#9a9a9f", QFont.Medium)
            self.text(q, 425, 114, 45, "-" + clock(max(0, dur - pos)), 13, "#9a9a9f", QFont.Medium)
            q.setPen(Qt.NoPen)
            for width, color in ((352, "#3a3a3e"), (352*pos/dur if dur else 0, "white")):
                q.setBrush(QColor(color))
                q.drawRoundedRect(QRectF(60, 107, width, 4), 2, 2)
        else:                                         # page 2: upcoming lyrics
            for n, (_, words) in enumerate(lines[i+1:i+3]):
                self.text(q, 103, 100 + n*19, 355, words, 13, "#66666b", QFont.Medium)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("#f4f4f4"))
        q.drawEllipse(QPointF(237, 145), 25, 25)
        q.setBrush(QColor("#08080a"))
        if S["playing"]:
            q.drawRoundedRect(QRectF(229, 135, 5.5, 20), 2, 2)
            q.drawRoundedRect(QRectF(240, 135, 5.5, 20), 2, 2)
        else:
            self.icon(q, [(231, 134), (249, 145), (231, 156)])
        q.setBrush(QColor("white"))
        self.icon(q, [(195, 136), (182, 145), (195, 154)])          # previous
        q.drawRoundedRect(QRectF(178, 136, 4, 18), 2, 2)
        self.icon(q, [(280, 136), (293, 145), (280, 154)])          # next
        q.drawRoundedRect(QRectF(293, 136, 4, 18), 2, 2)
        liked = S["title"] in self.liked
        q.setPen(QPen(QColor("#1ed760" if liked else "#b8b8bc"), 2.2))
        q.setBrush(QColor("#1ed760") if liked else Qt.NoBrush)
        heart = QPainterPath(QPointF(40, 154))
        heart.cubicTo(26, 145, 29, 135, 35, 137)
        heart.cubicTo(38, 138, 40, 141, 40, 141)
        heart.cubicTo(40, 141, 42, 138, 45, 137)
        heart.cubicTo(51, 135, 54, 145, 40, 154)
        q.drawPath(heart)
        q.setBrush(Qt.NoBrush)                                      # lyrics bubble
        q.setPen(QPen(QColor("#b8b8bc"), 2.2))
        q.drawRoundedRect(QRectF(427, 137, 18, 14), 4, 4)
        q.drawLine(432, 151, 432, 155)
        q.drawLine(432, 155, 437, 151)
        q.drawPoint(433, 144)
        q.drawPoint(439, 144)
        q.setPen(Qt.NoPen)
        for n, x in enumerate((227, 246)):
            q.setBrush(QColor("white" if n == self.page else "#55555a"))
            q.drawRoundedRect(QRectF(x, 178, 15 if n == self.page else 5, 4), 2, 2)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            menu = QMenu()
            source = "Spotify" if S["key"] in SPOT else "LRCLIB" if S["lyrics"] else "none"
            menu.addAction(f"Lyrics: {source}").setEnabled(False)
            menu.addAction("Quit", QApplication.quit)
            menu.addAction("Stop starting with Windows", lambda: autostart(False))
            menu.exec(e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton:
            self.press = (e.globalPosition(), None, e.globalPosition())
            self.pressed_at = time.monotonic()

    def click(self, point):
        if not self.opened:
            self.opened = True
            return
        if self.p < .9:
            return
        x = point.x() - self.rect_now.x() - (self.rect_now.width() - 476)/2
        y = point.y() - self.rect_now.y()
        if 100 <= y <= 120 and 60 <= x <= 412 and self.page == 0 and S["dur"]:
            seek = (x - 60)/352 * S["dur"]
            S.update(pos=seek, stamp=time.time())
            command("seek", seek)
        elif 122 <= y <= 170:
            if 20 <= x <= 60: self.liked ^= {S["title"]}
            elif 170 <= x <= 208: command("prev")
            elif 212 <= x <= 262: command("toggle")
            elif 270 <= x <= 306: command("next")
            elif 415 <= x <= 458: self.page ^= 1
        elif y > 172:
            self.page ^= 1
        elif y < 95:
            self.opened = False

if __name__ == "__main__":
    try:
        server = Server(("127.0.0.1", 48651), Handler)
    except OSError:
        sys.exit()
    if "--install" in sys.argv:
        autostart(True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    fid = QFontDatabase.addApplicationFont(os.path.join(HERE, "font.ttf"))
    if fid >= 0:
        FONT = QFontDatabase.applicationFontFamilies(fid)[0]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    island = Island()
    sys.exit(app.exec())
