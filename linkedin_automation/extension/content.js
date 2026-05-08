const DEFAULT_MESSAGE_TEMPLATE =
  "Hi {{name}}, I noticed you are working at {{company}}. I would love to connect with you.";
const AUTOMATION_REQUEST_EVENT = "linkedinMessengerAutomationRequest";
const AUTOMATION_RESPONSE_EVENT = "linkedinMessengerAutomationResponse";
const AUTOMATION_STATUS_ATTR = "data-linkedin-messenger-automation-status";
const OPEN_SIDEBAR_EVENT = "linkedinMessengerOpenSidebar";

setAutomationStatus("content_script_loaded");
try {
  initializeSidebarUi();
} catch (error) {
  console.warn("LinkedIn Messenger sidebar UI failed to initialize:", error);
}

if (globalThis.chrome?.runtime?.onMessage) {
  chrome.runtime.onMessage.addListener((request, _sender, sendResponse) => {
    try {
      if (request.type === "GET_PROFILE_DATA") {
        sendResponse({ ok: true, data: getProfileData() });
        return;
      }

      if (request.type === "OPEN_SIDEBAR") {
        initializeSidebarUi();
        window.dispatchEvent(new CustomEvent(OPEN_SIDEBAR_EVENT));
        return sendResponse({ ok: true });
      }

      if (request.type === "FILL_MESSAGE") {
        fillMessageBoxAsync(request.payload?.message || "")
          .then(sendResponse)
          .catch((err) =>
            sendResponse({ ok: false, error: String(err?.message || err) })
          );
        return true;
      }

      if (request.type === "SEND_MESSAGE") {
        const message = request.payload?.message || "";
        fillMessageBoxAsync(message)
          .then((fillResult) => {
            if (!fillResult.ok) return sendResponse(fillResult);
            return sendResponse(clickSendButton());
          })
          .catch((err) =>
            sendResponse({ ok: false, error: String(err?.message || err) })
          );
        return true;
      }
    } catch (error) {
      return sendResponse({ ok: false, error: String(error.message || error) });
    }
  });
}

async function getProfileDataWithAutoLoad() {
  const first = getProfileData();
  if (isGoodProfileData(first)) return first;

  await waitMs(350);
  return getProfileData();
}

function isGoodProfileData(data) {
  const link = cleanText(data?.profileLink || "");
  const name = cleanText(data?.name || "");
  return Boolean(link && name);
}

function waitMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

window.addEventListener(AUTOMATION_REQUEST_EVENT, (event) => {
  setAutomationStatus("automation_request_received");
  const request = parseAutomationDetail(event.detail);
  if (!request?.id) {
    setAutomationStatus("automation_bad_request");
    return;
  }

  runAutomationRequest(request)
    .then((result) => sendAutomationResponse(request.id, result))
    .catch((err) =>
      sendAutomationResponse(request.id, {
        ok: false,
        error: String(err?.message || err)
      })
    );
});

function setAutomationStatus(status) {
  document.documentElement.setAttribute(AUTOMATION_STATUS_ATTR, status);
}

function parseAutomationDetail(detail) {
  if (typeof detail === "string") {
    try {
      return JSON.parse(detail);
    } catch (_e) {
      return null;
    }
  }
  return detail || null;
}

async function runAutomationRequest(request) {
  setAutomationStatus("automation_fetching_profile");
  const profile = await getProfileDataWithAutoLoad();
  const message = buildMessageFromTemplate(
    request.template || DEFAULT_MESSAGE_TEMPLATE,
    profile
  );
  const action = request.action === "fill" ? "fill" : "send";

  setAutomationStatus("automation_filling_message");
  const fillResult = await fillMessageBoxAsync(message);
  if (!fillResult.ok) {
    setAutomationStatus("automation_fill_failed");
    return fillResult;
  }
  setAutomationStatus("automation_message_filled");

  if (action === "send") {
    setAutomationStatus("automation_clicking_send");
    const sendResult = clickSendButton();
    if (!sendResult.ok) {
      setAutomationStatus("automation_send_failed");
      return sendResult;
    }
    setAutomationStatus("automation_message_sent");
  } else {
    setAutomationStatus("automation_complete_fill");
  }

  return {
    ok: true,
    action,
    data: {
      name: profile.name || "",
      company: profile.company || "",
      message
    }
  };
}

