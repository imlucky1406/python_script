import csv
import time
import random
import os
import subprocess
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ================= CONFIG ================= #

INPUT_CSV = "input.csv"
OUTPUT_CSV = "output.csv"
DEBUG_PORT = "9222"
CHROME_PROFILE = os.path.join(os.getcwd(), "chrome_profile")
FIRST_LOGIN_FLAG = os.path.join(CHROME_PROFILE, "first_login_done.flag")
GMAIL_URL = "https://mail.google.com/"

# ========================================== #

def get_driver(first_time: bool):
    """
    Launch Chrome with the custom profile.

    IMPORTANT:
    - We do NOT use Selenium to perform the Gmail login itself, because Google
      often blocks automated / embedded browsers with the
      "This browser or app may not be secure" error.
    - Instead, you log in once manually in a normal Chrome window that uses
      the same profile folder. After that, Selenium can reuse that profile
      (and cookies) in headless mode without hitting the login page again.
    """
    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={CHROME_PROFILE}")

    if not first_time:
        # Headless from 2nd run onward, reusing the logged‑in profile
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")

    return webdriver.Chrome(options=options)

def human_pause(a=2, b=3):
    time.sleep(random.uniform(a, b))

def init_output():
    if not os.path.exists(OUTPUT_CSV):
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["firstName", " lastName", " domainName", " suggestedEmail"])

def append_output(row):
    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(row)

def extract_green_suggestion(driver):
    try:
        green_elements = driver.find_elements(
            By.CSS_SELECTOR,
            "span.nametoemail-greenlight"
        )

        for element in green_elements:
            email = element.get_attribute("email")
            if email:
                return email.strip()

        return "Not in suggestion list"

    except Exception as e:
        print("Suggestion extraction error:", e)
        return "No Suggestion Found"

def main():
    first_time = not os.path.exists(FIRST_LOGIN_FLAG)

    if first_time:
        # Ensure profile directory exists so we can drop the flag later
        os.makedirs(CHROME_PROFILE, exist_ok=True)

        # 1st time: open a REAL Chrome window (no Selenium) so Google treats it
        # as a normal browser. You log in there once.
        print("First run detected.")
        print("Opening normal Chrome window for ONE‑TIME Gmail login...")

        subprocess.Popen(
            [
                "start",
                "chrome",
                f"--user-data-dir={CHROME_PROFILE}",
                GMAIL_URL,
            ],
            shell=True,
        )

        print(
            "\n1) In the Chrome window that just opened, log in to Gmail normally."
        )
        print("2) After you see your inbox (Compose button visible), come back here.")
        input("3) When you're done logging in, press ENTER in this terminal... ")

        # Mark that login has been completed at least once
        with open(FIRST_LOGIN_FLAG, "w", encoding="utf-8") as f:
            f.write("done")

    # From here on, we assume the profile is already logged‑in.
    driver = get_driver(first_time=False)
    wait = WebDriverWait(driver, 30)

    driver.get(GMAIL_URL)

    init_output()

    with open(INPUT_CSV, "r") as f:
        reader = csv.DictReader(f)

        for row in reader:
            try:
                first = row["firstName"].strip()
                last = row[" lastName"].strip()
                domain = row[" domainName"].strip()

                email = f"{first} {last} @{domain}"
                print(f"Processing: {email}")

                compose_btn = wait.until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "div[role='button'][gh='cm']"))
                )
                compose_btn.click()
                human_pause()

                print("Compose clicked.")
                time.sleep(3)

                to_field = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "input[aria-label='To recipients']"))
                )
                print("to_field located.")
                to_field.clear()
                to_field.send_keys(email)

                human_pause(5, 6)

                suggested = extract_green_suggestion(driver)

                append_output([first, last, domain, suggested])

                # Close compose window
                to_field.send_keys(Keys.ESCAPE)
                human_pause()

            except Exception as e:
                print("Error:", e)
                append_output([first, last, domain, "Not found"])

    print("Automation Completed Successfully")

if __name__ == "__main__":
    main()
    