## Gmail Name-to-Email Suggestion Automation

This project is a Python-based browser automation tool that uses Gmail’s web interface to **discover likely email addresses** for a list of people.  
For each person (first name, last name, company domain), it:

- Opens Gmail
- Clicks **Compose**
- Types a candidate address into the **To** field
- Reads the **green suggestion** that a browser extension adds (elements with `span.nametoemail-greenlight`)
- Saves the suggested email into an output CSV file

The script is built so that you **log into Gmail once manually** using a dedicated Chrome profile. After that, all runs can be **headless** (no visible browser window) while reusing the logged‑in profile.

---

### 1. Features

- **Bulk processing from CSV**: Reads many contacts at once from `input.csv`.
- **Automated Gmail interaction**:
  - Navigates to Gmail inbox.
  - Clicks the **Compose** button.
  - Types a generated string like `first last @domain` into the **To** field.
- **Extension‑based suggestion reading**:
  - Looks for `span.nametoemail-greenlight` elements.
  - Extracts the `email` attribute as the suggested email address.
- **CSV output generation**:
  - Writes `firstName`, `lastName`, `domainName`, and `suggestedEmail` into `output.csv`.
- **One‑time login workflow**:
  - First run: opens a normal Chrome window for manual Gmail login.
  - Later runs: use **headless** Chrome with the same profile.
- **Human‑like timing**: Random delays between actions to reduce flakiness and mimic real behavior.

---

### 2. Tech Stack

- **Language**: Python 3
- **Libraries / Modules**:
  - `selenium` (Chrome WebDriver)
  - Standard library: `csv`, `time`, `random`, `os`, `subprocess`
- **Browser**: Google Chrome
- **Automation Driver**: ChromeDriver (used by Selenium)
- **Platform**: Windows (uses `start chrome` via `subprocess`)

---

### 3. Folder Structure

Current project layout:

```text
gmail-Automation/
├─ Main.py          # Main automation script
├─ input.csv        # Input data: firstName, lastName, domainName
├─ output.csv       # (Generated) Results with suggestedEmail
├─ .gitignore       # Ignores chrome_profile/ (Chrome user data)
└─ chrome_profile/  # (Created at runtime) Custom Chrome profile directory
```

Notes:

- `chrome_profile/` is created automatically and is ignored by git (listed in `.gitignore`).
- `output.csv` is created/updated when the script runs.

---

### 4. Installation

- **Python 3**: Install Python 3 and ensure it’s available in your `PATH`.
- **(Optional) Virtual environment**:

  ```bash
  python -m venv venv
  venv\Scripts\activate
  ```

- **Install required Python packages**:

  ```bash
  pip install selenium
  ```

- **Install Google Chrome**: Install the latest stable Google Chrome.

- **Install ChromeDriver**:
  - Download ChromeDriver that matches your Chrome version.
  - Put `chromedriver.exe` somewhere on your `PATH`.

- **Check `input.csv`**: Ensure `input.csv` exists and follows the format described below.

---

### 5. How to Run the Project

From the `gmail-Automation` directory:

```bash
python Main.py
```

Behavior:

- **First run**:
  - Creates `chrome_profile/` if it does not exist.
  - Opens a **normal** Chrome window pointing to `https://mail.google.com/` with `--user-data-dir=chrome_profile`.
  - In the terminal, prints instructions to log in and press ENTER when the inbox is visible.
  - After ENTER, saves a `first_login_done.flag` in `chrome_profile/`, then starts automation.

- **Subsequent runs**:
  - Assumes Gmail is already logged in for `chrome_profile/`.
  - Starts **headless** Chrome via Selenium using `--user-data-dir=chrome_profile`.
  - Navigates to Gmail and runs the full automation without showing a visible browser window.

---

### 6. First-Time Setup Instructions (Important)

Because Google often blocks direct automated login (“This browser or app may not be secure”), the first run always uses a **real Chrome window** (not Selenium) for manual login.

- **Step 1 – Run the script**

  ```bash
  python Main.py
  ```

- **Step 2 – Chrome opens for login**
  - A normal Chrome window opens with:
    - `--user-data-dir=chrome_profile`
    - URL: `https://mail.google.com/`
  - In that window, log into Gmail using your account.
  - Complete any 2FA / security prompts.
  - Wait until the Gmail inbox is fully loaded and the **Compose** button is visible.

- **Step 3 – Confirm in the terminal**
  - The terminal will display steps telling you to press ENTER once the inbox is visible.
  - After you see your Gmail inbox in that Chrome window, return to the terminal and press ENTER.

- **Step 4 – Profile flag**
  - The script creates `first_login_done.flag` under `chrome_profile/`, indicating that the profile is now authenticated.
  - Future runs skip manual login and go directly to headless mode.

---

### 7. Input File Format

- **File**: `input.csv`  
- **Encoding**: UTF‑8  
- **Header row** (must match exactly as in the sample file):

  ```text
  firstName, lastName, domainName
  ```

- **Example contents**:

  ```text
  firstName, lastName, domainName
  steve, jobs, apple.com
  sundar, pichai, google.com
  larry, page, google.com
  sergey, brin, google.com
  ```

- **Columns**:
  - `firstName`: Person’s first name (e.g., `steve`)
  - `lastName`: Person’s last name (e.g., `jobs`)
  - `domainName`: Company or organization domain (e.g., `apple.com`)

Implementation detail: `Main.py` uses `csv.DictReader` and currently accesses values with keys like `"firstName"`, `" lastName"`, and `" domainName"`, so you should keep the header format exactly as shipped unless you also update the code.

---

### 8. Output File Format

- **File**: `output.csv`  
- **Encoding**: UTF‑8  
- **Created automatically** if it does not exist.

