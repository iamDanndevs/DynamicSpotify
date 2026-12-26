chrome.runtime.onMessage.addListener(message => {
  const url = "http://127.0.0.1:48651/";
  const request = typeof message === "string"
    ? fetch(url + message)
    : fetch(url + "lyrics", { method: "POST", body: JSON.stringify(message) });
  request.catch(() => {});
});
