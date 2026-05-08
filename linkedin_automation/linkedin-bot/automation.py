import time
import random
import os
import re
import subprocess
import uuid
import csv
import io
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ================= CONFIG ================= #

LINKEDIN_URL = "https://www.linkedin.com/"

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BOT_DIR)
CSV_PATH = os.path.join(BOT_DIR, "input.csv")
# Column order for input.csv
CSV_HEADERS = [
    "urls",
    "firstName",
    "lastaName",
    "CompanyName",
    "companyDomain",
    "jobTitle",
    "timeStamp",
    "status",
]
# Map canonical header -> acceptable alternate header names (case-insensitive match)
HEADER_ALIASES = {
    "urls": ("urls", "url", "URLs"),
    "firstName": ("firstName", "firsttName", "firstname"),
    "lastaName": ("lastaName", "lastName", "LastName", "lastname"),
    "CompanyName": ("CompanyName", "companyName", "companyname"),
    "companyDomain": ("companyDomain", "companydomain"),
    "jobTitle": ("jobTitle", "jobTital", "jobtitle"),
    "timeStamp": ("timeStamp", "timestamp"),
    "status": ("status",),
}
CHROME_PROFILE = os.path.join(os.getcwd(), "chrome_profile")
FIRST_LOGIN_FLAG = os.path.join(CHROME_PROFILE, "first_login_done.flag")
EXTENSION_PATH = os.path.join(PROJECT_DIR, "extension")
CONTENT_SCRIPT_PATH = os.path.join(EXTENSION_PATH, "content.js")

MESSAGE_TEMPLATE = (
    "Hi {{name}}, I noticed you are working at {{company}}. "
    "I would love to connect with you."
)
AUTOMATION_BUTTON = "send"  # use "fill" for Fill Message, "send" for Send Message

# ---- Qwen enrichment (tab 1: chat.qwen.ai search box → CSV; tab 2: LinkedIn messaging) ---- #
QWEN_ENABLED = os.environ.get("QWEN_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
)
QWEN_URL = os.environ.get("QWEN_URL", "https://chat.qwen.ai/")
QWEN_BATCH_SIZE = int(os.environ.get("QWEN_BATCH_SIZE", "5"))
# Main chat composer (Qwen Studio dropzone); override if UI shifts.
QWEN_COMPOSER_TEXTAREA_XPATH = os.environ.get(
    "QWEN_COMPOSER_TEXTAREA_XPATH",
    '//*[@id="dropzone-container"]/div[2]/div/div/div[2]/div/div/textarea',
)
QWEN_RESPONSE_TIMEOUT = float(os.environ.get("QWEN_RESPONSE_TIMEOUT", "120"))
# Consecutive polls with unchanged parseable CSV row before accepting reply (streaming UI).
QWEN_RESPONSE_STABLE_POLLS = int(os.environ.get("QWEN_RESPONSE_STABLE_POLLS", "3"))
QWEN_SKIP_IF_DETAILS_COMPLETE = os.environ.get("QWEN_SKIP_IF_DETAILS_COMPLETE", "true").strip().lower() in (
    "1",
    "true",
    "yes",
)

# ========================================== #

def log_step(message):
    print(message, flush=True)

def log_info(message):
    print(message, flush=True)

def log_error(message):
    print(f"[ERROR] {message}", flush=True)

