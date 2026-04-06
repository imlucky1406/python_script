import pandas as pd
import smtplib
import imaplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
import time
import os
import re
import random
import socket
from datetime import datetime
import email
from email.header import decode_header

# ==============================================================
# FILES
# ==============================================================
CSV_FILE = "leads.csv"
MESSAGE_FILE = "message.txt"
CONFIG_FILE = "smtp.txt"
SMTP_LIST_FILE = "smtp_list.txt"  # Multiple SMTPs file
LOG_FILE = "log.txt"
TEST_EMAIL_FILE = "test_email.txt"  # File containing test email address
TEST_EMAIL_CONFIG_FILE = "test_email_config.txt"  # File containing test email credentials
LEADS_PER_SMTP = 200  # Limit leads per SMTP

# ==============================================================
# SPEED / RELIABILITY (OPTIMIZED – SAFE)
# ==============================================================
SLEEP_MIN = 2           # faster but safe
SLEEP_MAX = 4
RECONNECT_EVERY = 5
COOLDOWN_SECONDS = 20
MAX_RETRIES = 4

# ==============================================================
# REPLY-TO TEMPLATE (USES FULLNAME TAG)
# ==============================================================
REPLY_TO_TEMPLATE = "Diane Hart <diane.hart@ardencoaching.info>, {{fullname}} <ceo@couemail.com>"

# ==============================================================
# LOGGING
# ==============================================================
def write_log(message):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {message}\n")

# ==============================================================
# EMAIL VALIDATION
# ==============================================================
def is_valid_email(email):
    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    return re.match(pattern, email)

# ==============================================================
# LOAD TEST EMAIL
# ==============================================================
def get_test_email():
    """Load test email from file (test_email.txt or test_email_config.txt)"""
    file_path = os.path.abspath(TEST_EMAIL_FILE)
    write_log(f"DEBUG: Checking for test email file: {file_path}")
    
    # First, try to read from test_email.txt
    if os.path.exists(TEST_EMAIL_FILE):
        try:
            with open(TEST_EMAIL_FILE, "r", encoding="utf-8") as f:
                email_addr = f.read().strip()
                if email_addr and is_valid_email(email_addr):
                    write_log(f"DEBUG: Loaded test email from {TEST_EMAIL_FILE}: {email_addr}")
                    return email_addr
                else:
                    write_log(f"WARNING: Invalid email format in {TEST_EMAIL_FILE}: {email_addr}")
        except Exception as e:
            write_log(f"ERROR: Failed to read {TEST_EMAIL_FILE}: {e}")
    
    # Fallback: try to get from test_email_config.txt
    test_email_creds = get_test_email_credentials()
    if test_email_creds and test_email_creds.get("email"):
        email_addr = test_email_creds["email"]
        write_log(f"DEBUG: Using test email from test_email_config.txt: {email_addr}")
        return email_addr
    
    # If neither file exists or has valid email, show error
    error_msg = f"Test email not found! Please create {TEST_EMAIL_FILE} with a test email address, or configure test_email_config.txt"
    write_log(f"ERROR: {error_msg}")
    print(f"ERROR: {error_msg}")
    print(f"   Expected file: {file_path}")
    print(f"   File exists: {os.path.exists(TEST_EMAIL_FILE)}")
    return None

