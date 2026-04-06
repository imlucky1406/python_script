import os
import time
import sys
import json
import base64
import subprocess
import glob
import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

# ================= CONFIG ================= #

CHATGPT_URL = "https://chat.openai.com/"
GEMINI_URL = "https://gemini.google.com/"

MAIN_DIR = os.path.join(sys.path[0])
CHROME_PROFILE_DIR = os.path.join(MAIN_DIR, "chrome_profile")
DEBUG_PORT = "9222"

# ========================================== #

def start_browser():
    if not os.path.exists(CHROME_PROFILE_DIR):
        os.makedirs(CHROME_PROFILE_DIR)

    subprocess.Popen(
        [
            "start",
            "chrome",
            f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={CHROME_PROFILE_DIR}",
        ],
        shell=True,
    )

    print("🌐 Chrome launched with profile...")
    time.sleep(5)

    options = Options()
    options.add_experimental_option("debuggerAddress", f"localhost:{DEBUG_PORT}")

    driver = webdriver.Chrome(options=options)
    driver.set_script_timeout(120)
    wait = WebDriverWait(driver, 30)

    return driver, wait


def open_url(driver, url):
    driver.get(url)
    print(f"🔗 Opened: {url}")


def wait_for_login():
    input("🔐 Please login manually, then press ENTER to continue...")


def send_prompt(wait, selector, prompt):
    input_box = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
    input_box.click()
    input_box.send_keys(Keys.CONTROL, "a")
    input_box.send_keys(Keys.DELETE)

    for line in prompt.split("\n"):
        input_box.send_keys(line)
        input_box.send_keys(Keys.SHIFT, Keys.ENTER)

    input_box.send_keys(Keys.ENTER)
    print("📨 Prompt sent...")


def extract_chatgpt_response(wait):
    responses = wait.until(
        EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div.markdown"))
    )
    text = responses[-1].text.strip()
    print(f"📥 ChatGPT response received:")
    return text


def open_new_tab(driver, url):
    driver.execute_script("window.open('');")
    driver.switch_to.window(driver.window_handles[-1])
    driver.get(url)
    print(f"🆕 Opened new tab: {url}")


def get_next_post_number():
    files = glob.glob("post*.txt")
    numbers = []

    for f in files:
        try:
            num = int(f.replace("post", "").replace(".txt", ""))
            numbers.append(num)
        except ValueError:
            pass

    return max(numbers, default=0) + 1

def _extract_description_after_label(container):
    paragraphs = container.find_elements(By.CSS_SELECTOR, "p")
    lines = []
    capture = False
    marker = "DESCRIPTION:"

    for p in paragraphs:
        text = (p.text or "").strip()
        if not text:
            continue
        if not capture:
            upper_line = text.upper()
            if marker in upper_line:
                capture = True
                idx = upper_line.index(marker)
                after = text[idx + len(marker) :].strip()
                if after:
                    lines.append(after)
        else:
            lines.append(text)

    if lines:
        return "\n".join(lines).strip()

    full = (container.text or "").strip()
    if marker in full:
        return full.split(marker, 1)[-1].strip()
    return full


def _wait_last_panel_text_stable(driver, settle_rounds=3, poll=0.35):
    last_len = -1
    stable = 0
    end = time.time() + 45
    while time.time() < end:
        panels = driver.find_elements(By.CSS_SELECTOR, "div.markdown-main-panel")
        if not panels:
            time.sleep(poll)
            continue
        n = len(panels[-1].text or "")
        if n == last_len and n > 0:
            stable += 1
            if stable >= settle_rounds:
                return
        else:
            stable = 0
        last_len = n
        time.sleep(poll)


def _find_generated_image_in_last_panel(driver):
    panels = driver.find_elements(By.CSS_SELECTOR, "div.markdown-main-panel")
    if not panels:
        return None
    last = panels[-1]
    for css in ("img[src]", "single-image img", "picture img"):
        found = last.find_elements(By.CSS_SELECTOR, css)
        if found:
            return found[-1]
    return None


def extract_gemini_content(driver, wait):
    wait.until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "div.markdown-main-panel"))
    )
    _wait_last_panel_text_stable(driver)

    responses = driver.find_elements(By.CSS_SELECTOR, "div.markdown-main-panel")
    last = responses[-1]

    description = _extract_description_after_label(last)

    img_el = _find_generated_image_in_last_panel(driver)
    return description, img_el


