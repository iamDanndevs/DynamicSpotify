"""Spotify Island for Windows. Click to open, right-click to quit."""
import asyncio, ctypes, json, math, os, re, socket, sys, threading, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QColor, QFont, QFontMetricsF, QImage, QPen, QCursor, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget, QMenu

S = dict(title="", artist="", playing=False, pos=0.0, dur=0.0, stamp=time.time(), art=b"", lyrics=[])
FONT = "Plus Jakarta Sans"
LOOP, SESSION = asyncio.new_event_loop(), None
SPOT = {}                      # title -> Spotify's own timed lines
ALIVE = 0.0                    # visible until this time; the extension keeps renewing it
HERE = os.path.dirname(os.path.abspath(__file__))
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

def listen(server):
    """The Brave extension reports here whether open.spotify.com is open."""
    global ALIVE
    while True:
        conn, _ = server.accept()
        try:
            with conn:
                conn.settimeout(3)
                data = conn.recv(65536)
                while b"\r\n\r\n" not in data:
                    data += conn.recv(65536) or b"\r\n\r\n"
                head, body = data.split(b"\r\n\r\n", 1)
                size = re.search(rb"(?i)content-length: *(\d+)", head)
                while size and len(body) < int(size[1]) < 500_000:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    body += chunk
                ALIVE = 0 if b"/closed" in head else time.time() + 90
                if head.startswith(b"POST /lyrics") and b"chrome-extension://" in head:
                    song = json.loads(body)
                    SPOT[song["title"]] = [(float(t), str(w)) for t, w in song["lines"]]
                conn.sendall(b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
        except (OSError, ValueError, KeyError) as error:
            print(error)

def autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            exe = sys.executable.replace("python.exe", "pythonw.exe")
            winreg.SetValueEx(key, "SpotifyIsland", 0, winreg.REG_SZ, f'"{exe}" "{os.path.abspath(__file__)}"')
        else:
            winreg.DeleteValue(key, "SpotifyIsland")

def fetch_lyrics(title, artist, length):
    """Time-synced lyrics from lrclib.net (free, no account)."""
    try:
        url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"track_name": title, "artist_name": artist})
        req = urllib.request.Request(url, headers={"User-Agent": "SpotifyIsland/1.0"})
        hits = json.load(urllib.request.urlopen(req, timeout=8))
        for hit in sorted(hits, key=lambda h: abs((h.get("duration") or 0) - length)):
            if hit.get("syncedLyrics"):
                found = re.findall(r"\[(\d+):([\d.]+)\] ?(.*)", hit["syncedLyrics"])
                if S["title"] == title:
                    S["lyrics"] = [(int(m)*60 + float(s), text) for m, s, text in found]
                return
    except Exception:
        pass

async def watch():
    """Poll the Windows media session (what the volume flyout shows)."""
    global SESSION
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    from winrt.windows.storage.streams import Buffer, InputStreamOptions
    manager = await Manager.request_async()
    key, ticks = None, 0
    while True:
        try:
            found = [s for s in manager.get_sessions() if "spotify" in s.source_app_user_model_id.lower()]
            SESSION = found[0] if found else manager.get_current_session()
            if SESSION:
                info = await SESSION.try_get_media_properties_async()
                line = SESSION.get_timeline_properties()
                playing = int(SESSION.get_playback_info().playback_status) == 4
                pos = line.position.total_seconds()
                if playing:
                    pos += max(0, (datetime.now(timezone.utc) - line.last_updated_time).total_seconds())
                S.update(playing=playing, pos=pos, dur=line.end_time.total_seconds(), stamp=time.time())
                new = (info.title, info.artist)
                if new != key:
                    key, ticks = new, 6
                    S.update(title=info.title, artist=info.artist, lyrics=[], art=b"")
                    threading.Thread(target=fetch_lyrics, args=(*new, line.end_time.total_seconds()), daemon=True).start()
                if ticks and info.thumbnail:          # the cover can arrive late
                    ticks -= 1
                    stream = await info.thumbnail.open_read_async()
                    buf = Buffer(stream.size)
                    await stream.read_async(buf, buf.capacity, InputStreamOptions.READ_AHEAD)
                    S["art"] = bytes(memoryview(buf))[:buf.length]
        except Exception as error:
            print(error)
        await asyncio.sleep(.5)