function sendAutomationResponse(id, result) {
  if (result?.ok) {
    setAutomationStatus(`automation_response_ok_${result.action || "done"}`);
  }
  window.dispatchEvent(
    new CustomEvent(AUTOMATION_RESPONSE_EVENT, {
      detail: JSON.stringify({ id, ...result })
    })
  );
}

function initializeSidebarUi() {
  // Remove any existing host so updated extension code remounts the sidebar (LinkedIn SPA
  // otherwise keeps the first injected shadow DOM forever).
  document.getElementById("linkedin-messenger-sidebar-host")?.remove();

  const mount = () => {
    if (!document.body) return;
    if (document.getElementById("linkedin-messenger-sidebar-host")) return;

    const host = document.createElement("div");
    host.id = "linkedin-messenger-sidebar-host";
    document.body.appendChild(host);

    const shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = `
      <style>
        :host {
          all: initial;
          color-scheme: light;
          font-family: Arial, Helvetica, sans-serif;
        }

        * {
          box-sizing: border-box;
        }

        .launcher {
          position: fixed;
          top: 150px;
          right: 0;
          z-index: 2147483646;
          width: 54px;
          height: 64px;
          border: 0;
          border-radius: 10px 0 0 10px;
          background: #2f2c28;
          color: #dfff00;
          box-shadow: 0 8px 22px rgba(0, 0, 0, 0.24);
          cursor: pointer;
          display: grid;
          place-items: center;
        }
  
        .launcher-mark {
          width: 30px;
          height: 30px;
          border-radius: 50%;
          border: 3px solid #dfff00;
          display: grid;
          place-items: center;
          font-size: 12px;
          font-weight: 800;
          letter-spacing: 0;
        }

        .panel {
          position: fixed;
          top: 0;
          right: 0;
          z-index: 2147483647;
          width: min(322px, calc(100vw - 22px));
          height: 100vh;
          background: #f7f5f1;
          border-left: 1px solid #cfc8bf;
          box-shadow: -14px 0 36px rgba(0, 0, 0, 0.28);
          transform: translateX(105%);
          transition: transform 180ms ease;
          display: flex;
          flex-direction: column;
        }

        .panel.is-open {
          transform: translateX(0);
        }

        .topbar {
          height: 48px;
          background: #3a3835;
          color: #fff;
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 0 12px;
          flex: 0 0 auto;
        }

        .brand-mark {
          width: 22px;
          height: 22px;
          border-radius: 5px;
          background: #dfff00;
          color: #25231f;
          display: grid;
          place-items: center;
          font-size: 11px;
          font-weight: 800;
        }

        .brand {
          flex: 1;
          font-size: 15px;
          font-weight: 700;
          letter-spacing: 0;
        }

        .icon-button {
          width: 34px;
          height: 34px;
          border: 0;
          border-radius: 8px;
          background: transparent;
          color: inherit;
          cursor: pointer;
          font-size: 22px;
          line-height: 1;
        }

        .icon-button:hover {
          background: rgba(255, 255, 255, 0.12);
        }

        .body {
          overflow: auto;
          padding: 16px;
        }

        .fetch-card {
          display: block;
          padding: 14px;
          background: #fff;
          border-radius: 8px;
          box-shadow: 0 10px 24px rgba(0, 0, 0, 0.1);
          margin-bottom: 18px;
        }

        .fields {
          display: grid;
          gap: 10px;
        }

        .field {
          display: grid;
          gap: 5px;
        }

        .field label {
          color: #4a453e;
          font-size: 12px;
          font-weight: 800;
        }

        .field input {
          width: 100%;
          min-height: 36px;
          border: 1px solid #d6d1ca;
          border-radius: 7px;
          background: #fafafa;
          color: #1d1d1d;
          padding: 8px 10px;
          font: 13px/1.35 Arial, Helvetica, sans-serif;
          outline: none;
        }

        .csv-button {
          width: 100%;
          min-height: 44px;
          border: 1px solid #0a66c2;
          border-radius: 8px;
          background: #0a66c2;
          color: #fff;
          cursor: pointer;
          font-size: 15px;
          font-weight: 800;
          margin-top: 14px;
        }

        .csv-button.is-added {
          border-color: #1f8f4d;
          background: #1f8f4d;
        }

        .section {
          border-top: 1px solid #ece6dc;
          padding: 16px 0;
        }

        .section-title {
          font-size: 18px;
          font-weight: 800;
          color: #171717;
          margin: 0 0 10px;
        }

        textarea {
          width: 100%;
          min-height: 116px;
          resize: vertical;
          border: 1px solid #d6d1ca;
          border-radius: 8px;
          background: #fff;
          color: #1d1d1d;
          padding: 12px;
          font: 14px/1.45 Arial, Helvetica, sans-serif;
          outline: none;
        }

        textarea:focus {
          border-color: #0a66c2;
          box-shadow: 0 0 0 2px rgba(10, 102, 194, 0.14);
        }

        .primary-row {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 10px;
          margin-top: 12px;
        }

        .primary,
        .secondary {
          min-height: 42px;
          border-radius: 8px;
          cursor: pointer;
          font-size: 14px;
          font-weight: 800;
        }

        .primary {
          border: 1px solid #0a66c2;
          background: #0a66c2;
          color: #fff;
        }

        .secondary {
          border: 1px solid #c9c2ba;
          background: #fff;
          color: #25211d;
        }

        .status {
          min-height: 38px;
          margin-top: 12px;
          color: #4b463f;
          font-size: 13px;
          line-height: 1.35;
        }

        @media (max-width: 520px) {
          .launcher {
            top: 116px;
            width: 48px;
            height: 58px;
          }

          .body {
            padding: 12px;
          }
        }
      </style>

      <button class="launcher" type="button" aria-label="Open LinkedIn Messenger sidebar">
        <span class="launcher-mark">LM</span>
      </button>

      <aside class="panel" aria-label="LinkedIn Messenger sidebar">
        <header class="topbar">
          <span class="brand-mark">LM</span>
          <span class="brand">LinkedIn Messenger</span>
          <button class="icon-button refresh" type="button" aria-label="Refresh profile data">R</button>
          <button class="icon-button close" type="button" aria-label="Close sidebar">x</button>
        </header>

        <div class="body">
          <div class="person-pane">
            <section class="fetch-card">
              <div class="fields">
                <div class="field">
                  <label for="lm-profile-link">Detect profile URL (readonly)</label>
                  <input id="lm-profile-link" data-field="profileLink" readonly />
                </div>
              </div>
              <button class="csv-button" type="button">Add to CSV</button>
            </section>

            <section class="section">
              <h2 class="section-title">Message</h2>
              <textarea data-field="template"></textarea>
              <div class="primary-row">
                <button class="secondary fill-button" type="button">Fill Message</button>
                <button class="primary send-button" type="button">Send Message</button>
              </div>
              <div class="status" data-field="status"></div>
            </section>
          </div>

        </div>
      </aside>
    `;

    const panel = shadow.querySelector(".panel");
    const launcher = shadow.querySelector(".launcher");
    const closeButton = shadow.querySelector(".close");
    const refreshButtons = shadow.querySelectorAll(".refresh");
    const addCsvButton = shadow.querySelector(".csv-button");
    const fillButtons = shadow.querySelectorAll(".fill-button");
    const sendButtons = shadow.querySelectorAll(".send-button");
    const templateField = shadow.querySelector('[data-field="template"]');
    const statusField = shadow.querySelector('[data-field="status"]');

    if (!templateField || !statusField) {
      console.warn("LinkedIn Messenger sidebar fields were not found.");
      return;
    }

    templateField.value = DEFAULT_MESSAGE_TEMPLATE;

    const setStatus = (message) => {
      statusField.textContent = message || "";
    };

    const renderProfile = async () => {
      const profile = await getProfileDataWithAutoLoad();
      addCsvButton.textContent = "Add to CSV";
      addCsvButton.classList.remove("is-added");
      addCsvButton.disabled = false;
      shadow.querySelector('[data-field="profileLink"]').value = profile.profileLink || "";
      return profile;
    };

    const buildSidebarMessage = async () =>
      buildMessageFromTemplate(templateField.value, await renderProfile());

    const runFill = async () => {
      setStatus("Filling message...");
      const result = await fillMessageBoxAsync(await buildSidebarMessage());
      setStatus(result.ok ? "Message filled." : result.error);
    };

    const runSend = async () => {
      setStatus("Sending message...");
      const fillResult = await fillMessageBoxAsync(await buildSidebarMessage());
      if (!fillResult.ok) {
        setStatus(fillResult.error);
        return;
      }

      const sendResult = clickSendButton();
      setStatus(sendResult.ok ? "Message sent." : sendResult.error);
    };

    launcher.addEventListener("click", async () => {
      await renderProfile();
      panel.classList.add("is-open");
    });
    window.addEventListener(OPEN_SIDEBAR_EVENT, async () => {
      await renderProfile();
      panel.classList.add("is-open");
    });
    closeButton.addEventListener("click", () => panel.classList.remove("is-open"));

    for (const button of refreshButtons) {
      button.addEventListener("click", async () => {
        await renderProfile();
        setStatus("Profile URL refreshed.");
      });
    }

    addCsvButton.addEventListener("click", async () => {
      try {
        const profile = await renderProfile();
        setStatus("Choose input.csv to add this URL.");
        const result = await addProfileToCsvFile(profile);
        addCsvButton.textContent = "Added";
        addCsvButton.classList.add("is-added");
        addCsvButton.disabled = true;
        setStatus(
          result.duplicate
            ? "URL already exists in CSV."
            : "URL added to CSV."
        );
      } catch (error) {
        setStatus(String(error?.message || error));
      }
    });

    for (const button of fillButtons) {
      button.addEventListener("click", runFill);
    }

    for (const button of sendButtons) {
      button.addEventListener("click", runSend);
    }

    void renderProfile();
  };

  if (document.body) {
    mount();
  } else {
    document.addEventListener("DOMContentLoaded", mount, { once: true });
  }
}