def wait_for_gemini_complete(driver, timeout=120):
    print("⏳ Waiting for Gemini to finish...")

    def gemini_ready(d):
        panels = d.find_elements(By.CSS_SELECTOR, "div.markdown-main-panel")
        if not panels:
            return False
        last = panels[-1]
        if "DESCRIPTION:" not in (last.text or "").upper():
            return False
        imgs = last.find_elements(By.CSS_SELECTOR, "img[src]")
        for img in reversed(imgs):
            try:
                if d.execute_script(
                    "return arguments[0].complete && arguments[0].naturalWidth > 0",
                    img,
                ):
                    return True
            except Exception:
                continue
        return False

    try:
        WebDriverWait(driver, timeout).until(gemini_ready)
        time.sleep(0.5)
        print("✅ Gemini response complete")
        return True
    except TimeoutException:
        print("⚠️ Timeout waiting for Gemini")
        return False


def _looks_like_image_bytes(data):
    if not data or len(data) < 3:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return True
    return False


def _bytes_ext_from_magic(data):
    if not data or len(data) < 3:
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return ".png"


def _cookie_jar_from_driver(driver):
    jar = requests.cookies.RequestsCookieJar()
    cookies = []
    try:
        cookies = driver.execute_cdp_cmd("Network.getAllCookies", {}).get("cookies") or []
    except Exception:
        pass
    if not cookies:
        for c in driver.get_cookies():
            cookies.append(
                {
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c.get("domain"),
                    "path": c.get("path", "/"),
                }
            )
    for c in cookies:
        name, value = c.get("name"), c.get("value")
        if not name:
            continue
        jar.set(
            name,
            value,
            domain=c.get("domain"),
            path=c.get("path", "/"),
        )
    return jar


def _download_image_bytes_with_browser_session(driver, url):
    if not url or not url.startswith("http"):
        return None
    try:
        ua = driver.execute_script("return navigator.userAgent;")
        headers = {
            "User-Agent": ua,
            "Referer": GEMINI_URL,
            "Accept": "image/avif,image/webp,image/apng,image/jpeg,image/png,image/*,*/*;q=0.8",
        }
        r = requests.get(
            url,
            cookies=_cookie_jar_from_driver(driver),
            headers=headers,
            timeout=90,
            allow_redirects=True,
        )
        r.raise_for_status()
        data = r.content
        if len(data) < 100 or not _looks_like_image_bytes(data):
            return None
        return data
    except (requests.RequestException, OSError):
        return None


def _fetch_image_bytes_in_browser(driver, img_element):
    raw = driver.execute_async_script(
        """
        const img = arguments[0];
        const done = arguments[arguments.length - 1];
        const src = img.currentSrc || img.src;
        if (!src) { done(''); return; }
        if (!src.startsWith('blob:')) { done(''); return; }
        fetch(src, { credentials: 'include', mode: 'cors', cache: 'no-cache' })
          .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.blob(); })
          .then(blob => {
            const reader = new FileReader();
            reader.onloadend = () => {
              const result = reader.result;
              const i = result.indexOf(',');
              const b64 = i >= 0 ? result.slice(i + 1) : result;
              done(JSON.stringify({ b64: b64 }));
            };
            reader.onerror = () => done('');
            reader.readAsDataURL(blob);
          })
          .catch(() => done(''));
        """,
        img_element,
    )
    if not raw:
        return None
    try:
        data = json.loads(raw)
        b64 = data.get("b64")
        if not b64:
            return None
        return base64.b64decode(b64)
    except (json.JSONDecodeError, ValueError, KeyError, TypeError):
        return None


def _canvas_png_bytes_from_img(driver, img_element):
    b64 = driver.execute_async_script(
        """
        const img = arguments[0];
        const done = arguments[arguments.length - 1];
        try {
          const w = img.naturalWidth, h = img.naturalHeight;
          if (!w || !h) { done(''); return; }
          const c = document.createElement('canvas');
          c.width = w; c.height = h;
          c.getContext('2d').drawImage(img, 0, 0);
          const dataUrl = c.toDataURL('image/png');
          done(dataUrl.split(',')[1] || '');
        } catch (e) { done(''); }
        """,
        img_element,
    )
    if not b64:
        return None
    try:
        return base64.b64decode(b64)
    except (ValueError, TypeError):
        return None


