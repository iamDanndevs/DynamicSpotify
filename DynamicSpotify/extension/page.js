// Runs inside open.spotify.com. Reads the song, the clock and Spotify's lyrics.
(() => {
  const $ = id => document.querySelector(`[data-testid="${id}"]`);
  const realFetch = window.fetch.bind(window);

  // ---- remember the headers the web player itself sends, to ask for lyrics ----
  // They stay inside this page: they are never sent to the app or anywhere else.
  const auth = {};
  let host = "https://spclient.wg.spotify.com";

  function remember(url, name, value) {
    let u;
    try { u = new URL(url, location.href); } catch { return; }
    if (!u.hostname.endsWith(".spotify.com")) return;
    if (/spclient/.test(u.hostname)) host = u.origin;
    name = name.toLowerCase();
    if (["authorization", "client-token", "spotify-app-version"].includes(name))
      auth[name] = value;
  }

  window.fetch = function (input, init) {
    try {
      const url = input instanceof Request ? input.url : String(input);
      const headers = new Headers(init?.headers || (input instanceof Request ? input.headers : {}));
      headers.forEach((value, name) => remember(url, name, value));
    } catch {}
    const request = realFetch(input, init);
    // also copy the lyrics the player downloads itself (when Lyrics is open)
    const found = String(input?.url || input).match(/\/color-lyrics\/v2\/track\/([A-Za-z0-9]{22})/);
    if (found) request.then(r => r.ok && keep(found[1], r.clone())).catch(() => {});
    return request;
  };
  const open = XMLHttpRequest.prototype.open;
  const setHeader = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.dsiUrl = url;
    return open.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.setRequestHeader = function (name, value) {
    remember(this.dsiUrl, name, value);
    return setHeader.call(this, name, value);
  };

  // ---- media controls Spotify registers (backup for the buttons) ----
  const handlers = {};
  if (navigator.mediaSession) {
    const set = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
    navigator.mediaSession.setActionHandler = (action, fn) => {
      handlers[action] = fn;
      return set(action, fn);
    };
  }

  // ---- Spotify lyrics ----
  const cache = new Map();              // track id -> {lines, retry}

  async function keep(id, response) {
    const { lyrics } = await response.json();
    if (lyrics?.syncType === "LINE_SYNCED")
      cache.set(id, { retry: Infinity,
        lines: lyrics.lines.map(l => [Number(l.startTimeMs) / 1000, l.words]) });
  }

  function loadLyrics(id) {
    const hit = cache.get(id);
    if (!id || !auth.authorization || (hit && (hit.lines || Date.now() < hit.retry))) return;
    const entry = { lines: null, retry: Infinity };
    cache.set(id, entry);
    realFetch(`${host}/color-lyrics/v2/track/${id}?format=json&vocalRemoval=false&market=from_token`,
              { headers: { ...auth, "app-platform": "WebPlayer", accept: "application/json" } })
      .then(async r => {
        if (r.status === 404) return;   // Spotify has no lyrics for this song
        if (!r.ok) throw new Error("lyrics " + r.status);
        await keep(id, r);
      })
      .catch(error => {
        entry.retry = Date.now() + 10000;
        console.warn("[DynamicSpotify]", error.message);
      });
  }

  // ---- what is playing ----
  function trackId() {
    for (const a of $("now-playing-widget")?.querySelectorAll("a[href]") || []) {
      let href = a.getAttribute("href");
      try { href = decodeURIComponent(href); } catch {}
      const found = href.match(/track[:/]([A-Za-z0-9]{22})/);
      if (found) return found[1];
    }
    return "";
  }

  const seconds = text => text.replace("-", "").split(":").reduce((t, n) => t * 60 + Number(n), 0);

  // Spotify's clock only shows whole seconds. The moment it changes tells us
  // the fraction, so the position is estimated and corrected on every change.
  let pos = 0, at = performance.now(), shown = -1, key = "", movedAt = 0, playing = false;

  function sample() {
    const meta = navigator.mediaSession?.metadata;
    const clock = $("playback-position");
    if (!meta || !clock) return;
    const now = performance.now();
    const value = seconds(clock.textContent);
    const id = trackId();
    const newKey = id || meta.title + "|" + meta.artist;
    const edge = value === shown + 1;
    if (value !== shown) movedAt = now;

    let guess = pos + (playing ? (now - at) / 1000 : 0);
    const state = navigator.mediaSession.playbackState;
    const isPlaying = state === "none" ? now - movedAt < 1600 : state === "playing";

    if (newKey !== key || Math.abs(guess - value) > 2) guess = value;   // new song or seek
    else if (edge && isPlaying) guess += (value - guess) * 0.5;
    else if (guess < value) guess = value;
    else if (guess > value + 1.5) guess = value + 1;

    [pos, at, shown, key, playing] = [guess, now, value, newKey, isPlaying];
    loadLyrics(id);

    const right = $("playback-duration")?.textContent || "0:00";
    const dur = right.startsWith("-") ? value + seconds(right) : seconds(right);
    window.postMessage({ from: "dsi-page", state: {
      key, title: meta.title, artist: meta.artist,
      art: meta.artwork?.[meta.artwork.length - 1]?.src || "",
      playing, pos, dur,
      lines: cache.get(id)?.lines || null,
    } }, location.origin);
  }

  let lastText = "";
  new MutationObserver(() => {
    const text = $("playback-position")?.textContent;
    if (text && text !== lastText) { lastText = text; sample(); }
  }).observe(document, { subtree: true, childList: true, characterData: true });
  setInterval(sample, 500);

  // ---- buttons pressed on the island ----
  function seek(to) {
    if (handlers.seekto) return handlers.seekto({ action: "seekto", seekTime: to });
    const bar = $("playback-progressbar") || $("progress-bar");
    const right = $("playback-duration")?.textContent || "";
    const dur = right.startsWith("-") ? shown + seconds(right) : seconds(right);
    if (!bar || !dur) return;
    const box = bar.getBoundingClientRect();
    const event = { bubbles: true, cancelable: true, button: 0, pointerId: 1,
                    clientX: box.left + box.width * to / dur, clientY: box.top + box.height / 2 };
    bar.dispatchEvent(new PointerEvent("pointerdown", { ...event, buttons: 1 }));
    bar.dispatchEvent(new MouseEvent("mousedown", { ...event, buttons: 1 }));
    bar.dispatchEvent(new PointerEvent("pointerup", event));
    bar.dispatchEvent(new MouseEvent("mouseup", event));
  }

  window.addEventListener("message", e => {
    if (e.source !== window || e.data?.from !== "dsi-app") return;
    const { command, value } = e.data;
    const press = (testid, action) => {
      const button = $(testid);
      if (button) button.click();
      else handlers[action]?.({ action });
    };
    if (command === "toggle") press("control-button-playpause", playing ? "pause" : "play");
    if (command === "next") press("control-button-skip-forward", "nexttrack");
    if (command === "prev") press("control-button-skip-back", "previoustrack");
    if (command === "seek") { seek(value); pos = value; at = performance.now(); }
  });
})();