- **Header row**:

  ```text
  firstName, lastName, domainName, suggestedEmail
  ```

- **Columns**:
  - `firstName`: Copied from input.
  - `lastName`: Copied from input.
  - `domainName`: Copied from input.
  - `suggestedEmail`:
    - The first non‑empty `email` attribute from elements matching `span.nametoemail-greenlight`, or
    - `"Not in suggestion list"` / `"No Suggestion Found"` / `"Not found"` in fallback/error cases.

Each row in `input.csv` produces one row in `output.csv`.

---

### 9. How the Code Works (Step‑by‑Step)

All logic lives in `Main.py`:

- **Config**:
  - Defines `INPUT_CSV`, `OUTPUT_CSV`, `CHROME_PROFILE`, `FIRST_LOGIN_FLAG`, and `GMAIL_URL`.

- **First‑run detection**:
  - Checks `os.path.exists(FIRST_LOGIN_FLAG)` to see whether login has been done before.

- **First‑time login flow**:
  - If no flag:
    - Ensures `chrome_profile/` exists.
    - Launches normal Chrome (not Selenium) using:
      - `start chrome --user-data-dir=chrome_profile https://mail.google.com/`
    - Asks you to log in manually and press ENTER when done.
    - Writes `first_login_done.flag` to remember the login.

- **WebDriver startup**:
  - Calls `get_driver(first_time=False)`:
    - Always uses `--user-data-dir=chrome_profile`.
    - Adds `--headless=new`, `--disable-gpu`, and a fixed window size for headless.
    - Returns a `webdriver.Chrome` instance.

- **Navigate to Gmail**:
  - `driver.get(GMAIL_URL)` to open Gmail inbox in the authenticated profile.

- **Initialize output**:
  - `init_output()` creates `output.csv` and writes a header if needed.

- **Read and process input**:
  - Opens `input.csv` with `csv.DictReader`.
  - For each row:
    - Extracts `firstName`, `lastName`, `domainName`.
    - Builds a candidate string: `f"{first} {last} @{domain}"`.

- **Automate Gmail UI for each row**:
  - Waits for and clicks the **Compose** button (`div[role='button'][gh='cm']`).
  - Waits for the **To** field (`input[aria-label='To recipients']`).
  - Clears the field and types the candidate string.
  - Waits a few seconds for extension suggestions.

- **Extract green suggestion**:
  - `extract_green_suggestion(driver)`:
    - Finds all `span.nametoemail-greenlight` elements.
    - Reads the `email` attribute from each, returning the first non‑empty value.
    - On no matches, returns a descriptive fallback string.

- **Write result and close compose**:
  - Appends `[first, last, domain, suggested]` to `output.csv`.
  - Sends `ESCAPE` to the **To** field to close the compose window.

- **Finish**:
  - After processing all rows, prints `Automation Completed Successfully`.

---

### 10. Important Notes and Warnings

- **Gmail / Google policies**:
  - This script automates actions in Gmail’s web UI. Use it only in compliance with Google’s terms and any organizational policies.

- **Account safety**:
  - Prefer a dedicated Gmail account for this automation.
  - Avoid using accounts with highly sensitive data without a security review.

- **Dependency on extension DOM**:
  - The script assumes some extension (such as NameToEmail) injects `span.nametoemail-greenlight` elements with an `email` attribute.
  - If that extension is not installed or its DOM structure changes, suggestion extraction will fail and you will see fallback texts in `suggestedEmail`.

- **UI selector fragility**:
  - The code depends on specific CSS selectors for Gmail UI:
    - Compose button: `div[role='button'][gh='cm']`
    - To field: `input[aria-label='To recipients']`
  - If Gmail changes its UI, you may need to update these selectors.

- **CSV header spacing**:
  - The current implementation reads dictionary keys with spaces (e.g., `" lastName"`). Keep your headers identical to the example `input.csv`, or adjust the key names in `Main.py`.

- **Headless debugging**:
  - Headless Chrome is harder to debug. For investigation, temporarily remove `--headless=new` from `get_driver` to watch the browser actions.

---

### 11. Troubleshooting

- **“Couldn’t sign you in / This browser or app may not be secure”**
  - **Cause**: Trying to log into Google directly in a Selenium‑controlled browser.
  - **Fix**:
    - Always use the built‑in first‑time login flow:
      - Run `python Main.py`.
      - Let it open a normal Chrome window.
      - Log in manually to Gmail.
      - Press ENTER only after the inbox is visible.

- **No green suggestions / all rows show “Not in suggestion list”**
  - **Check**:
    - That the relevant extension is installed and active in the `chrome_profile` Chrome.
    - That manually typing a candidate email in Gmail’s **To** field (using the same profile) shows a green suggestion.
  - If the extension’s HTML or class names changed, update `extract_green_suggestion` accordingly.

- **`KeyError` when reading CSV**
  - Make sure `input.csv` headers match the shipped example exactly (including spacing).
  - If you change header names, update the dictionary keys used in `Main.py`.

- **Chrome or ChromeDriver not found / WebDriver errors**
  - Ensure:
    - Google Chrome is installed.
    - `chromedriver.exe` is installed and the version matches your Chrome.
    - `chromedriver.exe` is on your `PATH`.

- **Headless behavior differs from visible Chrome**
  - For debugging:
    - Remove or comment out `options.add_argument("--headless=new")` in `get_driver`.
    - Run `python Main.py` and watch what the browser does.
    - Once resolved, restore headless mode for automated runs.

---

This README is based solely on the current contents of `Main.py`, `.gitignore`, `input.csv`, and the generated `output.csv`/`chrome_profile/` structure. Update it if you change the code, add new files, or alter behavior.