def get_driver(first_time: bool):
    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={CHROME_PROFILE}")
    options.add_argument("--enable-extensions")
    options.add_argument(f"--disable-extensions-except={EXTENSION_PATH}")
    options.add_argument(f"--load-extension={EXTENSION_PATH}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    # stability fixes
    options.add_argument("--remote-debugging-port=9222")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")

    return webdriver.Chrome(options=options)

def human_pause(a=1.5, b=3):
    time.sleep(random.uniform(a, b))

def get_extension_status(driver):
    try:
        return driver.execute_script(
            "return document.documentElement.getAttribute('data-linkedin-messenger-automation-status') || '';"
        )
    except Exception as e:
        return f"status_read_error: {e}"

def wait_for_extension_ready(driver, timeout=10):
    end_time = time.time() + timeout

    while time.time() < end_time:
        status = get_extension_status(driver)
        if status:
            return True
        time.sleep(0.5)

    return False

def inject_content_script_fallback(driver):
    if not os.path.exists(CONTENT_SCRIPT_PATH):
        log_error(f"content.js not found: {CONTENT_SCRIPT_PATH}")
        return False

    with open(CONTENT_SCRIPT_PATH, "r", encoding="utf-8") as f:
        content_script = f.read()

    try:
        driver.execute_script(content_script)
    except Exception as e:
        log_error(f"Selenium direct injection failed: {e}")
        return False

    time.sleep(1)
    status = get_extension_status(driver)
    if status:
        log_info("Extension fallback loaded.")
        return True

    return False

def run_extension_automation(driver, action):
    payload = {
        "id": str(uuid.uuid4()),
        "action": action,
        "template": MESSAGE_TEMPLATE,
    }

    result = driver.execute_async_script(
        """
        const payload = arguments[0];
        const done = arguments[arguments.length - 1];
        const responseEvent = "linkedinMessengerAutomationResponse";
        const requestEvent = "linkedinMessengerAutomationRequest";

        const timeout = window.setTimeout(() => {
          window.removeEventListener(responseEvent, onResponse);
          done({ ok: false, error: "Extension automation timed out." });
        }, 15000);

        function onResponse(event) {
          let detail = event.detail;
          if (typeof detail === "string") {
            try {
              detail = JSON.parse(detail);
            } catch (error) {
              detail = { ok: false, error: String(error.message || error) };
            }
          }

          if (!detail || detail.id !== payload.id) return;
          window.clearTimeout(timeout);
          window.removeEventListener(responseEvent, onResponse);
          done(detail);
        }

        window.addEventListener(responseEvent, onResponse);
        window.dispatchEvent(
          new CustomEvent(requestEvent, { detail: JSON.stringify(payload) })
        );
        """,
        payload,
    )
    return result

def fill_message_button(driver):
    return run_extension_automation(driver, action="fill")

def send_message_button(driver):
    return run_extension_automation(driver, action="send")

def run_selected_extension_button(driver):
    if AUTOMATION_BUTTON == "fill":
        return fill_message_button(driver)

    if AUTOMATION_BUTTON == "send":
        return send_message_button(driver)

    return {
        "ok": False,
        "error": f'Invalid AUTOMATION_BUTTON "{AUTOMATION_BUTTON}". Use "fill" or "send".',
    }

def close_message_popups(driver, timeout=5):
    close_button_xpath = (
        "//div[contains(@class, 'msg-overlay-bubble-header__controls')]"
        "//button[.//*[name()='use' and contains(@href, 'close-small')] "
        "or .//*[contains(@class, 'artdeco-button__text') "
        "and contains(normalize-space(.), 'Close your conversation')]]"
    )
    end_time = time.time() + timeout
    closed_count = 0
    last_error = None

    while time.time() < end_time:
        close_buttons = driver.find_elements(By.XPATH, close_button_xpath)
        visible_buttons = []
        for button in close_buttons:
            try:
                if button.is_displayed():
                    visible_buttons.append(button)
            except Exception as e:
                last_error = e

        if not visible_buttons:
            if closed_count:
                log_info(f"Closed {closed_count} message popup(s).")
            return closed_count

        for close_btn in visible_buttons:
            try:
                driver.execute_script("arguments[0].click();", close_btn)
                closed_count += 1
                time.sleep(0.5)
            except Exception as e:
                last_error = e

    if closed_count:
        log_info(f"Closed {closed_count} message popup(s).")
    elif last_error:
        log_error(f"Could not close message popup: {last_error}")

    return closed_count

def close_message_popup(driver, wait=None):
    return close_message_popups(driver)

# ---------------- CSV INPUT ---------------- #

def _find_source_column_index(raw_headers, canonical_name):
    aliases = HEADER_ALIASES.get(canonical_name, (canonical_name,))
    lowered = {h.strip().lower(): i for i, h in enumerate(raw_headers)}
    for alias in aliases:
        key = alias.strip().lower()
        if key in lowered:
            return lowered[key]
    key = canonical_name.strip().lower()
    if key in lowered:
        return lowered[key]
    return -1


def normalize_csv_rows(rows):
    """Rebuild rows so headers and column order match CSV_HEADERS; maps legacy/typo columns."""
    if not rows:
        return [CSV_HEADERS[:]]
    raw_headers = [cell.strip() for cell in rows[0]]
    mapping = [_find_source_column_index(raw_headers, name) for name in CSV_HEADERS]
    out = [CSV_HEADERS[:]]
    for row in rows[1:]:
        new_row = []
        for src_i in mapping:
            if src_i >= 0 and src_i < len(row):
                new_row.append(row[src_i])
            else:
                new_row.append("")
        while len(new_row) < len(CSV_HEADERS):
            new_row.append("")
        out.append(new_row)
    return out


def get_profile_url(row, rows):
    idx = get_csv_column_index(rows, "urls")
    if idx >= 0 and idx < len(row):
        return row[idx].strip()
    return row[0].strip() if row else ""


def load_csv_data():
    if not os.path.exists(CSV_PATH):
        raise FileNotFoundError(f"CSV file not found: {CSV_PATH}")

    with open(CSV_PATH, "r", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))

    if not rows:
        rows = [CSV_HEADERS[:]]
    elif not any(cell.strip() for cell in rows[0]):
        rows[0] = CSV_HEADERS[:]

    rows = normalize_csv_rows(rows)
    for row in rows[1:]:
        while len(row) < len(CSV_HEADERS):
            row.append("")

    return rows


def save_csv_data(rows):
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


def update_csv_status(rows, row_number, status):
    status_index = get_csv_column_index(rows, "status")
    timestamp_index = get_csv_column_index(rows, "timeStamp")
    if status_index < 0:
        return
    row = rows[row_number - 1]
    max_index = status_index
    if timestamp_index >= 0:
        max_index = max(max_index, timestamp_index)
    while len(row) <= max_index:
        row.append("")
    row[status_index] = status
    if timestamp_index >= 0:
        row[timestamp_index] = datetime.now().isoformat(timespec="seconds")
    save_csv_data(rows)


