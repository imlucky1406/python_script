import os
import time
import subprocess
from selenium import webdriver
from datetime import datetime
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ================== PATHS & CONFIG ==================

MAIN_DIR = os.path.dirname(os.path.abspath(__file__))

CHROME_PROFILE_DIR = os.path.join(MAIN_DIR, "chrome_profile")
DEBUG_PORT = "8989"

LOGIN_URL = "https://monovm.titan.email/login/"
INBOX_URL_KEYWORD = "/mail"

CONFIG_FILE = os.path.join(MAIN_DIR, "test_email_config.txt")
LOG_FILE = os.path.join(MAIN_DIR, "inbox_log.txt")

CHECK_INTERVAL = 20  # seconds

# ===================================================

def open_chrome_profile():
    """Open Chrome with remote debugging & custom profile"""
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


def read_credentials():
    creds = {}
    with open(CONFIG_FILE, "r") as f:
        for line in f:
            if "=" in line:
                key, value = line.strip().split("=", 1)
                creds[key.strip()] = value.strip()

    email = creds.get("email")
    password = creds.get("password")
    imap_server = creds.get("imap_server")
    imap_port = int(creds.get("imap_port", 993))

    if not email or not password:
        raise ValueError(" Email or password missing in config file")

    return email, password, imap_server, imap_port


def start_browser():
    options = Options()
    options.add_experimental_option(
        "debuggerAddress", f"127.0.0.1:{DEBUG_PORT}"
    )
    options.add_argument("--start-maximized")

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=options
    )
    return driver

#---------log in ----------
def login(driver, email, password):
    driver.get(LOGIN_URL)
    time.sleep(6)

    # Already logged in
    if INBOX_URL_KEYWORD in driver.current_url:
        print(" Already logged in")
        return

    print(" Logging in using ENTER keys...")

    email_input = driver.find_element(By.XPATH, '//*[@id="root"]/div/div[1]/div[2]/form/div[1]/div[2]/input')
    email_input.send_keys(email)
    email_input.send_keys(Keys.ENTER)

    time.sleep(3)

    password_input = driver.find_element(By.XPATH, '/html/body/div/div/div[1]/div[2]/form/div[2]/div[2]/input')
    password_input.send_keys(password)
    password_input.send_keys(Keys.ENTER)

    time.sleep(10)

    if INBOX_URL_KEYWORD in driver.current_url:
        print(" Login successful")
    else:
        print(" Login failed (check credentials / OTP)")


def write_log(line):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_inbox_mails(driver):
    print("📩 Reading inbox mails...")
    mails = []

    wait = WebDriverWait(driver, 20)

    # Inbox rows (latest email is usually first)
    rows = wait.until(
        EC.presence_of_all_elements_located(
            (By.XPATH, '//div[contains(@class,"list-item") and contains(@class,"list-tabular-item")]')
        )
    )

    for row in rows[:1]: 
        try:
            # Click latest email
            driver.execute_script("arguments[2].click();", row)

            # Wait for mail content to load
            sender = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, '//*[@id="message-list"]/div[2]/div[2]/div/div/div[3]/div/div/header/div[3]/span/span/span[2]')
                )
            ).text.strip()

            preview = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, '//*[@id="inbox-html-wrapper"]/pre')
                )
            ).text.strip()

            time_text = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, '//*[@id="message-list"]/div[2]/div[2]/div/div/div[3]/div/div/header/div[2]/div[1]')
                )
            ).text.strip()

            print(f"✉ Found mail from: {sender} | preview: {preview} | time: {time_text}")

            mails.append({
                "sender": sender,
                "message": preview,
                "time_text": time_text
            })

            time.sleep(1)

        except Exception as e:
            print("❌ Error reading mail:", e)
            continue

    return mails


def start_inbox_logger(driver):
    wait = WebDriverWait(driver, 30)

    print("📥 Waiting for inbox to load...")

    # =========== inbox rows ==========
    rows = wait.until(
        EC.presence_of_all_elements_located(
            (By.XPATH, '//div[contains(@class,"list-item") and contains(@class,"list-tabular-item")]')
        )
    )

    # ======== Click latest email ==========
    latest_email = rows[0]
    driver.execute_script("arguments[0].click();", latest_email)

    # ======= Extract sender and message ==========
    sender = wait.until(
        EC.presence_of_element_located(
            (By.XPATH, '//*[@id="message-list"]/div[2]/div[2]/div/div/div[3]/div/div/header/div[3]/span/span/span[2]')
        )
    ).text.strip()
    print(sender)

    message = wait.until(
    EC.presence_of_element_located(
        (By.XPATH, '//*[@id="sheet-container"]/div[2]/div[2]/div/div[2]/div[1]/div/div[1]/div[2]/div/div[1]/div[2]/div/div/div[2]/div[1]/div/div[2]/div/div[2]/div[3]/div[1]/div')
        )
    ).text.strip()
    print(message)


    # ============== Time stamp ===================
    date_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ============== Log format ==============
    log_line = f"[{date_time}] {sender} {message}"

    # ========= Write log =================
    with open("inbox_log.txt", "a", encoding="utf-8") as f:
        f.write(log_line + "\n")

    print("✅ Logged:", log_line)


    return {
        "sender": sender,
        "message": message,
        "time": date_time
    }

# ======================= last log ==============================

def get_last_inbox_log():
    if not os.path.exists("inbox_log.txt"):
        return None

    with open("inbox_log.txt", "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]
    return lines[-1] if lines else None

# -----------------------------msgsage from log -----------------------------

def extract_message_from_log(line):
    # Format: [time] <sender>  message
    if ">" not in line:
        return None
    return line.split(">", 1)[1].strip()



# ===================== MAIN =====================

if __name__ == "__main__":
    print(" Opening Chrome with custom profile...")
    open_chrome_profile()

    email, password, imap_server, imap_port = read_credentials()

    print(f" Email: {email}")
    print(f" IMAP: {imap_server}:{imap_port}")

    driver = start_browser()
    login(driver, email, password)

    start_inbox_logger(driver)

    # -----------------------------------

    last_log = get_last_inbox_log()

    if last_log:
        message = extract_message_from_log(last_log)
        print("Latest Inbox Message:")
        print(f"OTP = {message}")
    else:
        print("No inbox logs found yet.")