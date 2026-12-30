const BRIDGE = "http://127.0.0.1:8765/add";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "ntemfetch-link", title: "Download with NtemFetch",
    contexts: ["link", "video", "audio", "image"]
  });
});

async function send(url) {
  try {
    const res = await fetch(BRIDGE, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });
    if (!res.ok) throw new Error("bridge rejected the link");
    chrome.action.setBadgeText({ text: "OK" });
  } catch (e) {
    chrome.action.setBadgeText({ text: "!" });
    chrome.action.setTitle({ title: "Open the NtemFetch app first, then try again" });
  }
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), 4000);
}

chrome.contextMenus.onClicked.addListener((info) => {
  const url = info.linkUrl || info.srcUrl;
  if (url) send(url);
});
