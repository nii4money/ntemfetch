document.getElementById("go").addEventListener("click", async () => {
  const url = document.getElementById("url").value.trim();
  const msg = document.getElementById("msg");
  try {
    const res = await fetch("http://127.0.0.1:8765/add", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });
    msg.textContent = res.ok ? "Sent to NtemFetch. Download started." : "NtemFetch rejected that link.";
  } catch (e) {
    msg.textContent = "Open the NtemFetch desktop app first.";
  }
});
