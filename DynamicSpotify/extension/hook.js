// Runs inside Spotify: copies the lyrics the player downloads when Lyrics is open.
(() => {
  const realFetch = window.fetch;
  window.fetch = async function (...args) {
    const response = await realFetch.apply(this, args);
    const url = String(args[0]?.url || args[0]);
    if (url.includes("/color-lyrics/") && response.ok) {
      response.clone().json().then(data => setTimeout(() => {
        const title = navigator.mediaSession.metadata?.title;
        const lyrics = data.lyrics;
        if (!title || !lyrics || lyrics.syncType === "UNSYNCED") return;
        const lines = lyrics.lines.map(l => [Number(l.startTimeMs) / 1000, l.words]);
        window.postMessage({ islandLyrics: { title, lines } }, location.origin);
      }, 1500)).catch(() => {});
    }
    return response;
  };
})();
