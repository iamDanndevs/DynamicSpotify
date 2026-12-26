// Only this worker talks to the app on 127.0.0.1.
const APP = "http://127.0.0.1:48651";

const post = (path, body) =>
  fetch(APP + path, { method: "POST", body: JSON.stringify(body) });

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const tab = sender.tab.id;
  if (msg.type === "state") {
    post("/state", { ...msg.state, tab }).catch(() => {});
    return;
  }
  if (msg.type === "closed") {
    post("/closed", { tab }).catch(() => {});
    return;
  }
  if (msg.type === "wait") {
    // The app holds this request open until you press a button on the island.
    post("/command", { tab })
      .then(r => r.json())
      .then(reply)
      .catch(() => reply(null));
    return true;
  }
});

chrome.tabs.onRemoved.addListener(tab => post("/closed", { tab }).catch(() => {}));