function buildMessageFromTemplate(template, profile) {
  const name = profile.name || "there";
  const company = profile?.company || "your company";
  return String(template || "")
    .replaceAll("{{name}}", name)
    .replaceAll("{{company}}", company);
}

const CSV_SCHEMA_HEADERS = ["URLs"];

function normalizeProfileUrlKey(href) {
  return cleanCsvValue(href || "").replace(/\/$/, "").toLowerCase();
}

function isLinkedInProfileUrlCell(value) {
  const s = cleanCsvValue(value || "");
  if (!s || /^urls?$/i.test(s)) return false;
  return /^https?:\/\/([\w.-]+\.)?linkedin\.com\/in\//i.test(s);
}

/**
 * Rebuild URL-only rows from parsed CSV: use the first column when it is a LinkedIn /in/ URL.
 * Ignores old wide headers and extra columns so the file is always rewritten as a single column.
 */
function collectProfileUrlRowsFromParsed(parsed) {
  const byKey = new Map();
  for (const row of parsed) {
    const first = row[0];
    if (!isLinkedInProfileUrlCell(first)) continue;
    const url = cleanCsvValue(first);
    const key = normalizeProfileUrlKey(url);
    if (!byKey.has(key)) byKey.set(key, [url]);
  }
  return Array.from(byKey.values());
}