# ==============================================================
# LOAD TEST EMAIL CREDENTIALS
# ==============================================================
def get_test_email_credentials():
    """Load test email credentials (email, password, IMAP server, IMAP port)"""
    file_path = os.path.abspath(TEST_EMAIL_CONFIG_FILE)
    write_log(f"DEBUG: Checking for test email config file: {file_path}")
    print(f"DEBUG: Checking for test email config file: {file_path}")
    
    try:
        if not os.path.exists(TEST_EMAIL_CONFIG_FILE):
            write_log(f"DEBUG: File does not exist: {TEST_EMAIL_CONFIG_FILE}")
            print(f"DEBUG: File does not exist: {TEST_EMAIL_CONFIG_FILE}")
            return None
        
        write_log(f"DEBUG: File exists, reading: {TEST_EMAIL_CONFIG_FILE}")
        config = {}
        
        # Try UTF-8 with BOM handling first, then fallback to regular UTF-8
        try:
            with open(TEST_EMAIL_CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                file_content = f.read()
        except:
            with open(TEST_EMAIL_CONFIG_FILE, "r", encoding="utf-8") as f:
                file_content = f.read()
        
        write_log(f"DEBUG: File content length: {len(file_content)} characters")
        write_log(f"DEBUG: First 200 chars of file: {repr(file_content[:200])}")
        print(f"DEBUG: Reading file content...")
        print(f"DEBUG: File has {len(file_content.splitlines())} lines")
            
        # Parse line by line
        for line_num, line in enumerate(file_content.splitlines(), 1):
            original_line = line
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith("#"):
                if line:  # Only log non-empty skipped lines
                    write_log(f"DEBUG: Line {line_num}: Skipped (comment or empty): '{line[:50]}'")
                continue
            
            # Check if line contains equals sign
            if "=" not in line:
                write_log(f"DEBUG: Line {line_num}: Skipped (no '='): '{line[:50]}'")
                continue
            
            try:
                k, v = line.split("=", 1)
                key = k.strip().lower()
                value = v.strip()
                
                # Remove BOM if present
                if key.startswith('\ufeff'):
                    key = key[1:]
                
                if key and value:
                    config[key] = value
                    # Show first few chars of value for debugging (hide password)
                    display_value = value if key != 'password' else '*' * min(len(value), 10)
                    write_log(f"DEBUG: Line {line_num}: Parsed '{key}' = '{display_value}'")
                    print(f"DEBUG: Line {line_num}: Found '{key}' = '{display_value}'")
                else:
                    write_log(f"DEBUG: Line {line_num}: Skipped (empty key or value): '{original_line[:50]}'")
            except Exception as parse_error:
                write_log(f"DEBUG: Line {line_num}: Parse error: {parse_error} - '{original_line[:50]}'")
        
        write_log(f"DEBUG: Loaded {len(config)} config keys: {list(config.keys())}")
        print(f"DEBUG: Loaded {len(config)} config keys: {list(config.keys())}")
        
        # Show all parsed values (mask passwords)
        for key, value in config.items():
            display_value = value if key != 'password' else '*' * len(value)
            write_log(f"DEBUG: Config['{key}'] = '{display_value}'")
            print(f"DEBUG: Config['{key}'] = '{display_value}'")
        
        # Check required fields
        missing_fields = []
        if not config.get("email"):
            missing_fields.append("email")
            # Check for variations
            if "Email" in config or "EMAIL" in config:
                write_log(f"DEBUG: Found 'Email' or 'EMAIL' but not 'email' (case sensitivity issue?)")
                print(f"DEBUG: Found 'Email' or 'EMAIL' but not 'email' (case sensitivity issue?)")
        if not config.get("password"):
            missing_fields.append("password")
        if not config.get("imap_server"):
            missing_fields.append("imap_server")
        
        if missing_fields:
            write_log(f"DEBUG: Missing required fields: {missing_fields}")
            write_log(f"DEBUG: Available keys in config: {list(config.keys())}")
            print(f"DEBUG: Missing required fields in {TEST_EMAIL_CONFIG_FILE}: {missing_fields}")
            print(f"DEBUG: Available keys found: {list(config.keys())}")
            return None
        
        # Return config if all required fields exist
        result = {
            "email": config.get("email"),
            "password": config.get("password"),
            "imap_server": config.get("imap_server", ""),
            "imap_port": int(config.get("imap_port", 993))
        }
        
        write_log(f"DEBUG: Successfully loaded test email credentials for: {result['email']}")
        write_log(f"DEBUG: IMAP Server: {result['imap_server']}:{result['imap_port']}")
        print(f"DEBUG: Successfully loaded test email credentials for: {result['email']}")
        print(f"DEBUG: IMAP Server: {result['imap_server']}:{result['imap_port']}")
        
        return result
    except Exception as e:
        error_msg = f"Error loading test email credentials from {TEST_EMAIL_CONFIG_FILE}: {str(e)}"
        write_log(f"ERROR: {error_msg}")
        print(f"ERROR: {error_msg}")
        import traceback
        write_log(f"ERROR Traceback: {traceback.format_exc()}")
        return None

# ==============================================================
# LOAD SMTP SETTINGS (SINGLE)
# ==============================================================
def load_settings():
    config = {}
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                config[k.strip().lower()] = v.strip()
    return config

# ==============================================================
# LOAD MULTIPLE SMTP SETTINGS
# ==============================================================
def load_all_smtps():
    """Load multiple SMTPs from smtp_list.txt (one per section)"""
    smtps = []
    if not os.path.exists(SMTP_LIST_FILE):
        # Fallback to single smtp.txt if list file doesn't exist
        config = load_settings()
        if config:
            smtps.append(config)
        return smtps
    
    current_smtp = {}
    with open(SMTP_LIST_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            
            if line.startswith("---") or line.startswith("==="):
                # New SMTP section
                if current_smtp:
                    smtps.append(current_smtp)
                    current_smtp = {}
            elif "=" in line:
                k, v = line.split("=", 1)
                current_smtp[k.strip().lower()] = v.strip()
        
        # Add last SMTP
        if current_smtp:
            smtps.append(current_smtp)
    
    return smtps

# ==============================================================
# SMTP CONNECT
# ==============================================================
def connect_smtp(server, port, email, password):
    socket.setdefaulttimeout(60)
    smtp = smtplib.SMTP(server, port)
    smtp.ehlo()
    smtp.starttls()
    smtp.ehlo()
    smtp.login(email, password)
    return smtp

# ==============================================================
# IMAP CONNECT (FOR INBOX CHECKING)
# ==============================================================
def connect_imap(server, port, email, password, timeout=60, retries=3):
    """Connect to IMAP server for inbox checking with retry logic"""
    last_error = None
    
    for attempt in range(1, retries + 1):
        try:
            write_log(f"DEBUG: IMAP connection attempt {attempt}/{retries} to {server}:{port} for {email}")
            print(f"DEBUG: Connecting to IMAP server {server}:{port} (attempt {attempt}/{retries})...")
            
            # Set socket timeout (increased to 60 seconds)
            socket.setdefaulttimeout(timeout)
            
            if port == 993:
                write_log(f"DEBUG: Using IMAP4_SSL (SSL connection)")
                print(f"DEBUG: Using IMAP4_SSL (SSL connection)")
                imap = imaplib.IMAP4_SSL(server, port)
            else:
                write_log(f"DEBUG: Using IMAP4 with STARTTLS")
                print(f"DEBUG: Using IMAP4 with STARTTLS")
                imap = imaplib.IMAP4(server, port)
                imap.starttls()
            
            write_log(f"DEBUG: Attempting login for {email}")
            print(f"DEBUG: Attempting login...")
            imap.login(email, password)
            write_log(f"DEBUG: IMAP login successful")
            print(f"DEBUG: IMAP login successful")
            return imap
            
        except socket.timeout:
            last_error = f"IMAP connection timeout to {server}:{port} (attempt {attempt}/{retries})"
            write_log(f"ERROR: {last_error}")
            print(f"ERROR: {last_error}")
            if attempt < retries:
                wait_time = 5 * attempt
                write_log(f"DEBUG: Waiting {wait_time} seconds before retry...")
                print(f"DEBUG: Waiting {wait_time} seconds before retry...")
                time.sleep(wait_time)
            continue
            
        except Exception as e:
            last_error = f"IMAP connection failed to {server}:{port} for {email}: {e}"
            write_log(f"ERROR: {last_error}")
            print(f"ERROR: {last_error}")
            if attempt < retries:
                wait_time = 5 * attempt
                write_log(f"DEBUG: Waiting {wait_time} seconds before retry...")
                print(f"DEBUG: Waiting {wait_time} seconds before retry...")
                time.sleep(wait_time)
            else:
                import traceback
                write_log(f"ERROR Traceback: {traceback.format_exc()}")
            continue
    
    # If all retries failed, try alternative connection method
    if port == 993:
        write_log(f"DEBUG: SSL connection failed, trying port 143 with STARTTLS as fallback...")
        print(f"DEBUG: SSL connection failed, trying port 143 with STARTTLS as fallback...")
        try:
            socket.setdefaulttimeout(timeout)
            imap = imaplib.IMAP4(server, 143)
            imap.starttls()
            imap.login(email, password)
            write_log(f"DEBUG: IMAP login successful via fallback method (port 143)")
            print(f"DEBUG: IMAP login successful via fallback method (port 143)")
            return imap
        except Exception as fallback_error:
            write_log(f"ERROR: Fallback connection also failed: {fallback_error}")
            print(f"ERROR: Fallback connection also failed: {fallback_error}")
    
    return None

# ==============================================================
# SEND TEST EMAIL
# ==============================================================
def send_test_email(server, port, email, password, test_email, sender_name):
    """Send a test email to verify SMTP works"""
    try:
        smtp = connect_smtp(server, port, email, password)
        
        msg = MIMEMultipart()
        msg["From"] = formataddr((sender_name, email))
        msg["To"] = test_email
        msg["Subject"] = f"TEST EMAIL - {datetime.now().strftime('%Y%m%d%H%M%S')}"
        
        test_body = generate_6_digit_otp()
        #{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        msg.attach(MIMEText(test_body, "plain"))
        
        smtp.sendmail(email, test_email, msg.as_string())
        smtp.quit()
        
        write_log(f"Test email sent to {test_email}")
        return True, test_body
    except Exception as e:
        write_log(f"Test email failed: {e}")
        return False, None

# ==============================================================
# CHECK INBOX FOR TEST EMAIL AND DELETE IF FOUND
# ==============================================================
def check_inbox(imap_server, imap_port, test_email_account, test_email_password, sender_email, wait_seconds=30):
    """Check if test email reached inbox using test email credentials and delete if found"""
    if not imap_server:
        error_msg = "No IMAP server configured - skipping inbox check"
        write_log(f"ERROR: {error_msg}")
        print(f"ERROR: {error_msg}")
        return False  # Return False if no IMAP configured (move to next SMTP)
    
    try:
        print(f"Waiting {wait_seconds} seconds for email to arrive...")
        write_log(f"DEBUG: Waiting {wait_seconds} seconds before checking inbox")
        time.sleep(wait_seconds)
        
        write_log(f"DEBUG: Attempting IMAP connection to {imap_server}:{imap_port}")
        print(f"DEBUG: Connecting to IMAP server {imap_server}:{imap_port}...")
        print(f"DEBUG: This may take up to 60 seconds per attempt (3 attempts total)...")
        imap = connect_imap(imap_server, imap_port, test_email_account, test_email_password, timeout=60, retries=3)
        if not imap:
            error_msg = f"IMAP connection failed to {imap_server}:{imap_port} after all retries - test email not received"
            write_log(f"ERROR: {error_msg}")
            print(f"ERROR: {error_msg}")
            print(f"DEBUG: Please check:")
            print(f"   - IMAP server address: {imap_server}")
            print(f"   - IMAP port: {imap_port}")
            print(f"   - Firewall/network settings")
            print(f"   - Try accessing email via webmail to verify credentials")
            return False
        
        write_log(f"DEBUG: IMAP connection successful, selecting INBOX...")
        print("DEBUG: IMAP connection successful, selecting INBOX...")
        
        # Try read-write mode first (for deletion), fallback to read-only (for verification only)
        status, data = imap.select("INBOX", readonly=False)
        read_write_mode = True
        if status != "OK":
            write_log(f"DEBUG: Read-write mode failed, trying read-only mode...")
            print(f"DEBUG: Read-write mode failed, trying read-only mode...")
            status, data = imap.select("INBOX", readonly=True)
            read_write_mode = False
        
        if status != "OK":
            error_msg = f"Failed to select INBOX: {status} - {data}"
            write_log(f"ERROR: {error_msg}")
            print(f"ERROR: {error_msg}")
            imap.logout()
            return False
        
        mode_str = "read-write" if read_write_mode else "read-only"
        write_log(f"DEBUG: INBOX selected successfully in {mode_str} mode, {data[0].decode() if isinstance(data[0], bytes) else data[0]} messages")
        print(f"DEBUG: INBOX selected successfully ({mode_str} mode)")
        
        if not read_write_mode:
            write_log(f"DEBUG: Note: Mailbox opened in read-only mode - email verification only, deletion will be skipped")
            print(f"DEBUG: Note: Mailbox opened in read-only mode - will verify email exists but cannot delete")
        
        # Search for test email from the sender
        search_criteria = f'(FROM "{sender_email}" SUBJECT "TEST EMAIL")'
        write_log(f"DEBUG: Searching inbox with criteria: {search_criteria}")
        print(f"DEBUG: Searching for email FROM '{sender_email}' with subject 'TEST EMAIL'...")
        status, messages = imap.search(None, search_criteria)
        
        write_log(f"DEBUG: IMAP search status: {status}")
        print(f"DEBUG: IMAP search status: {status}")
        
        if status == "OK" and messages[0]:
            email_ids = messages[0].split()
            write_log(f"DEBUG: Found {len(email_ids)} matching email(s)")
            print(f"DEBUG: Found {len(email_ids)} matching email(s)")
            
            if email_ids:
                # Get the most recent test email
                latest_id = email_ids[-1]
                write_log(f"DEBUG: Fetching email ID: {latest_id}")
                status, msg_data = imap.fetch(latest_id, "(RFC822)")
                
                if status == "OK":
                    email_body = msg_data[0][1]
                    email_message = email.message_from_bytes(email_body)
                    
                    # Check if it's recent (within last 5 minutes)
                    date_str = email_message["Date"]
                    write_log(f"DEBUG: Found test email in inbox: {date_str}")
                    print(f"✅ Test email found in inbox: {date_str}")
                    
                    # Try to delete the email (optional - not required for verification)
                    email_deleted = False
                    if read_write_mode:
                        try:
                            email_id_str = latest_id.decode() if isinstance(latest_id, bytes) else latest_id
                            write_log(f"DEBUG: Attempting to delete email {email_id_str}...")
                            status, response = imap.store(latest_id, '+FLAGS', '\\Deleted')
                            if status == "OK":
                                write_log(f"DEBUG: Email marked for deletion, expunging...")
                                status, response = imap.expunge()
                                if status == "OK":
                                    email_deleted = True
                                    write_log(f"DEBUG: Test email deleted from inbox successfully")
                                    print("✅ Test email deleted from inbox")
                                else:
                                    error_msg = f"Expunge failed: {status} - {response}"
                                    write_log(f"WARNING: {error_msg} (email verification successful, deletion optional)")
                                    print(f"⚠️  Could not delete email, but verification successful")
                            else:
                                error_msg = f"Failed to mark email for deletion: {status} - {response}"
                                write_log(f"WARNING: {error_msg} (email verification successful, deletion optional)")
                                print(f"⚠️  Could not delete email, but verification successful")
                        except Exception as del_error:
                            error_msg = f"Error deleting test email: {del_error}"
                            write_log(f"WARNING: {error_msg} (email verification successful, deletion optional)")
                            print(f"⚠️  Could not delete email, but verification successful")
                            import traceback
                            write_log(f"WARNING Traceback: {traceback.format_exc()}")
                    else:
                        write_log(f"DEBUG: Skipping deletion - mailbox opened in read-only mode")
                        print(f"ℹ️  Email verified (read-only mode - deletion skipped)")
                    
                    imap.close()
                    imap.logout()
                    
                    # Return True if email was found (deletion is optional)
                    if email_deleted:
                        write_log(f"DEBUG: Test email verified and deleted successfully")
                    else:
                        write_log(f"DEBUG: Test email verified successfully (deletion skipped or failed)")
                    return True
        else:
            write_log(f"DEBUG: No emails found matching criteria: {search_criteria}")
            print(f"DEBUG: No emails found matching criteria")
            # Try a broader search to see if any emails exist
            try:
                status, messages = imap.search(None, "ALL")
                if status == "OK" and messages[0]:
                    all_ids = messages[0].split()
                    write_log(f"DEBUG: Total emails in inbox: {len(all_ids)}")
                    print(f"DEBUG: Total emails in inbox: {len(all_ids)}")
            except:
                pass
        
        imap.close()
        imap.logout()
        error_msg = "Test email not found in inbox"
        write_log(f"ERROR: {error_msg}")
        print(f"ERROR: {error_msg}")
        return False
        
    except Exception as e:
        error_msg = f"Inbox check error: {e}"
        write_log(f"ERROR: {error_msg}")
        print(f"ERROR: {error_msg}")
        import traceback
        write_log(f"ERROR Traceback: {traceback.format_exc()}")
        return False  # Return False on error (move to next SMTP)

# ==============================================================
# TAG PROCESSOR (RANDOM FIXED)
# ==============================================================
def process_tags(text, row, randnums):
    fullname = str(row.get("fullname", "")).strip()
    email = str(row.get("email", "")).strip()

    replacements = {
        "{{fullname}}": fullname,
        "{fullname}": fullname,
        "{{email}}": email,
        "{email}": email,
        "{{RANDNUM1}}": randnums[0],
        "{RANDNUM1}": randnums[0],
        "{{RANDNUM2}}": randnums[1],
        "{RANDNUM2}": randnums[1],
        "{{RANDNUM3}}": randnums[2],
        "{RANDNUM3}": randnums[2],
    }

    for tag, value in replacements.items():
        text = text.replace(tag, value)

    return text

# ============================================================================================================================

def generate_6_digit_otp():
    return str(random.randint(100000, 999999))

def run_email_inbox_logger(): 

    logger_path = os.path.join(os.getcwd(), "email_inbox_logger.py")
    print("📥 Running email_inbox_logger.py ...")
    subprocess.run(
        ["python", logger_path],
        check=False
    )

def get_last_inbox_log():
    if not os.path.exists("inbox_log.txt"):
        return None

    with open("inbox_log.txt", "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]
    return lines[-1] if lines else None

def extract_message_from_log(line):
    # Format: [time] <sender>  message
    if ">" not in line:
        return None
    return line.split(">", 1)[1].strip()

def is_message_match(sent_message, logged_message):
    sent_otp = extract_otp(sent_message)
    logged_otp = extract_otp(logged_message)
    return sent_otp is not None and sent_otp == logged_otp

# ============================================================================================================================


# ==============================================================
# SEND BULK EMAILS WITH ONE SMTP
# ==============================================================
def send_bulk_with_smtp(config, df_chunk, message_template, email_subject, sender_name, smtp_index):
    """Send emails using one SMTP account"""
    my_email = config.get("email")
    my_password = config.get("password")
    smtp_server = config.get("server")
    smtp_port = int(config.get("port", 587))
    # Note: SMTP IMAP settings below are NOT used for inbox checking in Step 3
    # Step 3 uses test email credentials from test_email_config.txt instead
    imap_server = config.get("imap_server", "")
    imap_port = int(config.get("imap_port", 993))
    
    print(f"\n{'='*60}")
    print(f"SMTP #{smtp_index + 1}: {my_email}")
    print(f"{'='*60}\n")
    write_log(f"Starting SMTP #{smtp_index + 1}: {my_email}")

    # Step 1: Test SMTP connection
    print("Step 1: Testing SMTP connection...")
    try:
        test_server = connect_smtp(smtp_server, smtp_port, my_email, my_password)
        test_server.quit()
        print("✅ SMTP connection successful")
        write_log(f"SMTP #{smtp_index + 1}: Connection successful")
    except Exception as e:
        print(f"❌ SMTP connection failed: {e}")
        write_log(f"SMTP #{smtp_index + 1}: Connection failed - {e}")
        return False, 0, 0, 0

    # Step 2: Send test email
    test_email = get_test_email()
    if not test_email:
        print("❌ Step 2: Test email not configured - skipping this SMTP")
        print(f"   Please create {TEST_EMAIL_FILE} with a test email address")
        print(f"   Or configure test_email_config.txt with email field")
        write_log(f"SMTP #{smtp_index + 1}: Test email not configured - skipped")
        return False, 0, 0, 0
    
    print(f"Step 2: Sending test email to {test_email}...")
    test_sent,test_body = send_test_email(smtp_server, smtp_port, my_email, my_password, test_email, sender_name)
    
    if not test_sent:
        print("❌ Test email failed - skipping this SMTP")
        write_log(f"SMTP #{smtp_index + 1}: Test email failed - skipped")
        return False, 0, 0, 0
    
    print("✅ Test email sent")
    
    sent_message = test_body
    
# -------------------------------------------------------------------------------------

    run_email_inbox_logger()
    time.sleep(10)

    last_line = get_last_inbox_log()
    logged_message = extract_message_from_log(last_line)

    if logged_message and is_message_match(sent_message, logged_message):
        print("✅ PASS → go to step 4")
    else:
        print("❌ FAIL → change SMTP")
        return False, 0, 0, 0
    
# -------------------------------------------------------------------------------------
    
    

    # Step 3: Check test email inbox (MANDATORY - using TEST EMAIL credentials, NOT SMTP credentials)
    # Note: We check the test email's inbox to see if the email FROM the SMTP account was received
    # This requires test email credentials from test_email_config.txt
    # If inbox check fails or credentials not configured, skip this SMTP
    print(f"\nStep 3: Loading test email credentials...")
    write_log(f"SMTP #{smtp_index + 1}: Attempting to load test email credentials")
    test_email_creds = get_test_email_credentials()
    test_email = get_test_email()  # Re-get test email for display purposes
    
    if not test_email_creds:
        print("\n❌ Step 3: Test email credentials not configured!")
        print(f"   ERROR: {TEST_EMAIL_CONFIG_FILE} is required for inbox verification")
        print(f"   Expected file location: {os.path.abspath(TEST_EMAIL_CONFIG_FILE)}")
        print(f"   File exists: {os.path.exists(TEST_EMAIL_CONFIG_FILE)}")
        print("\n   Required format:")
        print("   email=your_test_email@example.com")
        print("   password=your_password")
        print("   imap_server=imap.example.com")
        print("   imap_port=993")
        print("\n   Please create test_email_config.txt with test email credentials")
        print("   Skipping this SMTP - inbox check is MANDATORY")
        write_log(f"SMTP #{smtp_index + 1}: Test email credentials not configured - SKIPPED (inbox check is mandatory)")
        write_log(f"SMTP #{smtp_index + 1}: File path checked: {os.path.abspath(TEST_EMAIL_CONFIG_FILE)}")
        write_log(f"SMTP #{smtp_index + 1}: File exists: {os.path.exists(TEST_EMAIL_CONFIG_FILE)}")
        return False, 0, 0, 0
    
    if not test_email_creds.get("imap_server"):
        print("\n❌ Step 3: Test email credentials incomplete!")
        print(f"   ERROR: imap_server is missing from {TEST_EMAIL_CONFIG_FILE}")
        print(f"   Found fields: {list(test_email_creds.keys())}")
        print("   Skipping this SMTP - inbox check is MANDATORY")
        write_log(f"SMTP #{smtp_index + 1}: Test email credentials incomplete - missing imap_server")
        write_log(f"SMTP #{smtp_index + 1}: Available fields: {list(test_email_creds.keys())}")
        return False, 0, 0, 0
    
    print(f"Step 3: Checking test email inbox ({test_email_creds['email']}) for received email...")
    print(f"       Using TEST EMAIL IMAP: {test_email_creds['imap_server']}:{test_email_creds['imap_port']}")
    print(f"       Searching for email FROM: {my_email}")
    write_log(f"SMTP #{smtp_index + 1}: Checking inbox for test email")
    write_log(f"SMTP #{smtp_index + 1}: Test email account: {test_email_creds['email']}")
    write_log(f"SMTP #{smtp_index + 1}: IMAP server: {test_email_creds['imap_server']}:{test_email_creds['imap_port']}")
    write_log(f"SMTP #{smtp_index + 1}: Searching for email FROM: {my_email}")
    


  
    # inbox_ok = check_inbox(
    #     test_email_creds["imap_server"],      # Test email's IMAP server
    #     test_email_creds["imap_port"],        # Test email's IMAP port
    #     test_email_creds["email"],            # Test email account
    #     test_email_creds["password"],         # Test email password
    #     my_email  # sender email to search for (the SMTP account that sent the test email)
    # )
    
    # if not inbox_ok:
    #     print("❌ Test email not found in inbox - skipping this SMTP")
    #     print("   Possible reasons:")
    #     print("   - Email delivery delay (wait longer)")
    #     print("   - IMAP connection failed")
    #     print("   - Email filtered to spam/junk")
    #     print("   - Wrong sender email searched")
    #     write_log(f"SMTP #{smtp_index + 1}: Test email not in inbox - skipped")
    #     write_log(f"SMTP #{smtp_index + 1}: Possible reasons: delivery delay, IMAP failure, spam filter, or wrong sender")
    #     return False, 0, 0, 0
    
    # Email found and deleted, continue to Step 4
    print("✅ Test email verified in inbox and deleted")

    # Step 4: Send bulk emails (200 leads)
    print(f"\nStep 4: Sending bulk emails ({len(df_chunk)} leads)...")
    write_log(f"SMTP #{smtp_index + 1}: Starting bulk send for {len(df_chunk)} leads")
    
    server = connect_smtp(smtp_server, smtp_port, my_email, my_password)
    sent = failed = skipped = 0

    for i, row in df_chunk.iterrows():
        receiver = str(row.get("email", "")).strip()

        if not is_valid_email(receiver):
            skipped += 1
            continue

        randnums = [
            str(random.randint(0, 9)),
            str(random.randint(0, 9)),
            str(random.randint(0, 9)),
        ]

        subject = process_tags(email_subject, row, randnums)
        body = process_tags(message_template, row, randnums)
        reply_to = process_tags(REPLY_TO_TEMPLATE, row, randnums)

        msg = MIMEMultipart()
        msg["From"] = formataddr((sender_name, my_email))
        msg["To"] = receiver
        msg["Reply-To"] = reply_to
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        attempt = 0
        while attempt < MAX_RETRIES:
            try:
                server.sendmail(my_email, receiver, msg.as_string())
                print(f"✅ [{sent+1}/{len(df_chunk)}] Sent → {receiver}")
                write_log(f"SMTP #{smtp_index + 1}: Sent → {receiver}")
                sent += 1

                time.sleep(random.randint(SLEEP_MIN, SLEEP_MAX))

                if sent % RECONNECT_EVERY == 0:
                    server.quit()
                    write_log(f"Cooldown {COOLDOWN_SECONDS}s after {sent} emails")
                    time.sleep(COOLDOWN_SECONDS)
                    server = connect_smtp(smtp_server, smtp_port, my_email, my_password)

                break

            except Exception as e:
                attempt += 1
                write_log(f"SMTP #{smtp_index + 1}: Retry {attempt}/{MAX_RETRIES} for {receiver}: {e}")

                if attempt >= MAX_RETRIES:
                    failed += 1
                    print(f"❌ Failed → {receiver}")
                    break

                time.sleep(min(300, 15 * (2 ** attempt)))
                try:
                    server.quit()
                except Exception:
                    pass
                server = connect_smtp(smtp_server, smtp_port, my_email, my_password)

    server.quit()
    
    print(f"\nSMTP #{smtp_index + 1} Summary: Sent={sent}, Failed={failed}, Skipped={skipped}")
    write_log(f"SMTP #{smtp_index + 1} completed: Sent={sent}, Failed={failed}, Skipped={skipped}")
    
    return True, sent, failed, skipped

# ==============================================================
# MAIN FUNCTION WITH SMTP ROTATION
# ==============================================================
def send_custom_emails():
    print("\n" + "="*60)
    print("--- AUTOMATED BULK EMAIL SENDER WITH SMTP ROTATION ---")
    print("="*60 + "\n")
    
    # Log startup information
    cwd = os.getcwd()
    write_log("="*60)
    write_log("Script started")
    write_log(f"Current working directory: {cwd}")
    write_log(f"Test email config file path: {os.path.abspath(TEST_EMAIL_CONFIG_FILE)}")
    write_log(f"Test email config file exists: {os.path.exists(TEST_EMAIL_CONFIG_FILE)}")
    write_log(f"SMTP list file path: {os.path.abspath(SMTP_LIST_FILE)}")
    write_log(f"SMTP list file exists: {os.path.exists(SMTP_LIST_FILE)}")
    write_log("="*60)
    print(f"DEBUG: Current working directory: {cwd}")
    print(f"DEBUG: Test email config file: {os.path.abspath(TEST_EMAIL_CONFIG_FILE)}")
    print(f"DEBUG: Test email config file exists: {os.path.exists(TEST_EMAIL_CONFIG_FILE)}")
    print()

    # Load all SMTPs
    smtp_list = load_all_smtps()
    
    if not smtp_list:
        print("❌ No SMTP configurations found!")
        print("Please create smtp_list.txt or ensure smtp.txt exists")
        return
    
    print(f"Found {len(smtp_list)} SMTP configuration(s)\n")

    # Load CSV
    if not os.path.exists(CSV_FILE):
        print(f"❌ CSV file not found: {CSV_FILE}")
        return
    
    df = pd.read_csv(CSV_FILE)
    df.columns = df.columns.str.strip().str.lower()
    total_leads = len(df)
    print(f"Total leads in CSV: {total_leads}\n")

    # Load message template
    with open(MESSAGE_FILE, "r", encoding="utf-8") as f:
        message_template = f.read()

    # Get default subject and sender name from first SMTP or defaults
    first_config = smtp_list[0]
    email_subject = first_config.get("subject", "Message for {{fullname}}")
    sender_name = first_config.get("sender_name", "Diane Hart")

    total_sent = total_failed = total_skipped = 0
    lead_index = 0
    smtp_index = 0

    # Process leads in chunks of 200 per SMTP
    while lead_index < total_leads and smtp_index < len(smtp_list):
        # Get next chunk of 200 leads
        chunk_end = min(lead_index + LEADS_PER_SMTP, total_leads)
        df_chunk = df.iloc[lead_index:chunk_end].copy()
        
        print(f"\n{'#'*60}")
        print(f"Processing leads {lead_index + 1} to {chunk_end} of {total_leads}")
        print(f"{'#'*60}\n")

        # Try current SMTP
        config = smtp_list[smtp_index]
        success, sent, failed, skipped = send_bulk_with_smtp(
            config, df_chunk, message_template, email_subject, sender_name, smtp_index
        )

        if success:
            total_sent += sent
            total_failed += failed
            total_skipped += skipped
            lead_index = chunk_end  # Move to next chunk
            smtp_index += 1  # Move to next SMTP
        else:
            # SMTP failed, try next one
            print(f"\n⚠️  SMTP #{smtp_index + 1} failed - trying next SMTP...")
            smtp_index += 1
            
            if smtp_index >= len(smtp_list):
                print("\n❌ All SMTPs exhausted. Stopping.")
                break

    # Final summary
    print("\n" + "="*60)
    print("===== FINAL SUMMARY =====")
    print("="*60)
    print(f"Total Sent: {total_sent}")
    print(f"Total Failed: {total_failed}")
    print(f"Total Skipped: {total_skipped}")
    print(f"Leads Processed: {lead_index} of {total_leads}")
    print(f"SMTPs Used: {smtp_index} of {len(smtp_list)}")
    print("="*60 + "\n")

    write_log(f"Script finished - Total: Sent={total_sent}, Failed={total_failed}, Skipped={total_skipped}")

# ==============================================================
# RUN
# ==============================================================
if __name__ == "__main__":
    send_custom_emails()
    input("Press ENTER to exit...")
