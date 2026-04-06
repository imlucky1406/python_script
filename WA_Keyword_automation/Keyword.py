import asyncio
import hashlib
import pandas as pd
import json
import os
from playwright.async_api import async_playwright, TimeoutError, Playwright
import re

# Config - UPDATE THESE
GROUP_TITLE = 'Q'  # Exact or partial
TARGET_CHAT = 'Me'      # Exact or partial
KEYWORDS_FILE = 'keywords.csv'
STATE_FILE = 'last_msgs.json'

keywords = pd.read_csv(KEYWORDS_FILE)['keyword'].str.lower().tolist()
print(f"Loaded {len(keywords)} keywords: {keywords[:5]}...")  # Debug

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, 'r') as f:
            return set(json.load(f))
    return set()

def save_state(state):
    with open(STATE_FILE, 'w') as f:
        json.dump(list(state), f)

last_msg_ids = load_state()

async def main():
    playwright: Playwright = None
    browser = None
    page = None

    try:
        playwright = await async_playwright().start()

        # ✅ PERSISTENT SESSION (One-Time Login Fix)
        browser = await playwright.chromium.launch_persistent_context(
            user_data_dir="whatsapp_session",  # folder will store login session
            headless=False,
            slow_mo=300
        )

        page = browser.pages[0] if browser.pages else await browser.new_page()

        print("Opening WhatsApp Web...")
        await page.goto("https://web.whatsapp.com")

        print("Scan QR code if required...")

        # ✅ Updated stable selector after login
        await page.wait_for_selector('div[role="grid"]', timeout=120000)

        print("Logged in successfully!")

        # -------------------------------
        # Open group
        # -------------------------------
        print(f"Searching for group: {GROUP_TITLE}")
        await page.wait_for_selector('div[contenteditable="true"]', timeout=10000)

        await page.fill('div[contenteditable="true"]', GROUP_TITLE)
        await page.wait_for_selector(f'span[title*="{GROUP_TITLE}"]', timeout=10000)
        await page.click(f'span[title*="{GROUP_TITLE}"]')

        print("Opened group chat.")

        # -------------------------------
        # Main Loop
        # -------------------------------

        while True:
            try:
                await page.wait_for_selector('div.copyable-text', timeout=10000)

                # Get all message bubbles
                messages = await page.query_selector_all('div.copyable-text')

                if not messages:
                    await asyncio.sleep(5)
                    continue

                # Only take the LAST message
                last_elem = messages[-1]

                msg_text = (await last_elem.inner_text()).strip()
                meta = await last_elem.get_attribute("data-pre-plain-text") or ""

                unique_string = msg_text + meta
                msg_id = hashlib.md5(unique_string.encode()).hexdigest()

                # If already processed → skip
                if msg_id in last_msg_ids:
                    await asyncio.sleep(5)
                    continue

                print("New Message:", msg_text)


                words = re.findall(r'\b\w+\b', msg_text.lower())
                matched_keywords = list(set(words) & set(keywords))

                if matched_keywords:
                    print(f"KEYWORD MATCH ({', '.join(matched_keywords)}): {msg_text}")

                    # Check keyword
                    try:
                        # Open search (top search bar)
                        await page.keyboard.press("Control+K")
                        await asyncio.sleep(0.5)

                        search_box = page.locator('div[role="textbox"]').first

                        # Clear search
                        await search_box.click()
                        await page.keyboard.press("Control+A")
                        await page.keyboard.press("Backspace")

                        # Type target chat
                        await search_box.type(TARGET_CHAT, delay=50)
                        await asyncio.sleep(1)

                        # Open chat
                        await page.keyboard.press("Enter")
                        await asyncio.sleep(1)

                        # Send the matched message text
                        message_box = page.locator('div[role="textbox"]').last
                        await message_box.click()
                        await message_box.type(msg_text, delay=20)

                        await page.keyboard.press("Enter")

                        print("Message sent successfully!")

                        # Return back to original group
                        await page.keyboard.press("Control+K")
                        await asyncio.sleep(0.5)

                        await search_box.click()
                        await page.keyboard.press("Control+A")
                        await page.keyboard.press("Backspace")
                        await search_box.type(GROUP_TITLE, delay=50)
                        await asyncio.sleep(1)
                        await page.keyboard.press("Enter")

                    except Exception as e:
                        print("Send failed:", e)

                # Save processed message
                last_msg_ids.add(msg_id)
                save_state(last_msg_ids)

            except Exception as e:
                print("Loop error:", e)

            await asyncio.sleep(5)


    except Exception as e:
        print(f"Fatal error: {e}")

    finally:
        if browser:
            await browser.close()
        if playwright:
            await playwright.stop()
            
if __name__ == "__main__":
    asyncio.run(main())
