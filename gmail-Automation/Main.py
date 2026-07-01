import csv
import os
import random
import subprocess
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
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
USE_HEADLESS = False  # temporary: set True to run Chrome headless again

OUTPUT_HEADER = ["firstName", "lastName", "domainName", "suggested_email"]
INPUT_HEADER = ["firstName", "lastName", "domainName", "suggestion"]
SUGGESTION_SKIP_VALUES = {
    "",
    "not in suggestion list",
    "no suggestion found",
    "not found",
}

# ========================================== #

def get_column(row, *names):
    for name in names:
        if name in row:
            return (row[name] or "").strip()
    return ""

def set_column(row, names, value):
    for name in names:
        if name in row:
            row[name] = value
            return
    row[names[0]] = value

def get_first(row):
    return get_column(row, "firstName")

def get_last(row):
    return get_column(row, "lastName", " lastName")

def get_domain(row):
    return get_column(row, "domainName", " domainName")

def get_suggestion(row):
    return get_column(row, "suggestion", " suggestion")

def set_suggestion(row, value):
    set_column(row, ["suggestion", " suggestion"], value)

def is_valid_suggestion(value):
    s = value.strip()
    if not s:
        return False
    return s.lower() not in SUGGESTION_SKIP_VALUES

def needs_processing(row):
    suggestion = get_suggestion(row)
    if not suggestion:
        return True
    return suggestion.lower() == "not in suggestion list"

def get_driver(first_time: bool):
    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={os.path.abspath(CHROME_PROFILE)}")
    options.add_argument(f"--remote-debugging-port={DEBUG_PORT}")
    options.add_argument("--remote-allow-origins=*")
    options.add_argument("--window-size=1920,1080")
    if USE_HEADLESS and not first_time:
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
    return webdriver.Chrome(options=options)

def human_pause(a=2, b=3):
    time.sleep(random.uniform(a, b))

def normalize_input_row(row):
    data = {
        "firstName": get_first(row),
        "lastName": get_last(row),
        "domainName": get_domain(row),
        "suggestion": get_suggestion(row),
    }
    reachable = get_column(row, "is_reachable", " is_reachable")
    if reachable or "is_reachable" in row or " is_reachable" in row:
        data["is_reachable"] = reachable
    return data

def load_input_rows():
    with open(INPUT_CSV, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    for row in rows:
        if "suggestion" not in row and " suggestion" not in row:
            row["suggestion"] = ""
    return rows

def save_input_rows(rows):
    normalized = [normalize_input_row(row) for row in rows]
    header = list(INPUT_HEADER)
    if any("is_reachable" in row for row in normalized):
        header.append("is_reachable")
    with open(INPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(normalized)

def load_output_rows():
    rows = []
    if not os.path.exists(OUTPUT_CSV):
        return rows
    with open(OUTPUT_CSV, "r", newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        first_line = next(reader, None)
        if not first_line:
            return rows
        if first_line[0].strip().lower() == "firstname":
            data_rows = reader
        else:
            data_rows = [first_line, *reader]
        for row in data_rows:
            if len(row) >= 4:
                rows.append(row[:4])
    return rows

def upsert_output(output_rows, first, last, domain, suggested):
    if not is_valid_suggestion(suggested):
        return False
    key = (first.strip(), last.strip(), domain.strip())
    row_data = [first, last, domain, suggested]
    for i, row in enumerate(output_rows):
        if len(row) >= 3 and (row[0].strip(), row[1].strip(), row[2].strip()) == key:
            output_rows[i] = row_data
            return True
    output_rows.append(row_data)
    return True

def save_output_rows(rows):
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(OUTPUT_HEADER)
        writer.writerows(rows)

def extract_green_suggestion(driver):
    try:
        green_elements = driver.find_elements(
            By.CSS_SELECTOR,
            "span.nametoemail-greenlight",
        )
        for element in green_elements:
            email = element.get_attribute("email")
            if email:
                return email.strip()
        return "Not in suggestion list"
    except Exception as e:
        print("Suggestion extraction error:", e)
        return "No Suggestion Found"

def process_row_suggestion(driver, wait, first, last, domain):
    email = f"{first} {last} @{domain}"
    print(f"Processing suggestion: {email}")

    compose_btn = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "div[role='button'][gh='cm']"))
    )
    compose_btn.click()
    human_pause()

    to_field = wait.until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "input[aria-label='To recipients']"))
    )
    to_field.clear()
    to_field.send_keys(email)
    human_pause(5, 6)

    suggested = extract_green_suggestion(driver)
    to_field.send_keys(Keys.ESCAPE)
    human_pause()
    return suggested

def main():
    first_time = not os.path.exists(FIRST_LOGIN_FLAG)

    if first_time:
        os.makedirs(CHROME_PROFILE, exist_ok=True)
        print("First run detected.")
        print("Opening normal Chrome window for ONE-TIME Gmail login...")
        subprocess.Popen(
            [
                "start",
                "chrome",
                f"--user-data-dir={os.path.abspath(CHROME_PROFILE)}",
                f"--remote-debugging-port={DEBUG_PORT}",
                GMAIL_URL,
            ],
            shell=True,
        )
        print("\n1) In the Chrome window that just opened, log in to Gmail normally.")
        print("2) After you see your inbox (Compose button visible), come back here.")
        input("3) When you're done logging in, press ENTER in this terminal... ")
        with open(FIRST_LOGIN_FLAG, "w", encoding="utf-8") as f:
            f.write("done")

    rows = load_input_rows()
    output_rows = load_output_rows()
    needs_gmail = any(needs_processing(row) for row in rows)

    driver = None
    wait = None
    if needs_gmail:
        driver = get_driver(first_time=False)
        wait = WebDriverWait(driver, 30)
        driver.get(GMAIL_URL)

    for row in rows:
        first = get_first(row)
        last = get_last(row)
        domain = get_domain(row)

        if not needs_processing(row):
            print(f"Skipping (already has suggestion): {first} {last} @{domain} -> {get_suggestion(row)}")
            if is_valid_suggestion(get_suggestion(row)):
                if upsert_output(output_rows, first, last, domain, get_suggestion(row)):
                    save_output_rows(output_rows)
            continue

        try:
            suggested = process_row_suggestion(driver, wait, first, last, domain)
            set_suggestion(row, suggested)
            save_input_rows(rows)

            if upsert_output(output_rows, first, last, domain, suggested):
                save_output_rows(output_rows)

        except Exception as e:
            print("Error:", e)
            set_suggestion(row, "Not found")
            save_input_rows(rows)

    if driver:
        driver.quit()

    print("Suggestion automation completed successfully")
    print("Run check_reachable.py to verify suggested emails.")

if __name__ == "__main__":
    main()
