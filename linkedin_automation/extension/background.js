chrome.action.onClicked.addListener((tab) => {
  if (!tab?.id) return;
  if (!/^https:\/\/(www\.)?linkedin\.com\//.test(tab.url || "")) return;

  chrome.tabs.sendMessage(tab.id, { type: "OPEN_SIDEBAR" }, () => {
    if (chrome.runtime.lastError) {
      chrome.scripting.executeScript(
        {
          target: { tabId: tab.id },
          files: ["content.js"]
        },
        () => {
          if (chrome.runtime.lastError) return;
          chrome.tabs.sendMessage(tab.id, { type: "OPEN_SIDEBAR" });
        }
      );
    }
  });
});
