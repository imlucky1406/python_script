import csv
import re
import time
import random
import os
import sys
import subprocess
from selenium import webdriver
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ================= CONFIG ================= #

EMAIL_FILE = "emails.txt"
OUTPUT_CSV = "owners_data.csv"
BATCH_SIZE = 30
MAX_RETRIES = 3
GEMINI_URL = "https://gemini.google.com/app"

MAIN_DIR = os.path.join(sys.path[0])
CHROME_PROFILE_DIR = os.path.join(MAIN_DIR, "chrome_profile")
DEBUG_PORT = "8989"

# ========================================== #

def open_chrome_profile(): 
    subprocess.Popen(
        [
            "start",
            "chrome",
            f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={CHROME_PROFILE_DIR}",
        ],
        shell=True,
    )
    time.sleep(5)

def get_driver():
    options = Options()
    options.add_experimental_option("debuggerAddress", f"localhost:{DEBUG_PORT}")
    return webdriver.Chrome(options=options)

# -------- pause, movement, click -------- #

def human_pause(min_sec=1.5, max_sec=3):
    time.sleep(random.uniform(min_sec, max_sec))

def human_mouse_move(driver, element):
    actions = ActionChains(driver)
    actions.move_to_element(element).perform()
    time.sleep(random.uniform(0.3, 0.6))

def human_click(driver, element):
    human_mouse_move(driver, element)
    human_pause(0.5, 1)
    ActionChains(driver).click(element).perform()
    human_pause(1, 2)

# -------- CSV -------- #

def init_csv():
    if not os.path.exists(OUTPUT_CSV):
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Email", "Name", "Profession"])

def append_rows(rows):
    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for row in rows:
            writer.writerow(row)

# -------- gemini logic -------- #

def parse_gemini_response(text):
    text = re.sub(r'email\s*,\s*name\s*,\s*profession', '', text, flags=re.I)

    pattern = re.compile(
        r'([\w\.-]+@[\w\.-]+\.\w+)\s*,\s*'
        r'([^,]+)\s*,\s*'
        r'(.+?)'
        r'(?=\s+[\w\.-]+@[\w\.-]+\.\w+|$)'
    )

    return [
        [email.strip(), name.strip(), profession.strip()]
        for email, name, profession in pattern.findall(text)
    ]

def refresh_gemini(driver):
    print("🔄 Refreshing Gemini...")
    driver.refresh()
    time.sleep(8)

#--- ------ Main Automation Loop -------- #

def main():
    open_chrome_profile()
    driver = get_driver()
    wait = WebDriverWait(driver, 30)

    driver.get(GEMINI_URL)
    init_csv()

    with open(EMAIL_FILE, "r") as f:
        emails = [e.strip() for e in f if e.strip()]

    for i in range(0, len(emails), BATCH_SIZE):
        batch = emails[i:i + BATCH_SIZE]
        email_block = "\n".join(batch)

        prompt = (
            "Identify the owner name and profession for these emails.\n"
            "Return ONLY CSV format with columns: email, name, profession.\n"
            "No extra text.\n\n"
            + email_block
        )

        attempt = 0
        success = False

        while attempt < MAX_RETRIES and not success:
            try:
                print(f"\n📦 Batch {i//BATCH_SIZE + 1} | Attempt {attempt + 1}")

                input_box = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "div[role='textbox']"))
                )

                human_click(driver, input_box)
                input_box.send_keys(Keys.CONTROL, "a")
                input_box.send_keys(Keys.DELETE)

                for line in prompt.split("\n"):
                    input_box.send_keys(line)
                    time.sleep(0.04)
                    input_box.send_keys(Keys.SHIFT, Keys.ENTER)

                human_pause()
                input_box.send_keys(Keys.ENTER)

                time.sleep(14)

                responses = driver.find_elements(By.CSS_SELECTOR, "div.markdown")
                if not responses:
                    raise Exception("No Gemini response found")

                text = responses[-1].text.strip()
                rows = parse_gemini_response(text)

                if not rows:
                    raise Exception("Parsed 0 rows")

                append_rows(rows)
                print(f"✅ Stored {len(rows)} records")
                success = True

            except Exception as e:
                print(f"⚠️ Issue: {e}")
                attempt += 1
                refresh_gemini(driver)

        if not success:
            print("❌ Batch skipped after max retries")

    print("\n🎯 Automation Completed Successfully")


if __name__ == "__main__":
    main()
    