def should_skip_row(rows, row):
    status_index = get_csv_column_index(rows, "status")
    if status_index < 0:
        return False
    status = row[status_index].strip().lower() if len(row) > status_index else ""
    return status == "send"


def get_csv_column_index(rows, column_name):
    headers = rows[0] if rows else CSV_HEADERS
    normalized = [cell.strip().lower() for cell in headers]
    column = column_name.strip().lower()

    if column in normalized:
        return normalized.index(column)

    if column_name in CSV_HEADERS:
        try:
            return CSV_HEADERS.index(column_name)
        except ValueError:
            pass

    for canonical in CSV_HEADERS:
        if column_name.strip().lower() == canonical.lower():
            try:
                return CSV_HEADERS.index(canonical)
            except ValueError:
                pass
    return -1


def row_detail_fields_complete(row, rows):
    for key in ("firstName", "lastaName", "CompanyName", "companyDomain", "jobTitle"):
        idx = get_csv_column_index(rows, key)
        if idx < 0 or idx >= len(row) or not str(row[idx]).strip():
            return False
    return True


def apply_qwen_fields_to_row(rows, row_number, fields):
    keys = ("firstName", "lastaName", "CompanyName", "companyDomain", "jobTitle")
    row = rows[row_number - 1]
    for i, key in enumerate(keys):
        col = get_csv_column_index(rows, key)
        if col < 0:
            continue
        while len(row) <= col:
            row.append("")
        row[col] = fields[i] if i < len(fields) else ""
    save_csv_data(rows)


def scrape_linkedin_profile_top_card(driver):
    """Read visible top-card fields from an open LinkedIn profile (same ideas as extension/content.js)."""
    try:
        WebDriverWait(driver, 12).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "h1.text-heading-xlarge, h1.inline.t-24, main h1")
            )
        )
    except Exception:
        pass
    try:
        return driver.execute_script(
            """
            function clean(t) { return (t || '').replace(/\\s+/g, ' ').trim(); }
            function getName() {
              var sels = [
                'h1.inline.t-24.v-align-middle.break-words',
                'h1.text-heading-xlarge',
                '.pv-text-details__left-panel h1'
              ];
              for (var i = 0; i < sels.length; i++) {
                var el = document.querySelector(sels[i]);
                if (el && el.textContent) return clean(el.textContent);
              }
              return '';
            }
            function getHeadline() {
              var el = document.querySelector('.text-body-medium.break-words') ||
                document.querySelector('div.text-body-medium.inline');
              return el ? clean(el.textContent) : '';
            }
            function getCompany() {
              var buttons = document.querySelectorAll(
                'button[aria-label*="Current company"], button[aria-label*="current company"]'
              );
              for (var i = 0; i < buttons.length; i++) {
                var label = buttons[i].getAttribute('aria-label') || '';
                var m = label.match(/current company:\\s*(.*)/i);
                if (m) {
                  var rest = m[1].trim();
                  var ci = rest.search(/\\sClick\\b/i);
                  if (ci !== -1) rest = rest.slice(0, ci).trim();
                  return clean(rest.replace(/\\.{2,}$/, ''));
                }
                var inner = buttons[i].querySelector('.hoverable-link-text div[dir="ltr"]');
                if (inner && inner.textContent) return clean(inner.textContent);
              }
              var topLi = document.querySelector(
                'div.mt2.relative ul li:first-child .hoverable-link-text div[dir="ltr"]'
              );
              if (topLi && topLi.textContent) return clean(topLi.textContent);
              var exp = document.querySelector('a[data-field="experience_company_logo"]');
              if (exp) {
                var sp = exp.querySelector('span[aria-hidden="true"], .hoverable-link-text span');
                if (sp) return clean(sp.innerText || sp.textContent || '');
              }
              return '';
            }
            return { name: getName(), headline: getHeadline(), company: getCompany() };
            """
        )
    except Exception:
        return None


def merge_linkedin_scrape_into_csv_row(rows, list_row_index, scraped):
    """Fill empty detail columns from scraped profile (does not overwrite Qwen/manual values)."""
    if not scraped or not isinstance(scraped, dict):
        return False
    name = (scraped.get("name") or "").strip()
    headline = (scraped.get("headline") or "").strip()
    company = (scraped.get("company") or "").strip()

    parts = name.split(None, 1)
    first_name = parts[0] if parts else ""
    last_name = parts[1] if len(parts) > 1 else ""

    job_title = headline
    if " at " in headline:
        bits = headline.split(" at ", 1)
        job_title = bits[0].strip()
        if not company:
            company = bits[1].strip()

    company_domain = ""

    row = rows[list_row_index]
    pairs = [
        ("firstName", first_name),
        ("lastaName", last_name),
        ("CompanyName", company),
        ("companyDomain", company_domain),
        ("jobTitle", job_title),
    ]
    changed = False
    for key, val in pairs:
        col = get_csv_column_index(rows, key)
        if col < 0:
            continue
        while len(row) <= col:
            row.append("")
        if val and not str(row[col]).strip():
            row[col] = val
            changed = True
    if changed:
        save_csv_data(rows)
    return changed


