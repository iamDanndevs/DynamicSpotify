const send = state => { try { chrome.runtime.sendMessage(state); } catch (e) {} };
send("open");
setInterval(() => send("open"), 2000);
addEventListener("pagehide", () => send("closed"));
addEventListener("pageshow", () => send("open"));
addEventListener("message", e => {
  if (e.source !== window || !e.data?.islandLyrics) return;
  try { chrome.runtime.sendMessage(e.data.islandLyrics); } catch (err) {}
});