def save_post(description, img_element, driver):
    post_num = get_next_post_number()

    text_file = f"post{post_num}.txt"
    with open(text_file, "w", encoding="utf-8") as f:
        f.write(description)

    print(f"💾 Saved text → {text_file}")

    if img_element is None:
        print("⚠️ No image found")
        return

    try:
        img_element = _find_generated_image_in_last_panel(driver) or img_element
        wait = WebDriverWait(driver, 30)
        wait.until(
            lambda d: d.execute_script(
                "return arguments[0].complete && arguments[0].naturalWidth > 0",
                img_element,
            )
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});", img_element
        )
        time.sleep(0.2)

        src = driver.execute_script(
            "return (arguments[0].currentSrc || arguments[0].src || '');",
            img_element,
        )
        data = None
        if src.startswith("data:image") and "," in src:
            try:
                b64part = src.split(",", 1)[1]
                data = base64.b64decode(b64part)
                if not _looks_like_image_bytes(data):
                    data = None
            except (ValueError, TypeError):
                data = None
        if not data and src.startswith("http"):
            data = _download_image_bytes_with_browser_session(driver, src)
        if not data and src.startswith("blob:"):
            data = _fetch_image_bytes_in_browser(driver, img_element)
        if not data:
            data = _canvas_png_bytes_from_img(driver, img_element)

        if not data:
            print("⚠️ Image save failed (could not read image bytes)")
            return

        img_file = f"post{post_num}{_bytes_ext_from_magic(data)}"
        with open(img_file, "wb") as f:
            f.write(data)
        print(f"🖼️ Saved image → {img_file}")
    except Exception:
        print("⚠️ Image save failed")


# ================= MAIN FLOW ================= #

def main():
    driver, wait = start_browser()

    # STEP 1: Open ChatGPT
    open_url(driver, CHATGPT_URL)
    wait_for_login()

    # STEP 2: Send prompt to ChatGPT
    chatgpt_prompt = ("""
            Act as an AI trend analyst and content strategist.

            Your task:
            1. Find ONE latest trending technology topic (2026).
            2. Create a prompt that will be sent to another AI (Gemini) to generate content.

            IMPORTANT:
            - Do NOT generate the image or description yourself
            - ONLY generate the prompt for Gemini
            - The topic must be real, trending, and modern (AI, automation, startups, innovation, etc.)
                      
            OUTPUT RULES:
            - Replace <topic> with the selected trending topic
            - Do NOT add extra explanation
            - Return ONLY the final prompt

            The generated prompt MUST follow this EXACT format:

            Act as a professional AI content creator.

            Create content for the following topic:

            TOPIC:
            <topic>

            REQUIREMENTS:

            1. IMAGE GENERATION:
            - Generate a high-quality, visually appealing image concept for the topic
            - The image should be modern, clean, and eye-catching
            - Style: futuristic, tech-inspired, minimal, and professional
            - Include elements, colors, and composition details
            - The image should be suitable for social media (Instagram/LinkedIn)

            2. DESCRIPTION:
            - Write a short engaging caption explaining the topic
            - Make it simple and impactful
            - Add value or insight
            - Keep it social-media friendly

            OUTPUT FORMAT:

            IMAGE:
            <AI image>

            DESCRIPTION:
            <caption>

            """
    )

    send_prompt(wait, "#prompt-textarea", chatgpt_prompt)
    time.sleep(10)

    # STEP 3: Extract ChatGPT response
    chatgpt_response = extract_chatgpt_response(wait)

    # STEP 4: Extract Gemini prompt
    gemini_prompt = chatgpt_response

    # STEP 5: Open Gemini in new tab
    open_new_tab(driver, GEMINI_URL)
    wait_for_login()

    # STEP 6: Send prompt to Gemini
    send_prompt(wait, "div.ql-editor[role='textbox']", gemini_prompt)

    # STEP 7: Extract Gemini output (text + image)
    wait_for_gemini_complete(driver)
    gemini_text, gemini_img = extract_gemini_content(driver, wait)

    # STEP 8: Save post (auto increment)
    save_post(gemini_text, gemini_img, driver)

    print("🎯 Automation Completed Successfully")


if __name__ == "__main__":
    main()