def build_qwen_search_prompt(linkedin_urls):
    """Build the Qwen prompt from one URL or a batch of URLs from CSV."""
    if isinstance(linkedin_urls, str):
        urls_text = linkedin_urls
    else:
        urls_text = "\n".join(linkedin_urls)
    return (
        f"{urls_text}\n\n"
        "for the study purpose i want mentioned urls firstName,lastaName,CompanyName,companyDomain,jobTitle,\n\n"
        "csv format\n"
        "no extra text"
    )


def _qwen_line_looks_like_header(line):
    """Skip CSV header rows (firstName,lastName vs lastaName, etc.)."""
    t = line.strip().lower().replace(" ", "")
    if "firstname" not in t:
        return False
    last_ok = "lastname" in t or "lastaname" in t or ("last" in t and "name" in t)
    company_ok = "companyname" in t or "companydomain" in t
    job_ok = "jobtitle" in t or ("job" in t and "title" in t)
    return last_ok and company_ok and job_ok


def parse_qwen_profile_csv_rows(raw):
    """Extract data rows from Qwen: comma-separated CSV or pipe-separated fallback."""
    if not raw:
        return []
    text = raw.strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```\s*$", "", text)

    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if _qwen_line_looks_like_header(line):
            continue
        if "|" in line and line.count("|") >= 4:
            parts = [p.strip() for p in line.split("|")]
            while len(parts) < 5:
                parts.append("")
            rows.append(tuple(parts[:5]))
            continue
        try:
            parsed = next(csv.reader(io.StringIO(line)), [])
        except Exception:
            continue
        if len(parsed) >= 5:
            rows.append(tuple(str(x).strip() for x in parsed[:5]))
    return rows


def parse_qwen_profile_csv_response(raw):
    """Extract first data row for older single-row callers."""
    rows = parse_qwen_profile_csv_rows(raw)
    return rows[0] if rows else ("", "", "", "", "")


def qwen_reply_parseable_as_profile_csv(text):
    rows = parse_qwen_profile_csv_rows(text)
    return any(len(row) == 5 and any(str(x).strip() for x in row) for row in rows)


def dismiss_qwen_cookie_banner(driver):
    for label in (
        "Accept all cookies",
        "Accept all",
        "Accept",
        "Agree",
        "同意",
    ):
        try:
            btn = driver.find_element(By.XPATH, f"//button[contains(., '{label}')]")
            if btn.is_displayed():
                btn.click()
                time.sleep(0.5)
                return
        except Exception:
            continue


def activate_browser_tab(driver, window_handle):
    if window_handle and driver.current_window_handle != window_handle:
        driver.switch_to.window(window_handle)


def qwen_find_chat_input(driver, short_wait_sec=15):
    """
    Composer on Qwen Studio ([chat.qwen.ai](https://chat.qwen.ai/)).

    Do not prefer <input type='search'> for multi-line prompts: Selenium send_keys drops text after
    the first newline, so only the URL (first line) would be sent. Textarea/contenteditable first.
    """
    wait = WebDriverWait(driver, short_wait_sec)
    candidates = [
        (By.XPATH, QWEN_COMPOSER_TEXTAREA_XPATH),
        (By.CSS_SELECTOR, "textarea:not([aria-hidden='true'])"),
        (By.XPATH, "//textarea[not(@hidden)]"),
        (
            By.XPATH,
            "//textarea[contains(@placeholder,'start') or contains(@placeholder,'Start') "
            "or contains(@placeholder,'help') or contains(@placeholder,'Help') "
            "or contains(@placeholder,'Ask') or contains(@placeholder,'Message')]",
        ),
        (By.CSS_SELECTOR, "textarea"),
        (By.CSS_SELECTOR, '[contenteditable="true"]'),
        (By.CSS_SELECTOR, "input[type='search']"),
        (By.XPATH, "//input[@type='search' or @type='text'][contains(@placeholder,'Search')]"),
    ]
    for by, sel in candidates:
        try:
            el = wait.until(EC.presence_of_element_located((by, sel)))
            if el.is_displayed():
                return el
        except Exception:
            continue
    return None


def qwen_grab_last_response_text(driver):
    """Prefer CSV fenced block (.qwen-markdown-code-body + Monaco .view-line); else generic assistant text."""
    try:
        return driver.execute_script(
            """
            function normLine(s) {
              return (s || '').replace(/\\u00a0/g, ' ').replace(/\\s+/g, ' ').trim();
            }
            function textFromCodeBody(body) {
              const lines = body.querySelectorAll('.view-lines .view-line');
              if (lines.length) {
                const parts = Array.from(lines).map(el =>
                  normLine(el.innerText || el.textContent || '')
                ).filter(Boolean);
                if (parts.length) return parts.join('\\n');
              }
              const plain = normLine(body.innerText || body.textContent || '');
              return plain.length > 5 ? plain : '';
            }
            let bodies = document.querySelectorAll('.qwen-markdown-code-body.csv');
            if (!bodies.length) {
              bodies = document.querySelectorAll('.qwen-markdown-code-body');
            }
            if (bodies.length) {
              const lastBody = bodies[bodies.length - 1];
              const csvText = textFromCodeBody(lastBody);
              if (csvText.length > 3) return csvText;
            }
            const pick = (nodes) => {
              if (!nodes || !nodes.length) return '';
              const last = nodes[nodes.length - 1];
              return (last.innerText || last.textContent || '').trim();
            };
            const qwenMd = document.querySelectorAll('.qwen-markdown');
            const qm = pick(qwenMd);
            if (qm.length > 3) return qm;
            const sels = [
              '[data-role="assistant"]',
              '[data-message-author="assistant"]',
              '.assistant-message',
              '[class*="assistant"][class*="message"]',
              'div[class*="markdown"]',
            ];
            for (const s of sels) {
              const els = document.querySelectorAll(s);
              const t = pick(els);
              if (t.length > 3) return t;
            }
            const main = document.querySelector('main');
            if (main) {
              const blocks = main.querySelectorAll('[class*="message"], [class*="Message"], article, .prose');
              const t = pick(blocks);
              if (t.length > 3) return t;
            }
            return '';
            """
        )
    except Exception:
        return ""


def qwen_ensure_chat_ready(driver):
    dismiss_qwen_cookie_banner(driver)
    if qwen_find_chat_input(driver, short_wait_sec=12):
        return True
    driver.get(QWEN_URL)
    time.sleep(2)
    dismiss_qwen_cookie_banner(driver)
    return qwen_find_chat_input(driver, short_wait_sec=15) is not None


def qwen_fill_prompt(driver, el, text):
    """Put full prompt into composer; avoids losing lines after '\\n' on single-line inputs."""
    try:
        el.click()
        time.sleep(0.15)
    except Exception:
        pass

    tag = el.tag_name.lower()
    inp_type = (el.get_attribute("type") or "").lower()
    is_ce = el.get_attribute("contenteditable")
    is_ce_true = is_ce and str(is_ce).lower() == "true"

    if tag == "textarea":
        driver.execute_script(
            """
            const el = arguments[0], t = arguments[1];
            el.focus();
            // Use native setter so React/Vue controlled inputs detect the change.
            const proto = Object.getPrototypeOf(el);
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) {
              setter.call(el, '');
              setter.call(el, t);
            } else {
              el.value = '';
              el.value = t;
            }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            """,
            el,
            text,
        )
        return

    if is_ce_true:
        driver.execute_script(
            """
            const el = arguments[0], t = arguments[1];
            el.focus();
            el.textContent = '';
            el.textContent = t;
            el.innerText = t;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new InputEvent('input', { bubbles: true, data: t, inputType: 'insertText' }));
            """,
            el,
            text,
        )
        return

    if tag == "input" and inp_type in ("search", "text", "email", ""):
        flat = " ".join(line.strip() for line in text.splitlines() if line.strip())
        try:
            el.clear()
        except Exception:
            pass
        el.send_keys(Keys.CONTROL, "a")
        el.send_keys(Keys.BACKSPACE)
        el.send_keys(flat)
        log_info(
            "Qwen: using single-line input — prompt flattened to one line "
            "(prefer textarea/composer in UI for readable prompts)."
        )
        return

    try:
        el.clear()
    except Exception:
        pass
    el.send_keys(Keys.CONTROL, "a")
    el.send_keys(Keys.BACKSPACE)
    el.send_keys(text)


def qwen_read_composer_value(driver, el):
    """Read current composer value to ensure prompt is actually present before submit."""
    try:
        return driver.execute_script(
            """
            const el = arguments[0];
            const tag = (el.tagName || '').toLowerCase();
            const isCE = (el.getAttribute('contenteditable') || '').toLowerCase() === 'true';
            if (tag === 'textarea' || tag === 'input') return (el.value || '').trim();
            if (isCE) return (el.innerText || el.textContent || '').trim();
            return (el.value || el.innerText || el.textContent || '').trim();
            """,
            el,
        ) or ""
    except Exception:
        return ""


def qwen_submit_and_wait_response(driver, prompt_text):
    inp = qwen_find_chat_input(driver, short_wait_sec=15)
    if not inp:
        raise RuntimeError("Could not find Qwen chat input (log in at chat.qwen.ai or adjust selectors).")

    lines = prompt_text.splitlines()
    preview = (lines[0][:70] + "…") if lines else "(empty)"
    log_info(f"Qwen prompt: {len(prompt_text)} chars, {len(lines)} lines (starts: {preview})")

    baseline = qwen_grab_last_response_text(driver)
    qwen_fill_prompt(driver, inp, prompt_text)
    time.sleep(0.4)
    composer_text = qwen_read_composer_value(driver, inp)
    if not composer_text:
        raise RuntimeError("Qwen composer is empty after typing; cannot submit prompt.")
    log_info(f"Qwen composer contains {len(composer_text)} chars before submit.")
    try:
        inp.send_keys(Keys.ENTER)
    except Exception:
        pass
    for xpath in (
        "//button[@type='submit']",
        "//button[contains(@aria-label,'Send')]",
        "//button[contains(.,'Send')]",
        "//*[@role='button' and contains(.,'Send')]",
    ):
        try:
            btns = driver.find_elements(By.XPATH, xpath)
            for b in btns:
                if b.is_displayed():
                    driver.execute_script("arguments[0].click();", b)
                    break
        except Exception:
            continue

    time.sleep(1.5)
    end = time.time() + QWEN_RESPONSE_TIMEOUT
    last = ""
    stable = 0
    need = max(2, QWEN_RESPONSE_STABLE_POLLS)
    while time.time() < end:
        cur = qwen_grab_last_response_text(driver)
        if cur and cur != baseline and qwen_reply_parseable_as_profile_csv(cur):
            if cur == last:
                stable += 1
                if stable >= need:
                    return cur
            else:
                stable = 1
                last = cur
        elif cur and cur != baseline and len(cur) > len(baseline) + 15:
            # Still streaming; reset stability until CSV parses
            stable = 0
            last = cur
        time.sleep(1.5)

    final_text = qwen_grab_last_response_text(driver)
    if qwen_reply_parseable_as_profile_csv(final_text):
        return final_text
    return final_text


def setup_qwen_for_pipeline(driver):
    """Once before the Qwen phase; returns False if chat UI missing."""
    if not QWEN_ENABLED:
        return False
    log_info("Qwen: ensuring chat/search is ready (chat.qwen.ai).")
    driver.get(QWEN_URL)
    time.sleep(2)
    ok = qwen_ensure_chat_ready(driver)
    if not ok:
        log_error("Qwen: chat/search box not found; Qwen phase will be skipped.")
    return ok


def qwen_enrich_one_csv_row(driver, rows, row_index, qwen_tab_handle):
    """
    Single row: prompt Qwen with CSV URL, wait, save parsed fields to CSV.
    row_index: list index 1 .. len(rows)-1 (caller validates url / skip rules).
    """
    url = get_profile_url(rows[row_index], rows)
    activate_browser_tab(driver, qwen_tab_handle)
    total_profiles = len(rows) - 1
    log_info(
        f"Qwen tab: profile {row_index}/{total_profiles} "
        f"(sheet row {row_index + 1}) — URL + CSV prompt…"
    )
    try:
        prompt = build_qwen_search_prompt(url)
        log_info(
            f"Qwen: waiting for CSV reply "
            f"(timeout {int(QWEN_RESPONSE_TIMEOUT)}s, stable polls={QWEN_RESPONSE_STABLE_POLLS})…"
        )
        raw = qwen_submit_and_wait_response(driver, prompt)
        fields = parse_qwen_profile_csv_response(raw)
        if not any(str(x).strip() for x in fields):
            log_error(f"Qwen: sheet row {row_index + 1}: no parseable CSV line in response.")
        else:
            apply_qwen_fields_to_row(rows, row_index + 1, fields)
            buf = io.StringIO()
            csv.writer(buf).writerow(fields)
            log_info(f"Qwen: saved to CSV: {buf.getvalue().strip()}")
    except Exception as e:
        log_error(f"Qwen: sheet row {row_index + 1} failed: {e}")

    pause = random.randint(4, 9)
    log_info(f"Qwen: pausing {pause}s before switching to LinkedIn tab.")
    time.sleep(pause)


def chunked(items, size):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def qwen_enrich_csv_batch(driver, rows, row_indices):
    """Prompt Qwen with a batch of URLs and save returned CSV rows by order."""
    urls = [get_profile_url(rows[i], rows) for i in row_indices]
    total_profiles = len(rows) - 1
    log_info(
        f"Qwen: batch sheet rows {row_indices[0] + 1}-{row_indices[-1] + 1} "
        f"({len(row_indices)} of {total_profiles} profile rows)."
    )
    try:
        prompt = build_qwen_search_prompt(urls)
        log_info(
            f"Qwen: waiting for CSV reply "
            f"(timeout {int(QWEN_RESPONSE_TIMEOUT)}s, stable polls={QWEN_RESPONSE_STABLE_POLLS})..."
        )
        raw = qwen_submit_and_wait_response(driver, prompt)
        parsed_rows = [
            row for row in parse_qwen_profile_csv_rows(raw)
            if any(str(cell).strip() for cell in row)
        ]
        if not parsed_rows:
            log_error(
                f"Qwen: sheet rows {row_indices[0] + 1}-{row_indices[-1] + 1}: "
                "no parseable CSV lines in response."
            )
            return

        if len(parsed_rows) != len(row_indices):
            log_error(
                f"Qwen: expected {len(row_indices)} CSV row(s), got {len(parsed_rows)}. "
                "Saving rows by order where available."
            )

        for row_index, fields in zip(row_indices, parsed_rows):
            apply_qwen_fields_to_row(rows, row_index + 1, fields)
            buf = io.StringIO()
            csv.writer(buf).writerow(fields)
            log_info(f"Qwen: sheet row {row_index + 1} saved: {buf.getvalue().strip()}")
    except Exception as e:
        log_error(
            f"Qwen: sheet rows {row_indices[0] + 1}-{row_indices[-1] + 1} failed: {e}"
        )

    pause = random.randint(4, 9)
    log_info(f"Qwen: pausing {pause}s before next batch.")
    time.sleep(pause)


def run_qwen_enrichment_phase(driver, data):
    if not QWEN_ENABLED:
        log_info("Qwen: disabled; skipping enrichment phase.")
        return
    if len(data) < 2:
        log_info("No data rows in CSV.")
        return

    if not setup_qwen_for_pipeline(driver):
        return

    eligible = []
    for i in range(1, len(data)):
        url = get_profile_url(data[i], data)
        if not url:
            log_info(f"Qwen: skipping sheet row {i + 1}: empty URL.")
            continue
        if QWEN_SKIP_IF_DETAILS_COMPLETE and row_detail_fields_complete(data[i], data):
            log_info(f"Qwen: skipping sheet row {i + 1}: detail columns already filled.")
            continue
        eligible.append(i)

    if not eligible:
        log_info("Qwen: no rows need enrichment.")
        return

    batch_size = max(1, QWEN_BATCH_SIZE)
    batch_counts = [str(len(batch)) for batch in chunked(eligible, batch_size)]
    log_info(
        f"Qwen: enriching {len(eligible)} row(s) in batch size {batch_size} "
        f"({ '-'.join(batch_counts) })."
    )
    for batch in chunked(eligible, batch_size):
        qwen_enrich_csv_batch(driver, data, batch)


def legacy_two_tab_automation_pipeline_unused(driver, data, qwen_tab_handle, linkedin_tab_handle):
    """
    Per CSV data row: URL → Qwen (prompt → wait → save) → LinkedIn tab (message automation).
    Row 1 = headers; first profile is sheet row 2.
    """
    wait = WebDriverWait(driver, 15)
    qwen_ok = setup_qwen_tab_for_pipeline(driver, qwen_tab_handle)

    if len(data) < 2:
        log_info("No data rows in CSV.")
        return

    total = len(data) - 1
    log_info(f"Pipeline: {total} profile row(s). Flow each row: Qwen → save CSV → LinkedIn messaging.")

    for i in range(1, len(data)):
        url = get_profile_url(data[i], data)
        if not url:
            log_info(f"Skipping sheet row {i + 1}: empty URL.")
            continue
        if should_skip_row(data, data[i]):
            status_index = get_csv_column_index(data, "status")
            log_info(f"Skipping sheet row {i + 1}: status already {data[i][status_index]}.")
            continue

        log_info(f"---------- Row {i}/{total} (sheet row {i + 1}) ----------")

        if QWEN_ENABLED and qwen_tab_handle:
            if qwen_ok:
                if QWEN_SKIP_IF_DETAILS_COMPLETE and row_detail_fields_complete(data[i], data):
                    log_info("Qwen: skipped (detail columns already filled).")
                else:
                    qwen_enrich_one_csv_row(driver, data, i, qwen_tab_handle)
            else:
                log_error(f"Sheet row {i + 1}: Qwen unavailable; continuing to LinkedIn only.")

        # TEMPORARY (user request): LinkedIn message sending disabled.
        # Uncomment this call when you want messaging back.
        # run_linkedin_messaging_for_row(driver, data, i, wait, linkedin_tab_handle)
        log_info("LinkedIn messaging skipped temporarily.")

    log_info("Pipeline finished all rows.")


def run_automation_pipeline(driver, data):
    """
    Single-tab flow:
    1. Qwen enriches all CSV URLs in batches.
    2. The same tab navigates LinkedIn profiles one by one for messaging.
    """
    if len(data) < 2:
        log_info("No data rows in CSV.")
        return

    total = len(data) - 1
    log_info(
        f"Pipeline: {total} profile row(s). Flow: all Qwen batches first, then LinkedIn messaging."
    )
    run_qwen_enrichment_phase(driver, data)
    log_info("Qwen phase complete. Starting LinkedIn messaging in the same tab.")
    run_linkedin_messaging_automation(driver, data)

    log_info("Pipeline finished all rows.")


# ========================================== #

def _status_on_success():
    if AUTOMATION_BUTTON == "send":
        return "send"
    return "fill"


def run_linkedin_messaging_for_row(driver, data, row_index, wait, linkedin_tab_handle=None):
    """LinkedIn tab: open profile URL for this row and run extension send/fill (single row)."""
    url = get_profile_url(data[row_index], data)
    log_info(f"LinkedIn tab: sheet row {row_index + 1} — {url}")

    try:
        activate_browser_tab(driver, linkedin_tab_handle)
        close_message_popups(driver, timeout=2)
        driver.get(url)
        human_pause()

        extension_ready = wait_for_extension_ready(driver)
        if not extension_ready:
            extension_ready = inject_content_script_fallback(driver)

        if not extension_ready:
            update_csv_status(data, row_index + 1, "extension_not_loaded")
            log_error(f"Row {row_index + 1}: extension not loaded.")
            return

        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(0.5)

        message_btn = wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//button[contains(@aria-label, 'Message')]")
            )
        )

        driver.execute_script("arguments[0].scrollIntoView(true);", message_btn)
        time.sleep(0.3)

        driver.execute_script("arguments[0].click();", message_btn)

        wait.until(
            EC.presence_of_element_located(
                (
                    By.CSS_SELECTOR,
                    '.msg-form__contenteditable[contenteditable="true"], div[role="textbox"][contenteditable="true"]',
                )
            )
        )

        result = run_selected_extension_button(driver)
        if result.get("ok"):
            profile = result.get("data", {})
            log_info(
                f"Row {row_index + 1}: {result.get('action')} ok - "
                f"{profile.get('name', '')} | {profile.get('company', '')}"
            )
            close_message_popups(driver)
            update_csv_status(data, row_index + 1, _status_on_success())
        else:
            log_error(f"Row {row_index + 1}: extension automation failed: {result.get('error')}")
            close_message_popups(driver)
            update_csv_status(data, row_index + 1, "extension_failed")

        delay = random.randint(3, 5)
        log_info(f"Sleeping {delay}s.")
        time.sleep(delay)

    except Exception as e:
        log_error(f"Row {row_index + 1} failed: {e}")
        close_message_popups(driver)
        update_csv_status(data, row_index + 1, "failed")


def run_linkedin_messaging_automation(driver, data, linkedin_tab_handle=None):
    """Process every eligible row on the LinkedIn tab only (batch mode)."""
    wait = WebDriverWait(driver, 15)

    for i in range(1, len(data)):
        url = get_profile_url(data[i], data)
        if not url:
            log_info(f"Skipping row {i + 1}: empty url.")
            continue
        if should_skip_row(data, data[i]):
            status_index = get_csv_column_index(data, "status")
            log_info(f"Skipping row {i + 1}: status is already {data[i][status_index]}.")
            continue

        run_linkedin_messaging_for_row(driver, data, i, wait, linkedin_tab_handle)


def legacy_two_tab_main_unused():
    first_time = not os.path.exists(FIRST_LOGIN_FLAG)

    if first_time:
        os.makedirs(CHROME_PROFILE, exist_ok=True)

        log_info("First run detected.")
        log_info("Opening Chrome for LinkedIn login...")

        subprocess.Popen(
            [
                "start",
                "chrome",
                f"--user-data-dir={CHROME_PROFILE}",
                f"--load-extension={EXTENSION_PATH}",
                LINKEDIN_URL,
            ],
            shell=True,
        )

        print("\n1) Login to LinkedIn in opened browser")
        print("2) Wait until homepage loads")
        input("3) Press ENTER here after login...")

        with open(FIRST_LOGIN_FLAG, "w") as f:
            f.write("done")
        log_step("First login flag saved.")

    log_info("Starting automation.")
    driver = get_driver(first_time=False)

    data = load_csv_data()
    save_csv_data(data)
    log_info(f"Loaded {len(data) - 1} profile rows.")

    qwen_tab_handle = None
    linkedin_tab_handle = None

    if False and QWEN_ENABLED:
        driver.get(QWEN_URL)
        time.sleep(2)
        dismiss_qwen_cookie_banner(driver)
        qwen_tab_handle = driver.current_window_handle

        driver.switch_to.new_window("tab")
        linkedin_tab_handle = driver.current_window_handle
        driver.get(LINKEDIN_URL)
        time.sleep(1)
        log_info(
            "Two tabs: (1) Qwen — each row: prompt → save CSV; "
            "(2) LinkedIn — same row: message automation."
        )
    else:
        driver.get(LINKEDIN_URL)
        linkedin_tab_handle = driver.current_window_handle

    if QWEN_ENABLED:
        log_info(
            f"Single-tab flow enabled: Qwen batches of {max(1, QWEN_BATCH_SIZE)} first, "
            "then LinkedIn messaging."
        )

    run_automation_pipeline(driver, data)

    log_info("Done.")
    input("Press Enter to close browser...")
    driver.quit()


def main():
    first_time = not os.path.exists(FIRST_LOGIN_FLAG)

    if first_time:
        os.makedirs(CHROME_PROFILE, exist_ok=True)

        log_info("First run detected.")
        log_info("Opening Chrome for LinkedIn login...")

        subprocess.Popen(
            [
                "start",
                "chrome",
                f"--user-data-dir={CHROME_PROFILE}",
                f"--load-extension={EXTENSION_PATH}",
                LINKEDIN_URL,
            ],
            shell=True,
        )

        print("\n1) Login to LinkedIn in opened browser")
        print("2) Wait until homepage loads")
        input("3) Press ENTER here after login...")

        with open(FIRST_LOGIN_FLAG, "w") as f:
            f.write("done")
        log_step("First login flag saved.")

    log_info("Starting automation.")
    driver = get_driver(first_time=False)

    data = load_csv_data()
    save_csv_data(data)
    log_info(f"Loaded {len(data) - 1} profile rows.")

    if QWEN_ENABLED:
        log_info(
            f"Single-tab flow enabled: Qwen batches of {max(1, QWEN_BATCH_SIZE)} first, "
            "then LinkedIn messaging."
        )
    else:
        log_info("Qwen disabled: starting LinkedIn messaging only.")

    run_automation_pipeline(driver, data)

    log_info("Done.")
    input("Press Enter to close browser...")
    driver.quit()

if __name__ == "__main__":
    main()
