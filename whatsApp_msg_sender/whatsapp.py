import csv
import requests
import time
import base64
import sys
import os

# ==============================
# PyInstaller-safe path resolver
# ==============================
def resource_path(relative_path):
    """Get absolute path to resource, works for dev and PyInstaller"""
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except AttributeError:
        # Running as a script, use the directory of the script
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    # Check if file exists in the base path, if not try current directory
    full_path = os.path.join(base_path, relative_path)
    if not os.path.exists(full_path):
        # Fallback to current directory (useful when running executable from different location)
        fallback_path = os.path.join(os.path.dirname(sys.executable), relative_path)
        if os.path.exists(fallback_path):
            return fallback_path
        # Last resort: current working directory
        fallback_path = os.path.join(os.getcwd(), relative_path)
        if os.path.exists(fallback_path):
            return fallback_path
    
    return full_path


# ==============================
# Load Config from config.txt
# ==============================
def load_config(filename):
    config = {}
    with open(filename, "r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                config[key.strip()] = value.strip()
    return config


# ---------- Load config safely ----------
try:
    config = load_config(resource_path("config.txt"))
except Exception as e:
    print("❌ Failed to load config.txt:", e)
    input("Press Enter to exit...")
    sys.exit(1)


# ---------- Config values ----------
WHATSAPP_URL = config["WHATSAPP_URL"]
WHATSAPP_API_KEY = config["WHATSAPP_API_KEY"]
SESSION = config["SESSION"]
OWNER_CHATID = config["OWNER_CHATID"]
LIMIT = int(config["LIMIT"])
COUNTRY_CODE = config["COUNTRY_CODE"]

DELAY_SECONDS = 5


# ==============================
# Load CSV safely
# ==============================
CSV_FILE = resource_path("data.csv")

try:
    with open(CSV_FILE, newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        rows = list(reader)
except Exception as e:
    print("❌ Failed to load data.csv:", e)
    input("Press Enter to exit...")
    sys.exit(1)


# ==============================
# headers
# ==============================
HEADERS = {
    "X-Api-Key": WHATSAPP_API_KEY,
    "Content-Type": "application/json"
}

# ==============================
#  session handling
# ==============================
def get_session_status():
    response = requests.get(
        f"{WHATSAPP_URL}/api/sessions",
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()

    for s in response.json():
        if s.get("name") == SESSION:
            return s.get("status")
    return None


def start_session():
    print("🚀 Starting session...")
    response = requests.post(
        f"{WHATSAPP_URL}/api/sessions/start",
        headers=HEADERS,
        json={"name": SESSION},
        timeout=30
    )
    response.raise_for_status()
    print("✅ Start session request sent")


def get_qr_code():
    try:
        print("🔎 Fetching QR from WAHA...")

        response = requests.get(
            f"{WHATSAPP_URL}/api/{SESSION}/auth/qr",
            headers=HEADERS,
            timeout=30
        )

        print("📡 QR API status code:", response.status_code)
        print("📡 Content-Type:", response.headers.get("Content-Type"))

        if response.status_code != 200:
            print("❌ QR API returned non-200")
            return False

        # ✅ WAHA returns RAW IMAGE (PNG)
        if "image" in response.headers.get("Content-Type", ""):
            qr_path = resource_path("whatsapp_login.png")

            with open(qr_path, "wb") as f:
                f.write(response.content)

            print(f"📸 QR image saved at: {qr_path}")
            print("👉 Scan it using WhatsApp → Linked Devices")
            return True

        print("❌ Unexpected QR response type")
        return False

    except Exception as e:
        print("⚠ QR fetch failed:", repr(e))
        return False



# def save_qr_image(qr_base64):
#     qr_data = qr_base64.split(",")[-1]
#     img_bytes = base64.b64decode(qr_data)

#     qr_path = resource_path("whatsapp_login.png")

#     with open(qr_path, "wb") as f:
#         f.write(img_bytes)

#     print(f"📸 QR saved at: {qr_path}")
#     print("👉 Scan it using WhatsApp → Linked Devices")



def wait_for_session():
    while True:
        status = get_session_status()
        print(f"⏳ Session status: {status}")

        if status == "WORKING":
            print("✅ Session is ready")
            return

        if status == "SCAN_QR_CODE":
            print("📢 Session requires QR scan")
            get_qr_code()

        time.sleep(20)


# ---------- Ensure server is ready ----------
try:
    status = get_session_status()
except Exception as e:
    print("server not reachable:", e)
    input("Press Enter to exit...")
    sys.exit(1)

if status is None or status == "STOPPED":
    start_session()
    wait_for_session()

elif status == "SCAN_QR_CODE":
    print("📢 Session already waiting for QR")
    wait_for_session()

elif status == "WORKING":
    print("✅ Session is already running")

else:
    print("⚠ Unknown session status:", status)
    wait_for_session()


# ==============================
# Messaging functions
# ==============================
def send_text(chat_id, text):
    response = requests.post(
        f"{WHATSAPP_URL}/api/sendText",
        json={
            "session": SESSION,
            "chatId": chat_id,
            "text": text
        },
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()


def forward_message(target_chat_id, message_id):
    response = requests.post(
        f"{WHATSAPP_URL}/api/forwardMessage",
        headers=HEADERS,
        json={
            "session": SESSION,
            "chatId": target_chat_id,
            "messageId": message_id
        },
        timeout=30
    )
    response.raise_for_status()


def get_last_messages(chat_id, limit):
    url = f"{WHATSAPP_URL}/api/{SESSION}/chats/{chat_id}/messages"

    response = requests.get(
        url,
        headers=HEADERS,
        params={
            "limit": limit,
            "sortOrder": "desc",
            "downloadMedia": False
        },
        timeout=30
    )
    response.raise_for_status()
    return response.json()


def forward_last_messages(owner_chat_id, target_chat_id, count):
    messages = get_last_messages(owner_chat_id, limit=count)

    if not messages:
        print("⚠ No messages to forward")
        return

    for msg in reversed(messages):
        msg_id = msg.get("id")
        if not msg_id:
            continue

        forward_message(target_chat_id, msg_id)
        print("➡ Forwarding message")
        time.sleep(5)


# ==============================
# MAIN LOOP
# ==============================
for i in range(1, len(rows)):
    try:
        mobile, name, msg, status = rows[i]
    except ValueError:
        print(f"⚠ Skipping row {i + 1}: invalid format")
        continue

    if status.strip().lower() == "sent":
        continue

    chat_id = f"{COUNTRY_CODE}{mobile}@c.us"
    message = msg.replace("{full name}", name)

    try:
        print(f"📤 Sending to {chat_id}")
        send_text(chat_id, message)
        time.sleep(DELAY_SECONDS)

        print(f"📤 Forwarding last {LIMIT} messages")
        forward_last_messages(OWNER_CHATID, chat_id, LIMIT)

        rows[i][3] = "sent"
        print("✅ Sent successfully")

    except Exception as e:
        rows[i][3] = "failed"
        print("❌ Failed:", e)


# ==============================
# Save CSV back
# ==============================
with open(CSV_FILE, "w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerows(rows)

print("🎉 Script Completed")
input("Press Enter to exit...")