async function addProfileToCsvFile(profile) {
  if (!window.showOpenFilePicker) {
    throw new Error("Your Chrome does not support direct file editing from this page.");
  }

  const fileHandle = await getCsvFileHandle();

  const file = await fileHandle.getFile();
  const existingText = await file.text();
  const parsed = parseCsv(existingText);
  const profileLink = cleanCsvValue(profile.profileLink || "");
  if (!profileLink) {
    throw new Error("No profile URL found for this page.");
  }

  const urlRows = collectProfileUrlRowsFromParsed(parsed);
  const keys = new Set(urlRows.map((r) => normalizeProfileUrlKey(r[0])));
  const pk = normalizeProfileUrlKey(profileLink);
  const duplicate = keys.has(pk);

  if (!duplicate) {
    urlRows.push([profileLink]);
  }

  const rows = [CSV_SCHEMA_HEADERS.slice(), ...urlRows];

  const writable = await fileHandle.createWritable();
  await writable.write(formatCsv(rows));
  await writable.close();
  return { duplicate };
}

async function getCsvFileHandle() {
  const storedHandle = await getStoredCsvFileHandle();
  if (storedHandle && (await hasFilePermission(storedHandle))) {
    return storedHandle;
  }

  const [fileHandle] = await window.showOpenFilePicker({
    multiple: false,
    types: [
      {
        description: "CSV files",
        accept: { "text/csv": [".csv"] }
      }
    ],
    excludeAcceptAllOption: false
  });

  await storeCsvFileHandle(fileHandle);
  return fileHandle;
}

