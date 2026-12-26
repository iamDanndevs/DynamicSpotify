// Passes messages between the Spotify page (page.js) and background.js.
window.addEventListener("message", e => {
  if (e.source === window && e.data?.from === "dsi-page")
    chrome.runtime.sendMessage({ type: "state", state: e.data.state }).catch(() => {});
});

// leaving or reloading the page hides the island right away
addEventListener("pagehide", () => chrome.runtime.sendMessage({ type: "closed" }).catch(() => {}));

(async () => {
  while (chrome.runtime?.id) {          // stops when the extension is reloaded
    let answer = null;
    try { answer = await chrome.runtime.sendMessage({ type: "wait" }); } catch {}
    if (!answer) await new Promise(done => setTimeout(done, 2000));
    else if (answer.command)
      window.postMessage({ from: "dsi-app", ...answer }, location.origin);
  }
})();