def command(name, *args):
    async def go():
        if SESSION:
            await getattr(SESSION, name)(*args)
    asyncio.run_coroutine_threadsafe(go(), LOOP)

COLS, ROWS, PLACE = 9, 6, os.path.join(HERE, "position.json")

class Grid(QWidget):
    """Click-through overlay showing where the island can land."""
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.points, self.target = [], None

    def paintEvent(self, _):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        for point in self.points:
            chosen = point == self.target
            q.setPen(QPen(QColor(160, 100, 255, 255 if chosen else 110), 2))
            q.setBrush(QColor(160, 100, 255, 90 if chosen else 30))
            x, y = point[0] - self.x(), point[1] - self.y()
            w, h = (144, 36) if chosen else (44, 14)
            q.drawRoundedRect(QRectF(x - w/2, y + 18 - h/2, w, h), h/2, h/2)

class Island(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.p, self.t, self.opened, self.away, self.offset = 0.0, 0.0, False, 0.0, 0.0
        self.page, self.liked, self.art_raw, self.art = 0, set(), None, QImage()
        screen = QApplication.primaryScreen().geometry()
        self.screen_area, self.grid = screen, Grid()
        self.press, self.dragging = None, False
        try:
            with open(PLACE) as file:
                fx, fy = json.load(file)
        except (OSError, ValueError):
            fx, fy = .5, 0
        self.goal = self.snap(screen.left() + fx*screen.width(), screen.top() + fy*screen.height())
        self.cx, self.cy = map(float, self.goal)
        self.setGeometry(round(self.cx) - 252, round(self.cy), 504, 194)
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
            self.start_drag()
        if not self.dragging:
            k = 1 - math.exp(-14*dt)                 # smooth glide, about 0.3 s
            self.cx += (self.goal[0] - self.cx)*k
            self.cy += (self.goal[1] - self.cy)*k
        self.move(round(self.cx) - 252, round(self.cy))
        w, h = 144 + 332*self.p, 36 + 158*self.p     # 144x36 -> 476x194
        inside = QRectF(self.x() + 252 - w/2, self.y(), w, h).contains(QPointF(QCursor.pos()))
        self.away = 0 if inside else self.away + dt
        if self.away > 1.2:                          # closes itself after the mouse leaves
            self.opened = False
        self.t = max(0, min(1, self.t + (dt if self.opened else -dt) / .45))
        self.p = self.t*self.t*(3 - 2*self.t)        # ease in and out, 0.45 s
        if sys.platform == "win32" and now - self.raised > .4:
            self.raised = now                        # stay above full-screen windows
            flags = 0x0001 | 0x0002 | 0x0010         # keep size, position and focus
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(int(self.winId())), ctypes.c_void_p(-1), 0, 0, 0, 0, flags)
        if S["art"] != self.art_raw:
            self.art_raw, self.art = S["art"], QImage.fromData(S["art"])
        self.update()

    def points(self):
        a = self.screen_area
        left, right = a.left() + 252, a.left() + a.width() - 252
        top, bottom = a.top(), a.top() + a.height() - 194
        return [(round(left + (right - left)*c/(COLS - 1)), round(top + (bottom - top)*r/(ROWS - 1)))
                for c in range(COLS) for r in range(ROWS)]

    def snap(self, x, y):
        return min(self.points(), key=lambda p: (p[0] - x)**2 + (p[1] - y)**2)

    def start_drag(self):
        self.dragging, self.opened = True, False
        self.grid.points = self.points()
        self.grid.setGeometry(self.screen_area)
        self.grid.show()
        self.raise_()

    def mouseMoveEvent(self, e):
        if not self.press:
            return
        start, origin, _ = self.press
        delta = e.globalPosition() - start
        if not self.dragging and delta.manhattanLength() > 8:
            self.start_drag()
        if self.dragging:
            a = self.screen_area
            self.cx = max(a.left() + 252, min(origin[0] + delta.x(), a.left() + a.width() - 252))
            self.cy = max(a.top(), min(origin[1] + delta.y(), a.top() + a.height() - 194))
            self.grid.target = self.snap(self.cx, self.cy)
            self.grid.update()

    def mouseReleaseEvent(self, e):
        if not self.press:
            return
        click, dragged = self.press[2], self.dragging
        self.press, self.dragging = None, False
        if not dragged:
            self.click(click)
            return
        self.grid.hide()
        self.goal = self.snap(self.cx, self.cy)
        a = self.screen_area
        try:
            with open(PLACE, "w") as file:
                json.dump([(self.goal[0] - a.left()) / a.width(), (self.goal[1] - a.top()) / a.height()], file)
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
        p = self.p
        w, h = 144 + 332*p, 36 + 158*p
        r, f = 18 + 14*p, 10 + 4*p
        q.translate(252 - w/2, 0)
        if self.y() > self.screen_area.top() + 2:
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(0, 0, w, h), r, r)
        else:
            shape = QPainterPath(QPointF(-f, 0))          # flared notch, flush with screen top
            shape.quadTo(0, 0, 0, f)
            shape.lineTo(0, h - r)
            shape.quadTo(0, h, r, h)
            shape.lineTo(w - r, h)
            shape.quadTo(w, h, w, h - r)
            shape.lineTo(w, f)
            shape.quadTo(w, 0, w + f, 0)
            shape.closeSubpath()
        q.fillPath(shape, QColor("#08080a"))
        q.setClipPath(shape)
        if p < .5:                                    # collapsed
            q.setOpacity(1 - p*2)
            self.cover(q, 8, 6, 25, 6)
            self.bars(q, w - 32, 24, 12)
            return
        q.setOpacity((p - .5)*2)
        q.translate((w - 476)/2, 0)
        pos, dur = self.position(), S["dur"]
        self.cover(q, 18, 18, 70, 14)
        self.text(q, 103, 40, 310, S["title"] or "Nothing playing", 17, "white", QFont.DemiBold)
        self.text(q, 103, 59, 310, S["artist"], 15, "#9a9a9f", QFont.Medium)
        spot = SPOT.get(S["title"])
        lines = spot or S["lyrics"]
        i = sum(t <= pos + self.offset for t, _ in lines) - 1
        if i >= 0:
            start, words = lines[i]
            end = lines[i+1][0] if i+1 < len(lines) else start + 5
            sing = min(end - start, max(2.0, len(words)*.13))   # estimated singing time
            done = 1 if spot else max(0, min(1, (pos + self.offset - start) / max(.1, sing)))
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
            menu.addAction("Quit", QApplication.quit)
            menu.addAction("Stop starting with Windows", lambda: autostart(False))
            menu.exec(e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton:
            self.press = (e.globalPosition(), (self.cx, self.cy), e.position())
            self.pressed_at = time.monotonic()

    def click(self, point):
        if not self.opened:
            self.opened = True
            return
        if self.p < .9:
            return
        x = point.x() - 14
        y = point.y()
        if 100 <= y <= 120 and 60 <= x <= 412 and self.page == 0 and S["dur"]:
            seek = (x - 60)/352 * S["dur"]
            S.update(pos=seek, stamp=time.time())
            command("try_change_playback_position_async", int(seek*10_000_000))
        elif 122 <= y <= 170:
            if 20 <= x <= 60: self.liked ^= {S["title"]}
            elif 170 <= x <= 208: command("try_skip_previous_async")
            elif 212 <= x <= 262: command("try_toggle_play_pause_async")
            elif 270 <= x <= 306: command("try_skip_next_async")
            elif 415 <= x <= 458: self.page ^= 1
        elif y > 172:
            self.page ^= 1
        elif y < 95:
            self.opened = False

if __name__ == "__main__":
    server = socket.socket()
    try:
        server.bind(("127.0.0.1", 48651))            # also prevents a second copy
    except OSError:
        sys.exit()
    server.listen()
    if "--install" in sys.argv:
        autostart(True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    fid = QFontDatabase.addApplicationFont(os.path.join(HERE, "font.ttf"))
    if fid >= 0:
        FONT = QFontDatabase.applicationFontFamilies(fid)[0]
    threading.Thread(target=listen, args=(server,), daemon=True).start()
    threading.Thread(target=lambda: LOOP.run_until_complete(watch()), daemon=True).start()
    island = Island()
    sys.exit(app.exec())