async function hasFilePermission(fileHandle) {
  const options = { mode: "readwrite" };
  if ((await fileHandle.queryPermission(options)) === "granted") {
    return true;
  }
  return (await fileHandle.requestPermission(options)) === "granted";
}

function getStoredCsvFileHandle() {
  return new Promise((resolve) => {
    const request = indexedDB.open("linkedin-messenger-files", 1);

    request.onupgradeneeded = () => {
      request.result.createObjectStore("handles");
    };

    request.onerror = () => resolve(null);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction("handles", "readonly");
      const getRequest = tx.objectStore("handles").get("inputCsv");

      getRequest.onerror = () => resolve(null);
      getRequest.onsuccess = () => resolve(getRequest.result || null);
    };
  });
}

function storeCsvFileHandle(fileHandle) {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("linkedin-messenger-files", 1);

    request.onupgradeneeded = () => {
      request.result.createObjectStore("handles");
    };

    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction("handles", "readwrite");
      tx.objectStore("handles").put(fileHandle, "inputCsv");
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    };
  });
}

function parseCsv(text) {
  const rows = [];
  let row = [];
  let value = "";
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    const next = text[i + 1];

    if (char === '"' && inQuotes && next === '"') {
      value += '"';
      i++;
    } else if (char === '"') {
      inQuotes = !inQuotes;
    } else if (char === "," && !inQuotes) {
      row.push(value);
      value = "";
    } else if ((char === "\n" || char === "\r") && !inQuotes) {
      if (char === "\r" && next === "\n") i++;
      row.push(value);
      if (row.some((cell) => cell !== "")) rows.push(row);
      row = [];
      value = "";
    } else {
      value += char;
    }
  }

  row.push(value);
  if (row.some((cell) => cell !== "")) rows.push(row);
  return rows;
}

function formatCsv(rows) {
  return rows
    .map((row) => row.map(formatCsvCell).join(","))
    .join("\r\n")
    .concat("\r\n");
}

function formatCsvCell(value) {
  const text = cleanCsvValue(value);
  if (/[",\r\n]/.test(text)) {
    return `"${text.replaceAll('"', '""')}"`;
  }
  return text;
}

function cleanCsvValue(value) {
  return String(value || "").trim();
}

function getProfileData() {
  return {
    profileLink: getProfileLink(),
    name: getNameFromProfile(),
    company: getCurrentCompany()
  };
}

function getProfileLink() {
  const url = new URL(window.location.href);
  url.search = "";
  url.hash = "";
  return url.href.replace(/\/$/, "");
}

function getNameFromProfile() {
  const selectors = [
    "h1.inline.t-24.v-align-middle.break-words",
    "h1.text-heading-xlarge",
    ".pv-text-details__left-panel h1"
  ];

  for (const selector of selectors) {
    const el = document.querySelector(selector);
    if (el?.textContent?.trim()) {
      return cleanText(el.textContent);
    }
  }

  return "";
}

function getCurrentCompany() {
  const fromAria = getCompanyFromCurrentCompanyButton();
  if (fromAria) return fromAria;

  const topCardText = document.querySelector(
    [
      "div.mt2.relative ul li:first-child .hoverable-link-text div[dir='ltr']",
      "div.mt2.relative ul li:first-child [class*='inline-show-more-text']",
      ".pv-text-details__right-panel li:first-child .hoverable-link-text div[dir='ltr']",
      ".top-card-layout__entity-info-container li:first-child .hoverable-link-text div[dir='ltr']"
    ].join(", ")
  );
  if (topCardText?.textContent?.trim()) {
    return cleanText(topCardText.textContent);
  }

  const experienceCompany = getCompanyFromExperience();
  if (experienceCompany) return experienceCompany;

  return "";
}

function getCompanyFromCurrentCompanyButton() {
  const buttons = document.querySelectorAll(
    'button[aria-label*="Current company"], button[aria-label*="current company"]'
  );

  for (const btn of buttons) {
    const label = btn.getAttribute("aria-label") || "";
    const parsed = parseCompanyFromCurrentCompanyAriaLabel(label);
    if (parsed) return cleanText(parsed);

    const inner =
      btn.querySelector(".hoverable-link-text div[dir='ltr']") ||
      btn.querySelector("[class*='inline-show-more-text']");
    if (inner?.textContent?.trim()) {
      return cleanText(inner.textContent);
    }
  }

  return "";
}

function parseCompanyFromCurrentCompanyAriaLabel(label) {
  const match = label.match(/current company:\s*(.*)/i);
  if (!match) return "";

  let rest = match[1].trim();
  const clickIdx = rest.search(/\sClick\b/i);
  if (clickIdx !== -1) {
    rest = rest.slice(0, clickIdx).trim();
  }
  rest = rest.replace(/\.{2,}$/, "").trim();
  return rest;
}

function getCompanyFromExperience() {
  const firstItem = document.querySelector(
    'a[data-field="experience_company_logo"]'
  );
  if (!firstItem) return "";

  const companyEl =
    firstItem.querySelector('.t-14.t-normal span[aria-hidden="true"]') ||
    firstItem.querySelector("span[aria-hidden='true']") ||
    firstItem.querySelector(".hoverable-link-text span, .hoverable-link-text div");

  return cleanText(companyEl?.innerText || companyEl?.textContent || "");
}

function cleanText(text) {
  return String(text || "").replace(/\s+/g, " ").trim();
}

function getMessageEditor() {
  const candidates = document.querySelectorAll(
    '.msg-form__contenteditable[contenteditable="true"], div.msg-form__contenteditable'
  );

  for (const el of candidates) {
    const r = el.getBoundingClientRect();
    const visible =
      r.width > 0 &&
      r.height > 0 &&
      r.bottom > 0 &&
      r.top < window.innerHeight + 200;
    if (visible) return el;
  }

  return document.querySelector("div[role='textbox'][contenteditable='true']");
}

async function fillMessageBoxAsync(message) {
  const result = fillMessageBox(message);
  if (!result.ok) return result;
  await new Promise((r) => requestAnimationFrame(r));
  return result;
}

function fillMessageBox(message) {
  if (!message.trim()) return { ok: false, error: "Message is empty." };

  const editor = getMessageEditor();
  if (!editor) {
    return {
      ok: false,
      error:
        "Message box not found. Open the LinkedIn message dialog on the profile page."
    };
  }

  activateEditor(editor);
  clearComposerWithExecCommand(editor);

  let ok = tryExecInsertText(editor, message);
  if (!ok || !(editor.textContent || "").trim()) {
    clearComposerWithExecCommand(editor);
    ok = insertTextCharByChar(editor, message);
  }

  if (!ok || !(editor.textContent || "").trim()) {
    clearComposerWithExecCommand(editor);
    tryPastePlainText(editor, message);
  }

  if (!(editor.textContent || "").trim()) {
    return {
      ok: false,
      error:
        "Could not insert text in a way LinkedIn recognizes. Click inside the message box once, then try Fill Message again."
    };
  }

  dispatchComposerInputEvents(editor, message);
  return { ok: true };
}

function activateEditor(editor) {
  const opts = { bubbles: true, cancelable: true, view: window };
  editor.dispatchEvent(new MouseEvent("mousedown", opts));
  editor.dispatchEvent(new MouseEvent("mouseup", opts));
  editor.dispatchEvent(new MouseEvent("click", opts));
  editor.focus();
}

function clearComposerWithExecCommand(editor) {
  editor.focus();
  placeCaretInside(editor, 0);
  try {
    document.execCommand("selectAll", false, null);
    document.execCommand("delete", false, null);
  } catch (_e) {
    // ignore
  }
}

function tryExecInsertText(editor, text) {
  editor.focus();
  placeCaretInside(editor, 0);
  try {
    return document.execCommand("insertText", false, text);
  } catch (_e) {
    return false;
  }
}

function insertTextCharByChar(editor, text) {
  editor.focus();
  placeCaretInside(editor, 0);
  try {
    for (let i = 0; i < text.length; i++) {
      document.execCommand("insertText", false, text[i]);
    }
    return true;
  } catch (_e) {
    return false;
  }
}

function placeCaretInside(root, childIndex) {
  const sel = window.getSelection();
  const range = document.createRange();
  if (root.childNodes.length > childIndex) {
    range.setStart(root.childNodes[childIndex], 0);
  } else {
    range.setStart(root, 0);
  }
  range.collapse(true);
  sel.removeAllRanges();
  sel.addRange(range);
}

function tryPastePlainText(editor, text) {
  try {
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/plain", text);
    editor.dispatchEvent(
      new ClipboardEvent("paste", {
        bubbles: true,
        cancelable: true,
        clipboardData: dataTransfer
      })
    );
  } catch (_e) {
    // ignore
  }
}

function dispatchComposerInputEvents(editor, data) {
  editor.dispatchEvent(
    new InputEvent("input", {
      bubbles: true,
      cancelable: true,
      inputType: "insertText",
      data
    })
  );
  editor.dispatchEvent(new Event("change", { bubbles: true }));
}

function clickSendButton() {
  const selectors = [
    "button.msg-form__send-button",
    "button.msg-form__send-btn",
    "button[type='submit'].msg-form__send-btn",
    "button[aria-label='Send now']",
    "button[aria-label*='Send']",
    "button:has(use[href*='send-privately'])",
    "button:has(svg[data-test-icon*='send'])"
  ];

  let sendBtn = null;
  for (const selector of selectors) {
    try {
      const candidates = document.querySelectorAll(selector);
      for (const button of candidates) {
        const rect = button.getBoundingClientRect();
        const visible = rect.width > 0 && rect.height > 0;
        if (visible && !button.disabled && button.getAttribute("aria-disabled") !== "true") {
          sendBtn = button;
          break;
        }
      }
      if (sendBtn) break;
    } catch (_e) {
      // Some older Chrome builds may not support :has(); keep trying other selectors.
    }
  }

  if (!sendBtn) {
    return { ok: false, error: "Send button not found." };
  }

  sendBtn.click();
  return { ok: true };
}
