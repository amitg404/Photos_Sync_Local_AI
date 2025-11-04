import base64
import os
import time
import threading
import pytesseract
from PIL import Image
import requests
from bs4 import BeautifulSoup
import re
import json
import logging
from langdetect import detect, DetectorFactory

# Ensure reproducibility for langdetect
DetectorFactory.seed = 0

# --- CONFIGURATION ---
# FOLDERS: Update these paths to your desired directories.
# It's recommended to use a project structure like:
# /
# |- screenshots/ (WATCH_FOLDER)
# |- processed/ (OUTPUT_FOLDER)
# |- to_phone/ (PHONE_SYNC_FOLDER)
# |- screenshot_processor.py
WATCH_FOLDER = "screenshots"
OUTPUT_FOLDER = "processed"
PHONE_SYNC_FOLDER = "to_phone"

# TESSERACT: Update this path if Tesseract is not in your system's PATH.
# Example for Windows: r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# Example for Linux: r"/usr/bin/tesseract"
TESSERACT_CMD_PATH = r"D:\Projects\Local_AI\Tesseract\tesseract.exe" # Update this path

# NOTIFICATIONS: Set your ntfy.sh topic for notifications.
NTFY_TOPIC = "your-ntfy-topic"  # <--- CHANGE THIS

# AI MODELS: Specify the Ollama models you are using.
VLM_MODEL = "llava"
LLM_MODEL = "mistral:7b"
OLLAMA_API_URL = "http://localhost:11434/api/generate"

# --- END OF CONFIGURATION ---

# Configure logging
LOG_FILE = "screenshot_processor.log"
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    filename=LOG_FILE,
    filemode='a'
)
logger = logging.getLogger(__name__)

# Set Tesseract path if provided
if TESSERACT_CMD_PATH:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD_PATH

# Ensure folders exist
os.makedirs(WATCH_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)
os.makedirs(PHONE_SYNC_FOLDER, exist_ok=True)

# Keep track of processed files to avoid reprocessing
processed_files = set()

def check_and_process(file_path):
    """
    Checks if a file is stable and not a temporary file before processing.
    This handles temporary files created by sync clients like Syncthing.
    """
    original_file_path = file_path
    
    # If it's a temporary Syncthing file, wait for it to be renamed
    if "~syncthing~" in original_file_path:
        logger.info(f"Detected temporary Syncthing file: {original_file_path}. Waiting for rename...")
        print(f"Detected temporary Syncthing file: {original_file_path}. Waiting for rename...")
        
        base_name = os.path.basename(original_file_path)
        final_filename = base_name.replace("~syncthing~", "").replace(".tmp", "")
        final_file_path = os.path.join(WATCH_FOLDER, final_filename)
        
        wait_time = 0
        max_rename_wait = 120 # seconds
        while not os.path.exists(final_file_path) or "~syncthing~" in os.path.basename(final_file_path):
            if wait_time > max_rename_wait:
                logger.warning(f"Temp file {original_file_path} not renamed in {max_rename_wait}s. Skipping.")
                print(f"Temp file {original_file_path} not renamed in {max_rename_wait}s. Skipping.")
                if original_file_path in processed_files:
                    processed_files.remove(original_file_path)
                return
            time.sleep(1)
            wait_time += 1
            
        logger.info(f"File renamed to: {final_file_path}")
        print(f"File renamed to: {final_file_path}")
        file_path = final_file_path
        
        if original_file_path in processed_files:
            processed_files.remove(original_file_path)
        processed_files.add(file_path)

    if file_path in processed_files and file_path != original_file_path:
        return

    # Wait for file to be fully written (stabilize)
    logger.info(f"Checking stability of file: {file_path}")
    print(f"Checking stability of file: {file_path}")
    initial_size = -1
    stable_count = 0
    time_spent_waiting = 0
    max_wait_time = 120 # seconds

    while stable_count < 5:  # 5-second stability check
        if time_spent_waiting > max_wait_time:
            logger.warning(f"File {file_path} did not stabilize in {max_wait_time}s. Skipping.")
            print(f"File {file_path} did not stabilize in {max_wait_time}s. Skipping.")
            if file_path in processed_files:
                processed_files.remove(file_path)
            return

        time.sleep(1)
        time_spent_waiting += 1
        try:
            current_size = os.path.getsize(file_path)
        except FileNotFoundError:
            logger.warning(f"File {file_path} disappeared during stability check. Skipping.")
            print(f"File {file_path} disappeared during stability check. Skipping.")
            if file_path in processed_files:
                processed_files.remove(file_path)
            return

        if current_size == initial_size and current_size != 0:
            stable_count += 1
        else:
            initial_size = current_size
            stable_count = 0
    
    logger.info(f"File {file_path} is stable. Processing...")
    print(f"File {file_path} is stable. Processing...")
    
    process_screenshot(file_path)


def process_screenshot(image_path):
    """
    Main processing function for a single screenshot.
    Performs OCR/VLM, translation, AI parsing, and file operations.
    """
    logger.info(f"Processing screenshot: {image_path}")
    print(f"Processing screenshot: {image_path}")
    processed_text = ""
    try:
        # 1. OCR and VLM Analysis
        image = Image.open(image_path)
        extracted_text = pytesseract.image_to_string(image)
        logger.info(f"OCR extracted text: {extracted_text[:200]}...")
        print(f"OCR extracted text: {extracted_text[:50]}...")

        if len(extracted_text.strip()) < 50:
            logger.info("Minimal OCR text, attempting VLM analysis.")
            print("Minimal OCR text, attempting VLM analysis.")
            processed_text = analyze_image_with_vlm(image_path, extracted_text)
        else:
            processed_text = extracted_text

        # 2. Translation
        final_text_for_llm = translate_text_if_needed(processed_text)

        # 3. AI Parsing
        parsed_data = parse_text_with_ai(final_text_for_llm)

        # 4. Save and Sync
        base_name = os.path.splitext(os.path.basename(image_path))[0]
        txt_path = os.path.join(OUTPUT_FOLDER, f"{base_name}.txt")
        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(parsed_data)
        logger.info(f"Saved processed data to: {txt_path}")
        print(f"Saved processed data to: {txt_path}")

        phone_txt_path = os.path.join(PHONE_SYNC_FOLDER, f"{base_name}.txt")
        with open(phone_txt_path, 'w', encoding='utf-8') as f:
            f.write(parsed_data)
        logger.info(f"Copied data to phone sync folder: {phone_txt_path}")
        print(f"Copied data to phone sync folder: {phone_txt_path}")

        # 5. Notification
        send_ntfy_notification(f"Screenshot processed: {base_name}.txt", parsed_data)

        # 6. Cleanup
        os.remove(image_path)
        logger.info(f"Deleted original screenshot: {image_path}")
        print(f"Deleted original screenshot: {image_path}")

    except FileNotFoundError:
        logger.error(f"Screenshot file not found: {image_path}")
        print(f"Error: Screenshot file not found: {image_path}")
    except pytesseract.TesseractError as e:
        logger.error(f"OCR error on {image_path}: {e}")
        print(f"OCR error on {image_path}: {e}")
    except Exception as e:
        logger.error(f"Unexpected error processing {image_path}: {e}", exc_info=True)
        print(f"Unexpected error processing {image_path}: {e}")

def analyze_image_with_vlm(image_path, fallback_text):
    """Uses a Vision Language Model to describe an image."""
    try:
        with open(image_path, "rb") as f:
            image_bytes = f.read()
        base64_image = base64.b64encode(image_bytes).decode("utf-8")

        vlm_prompt = "Describe this image in detail, focusing on any products, text, or notable objects. Identify any products and their brands/models."
        vlm_payload = {
            "model": VLM_MODEL,
            "prompt": vlm_prompt,
            "images": [base64_image],
            "stream": False
        }
        response = requests.post(OLLAMA_API_URL, json=vlm_payload)
        response.raise_for_status()
        result = response.json()["response"]
        logger.info(f"VLM analysis result: {result[:200]}...")
        print(f"VLM analysis result: {result[:50]}...")
        return result
    except requests.exceptions.RequestException as e:
        logger.error(f"VLM API call failed: {e}. Is Ollama running?")
        print(f"VLM API call failed: {e}. Is Ollama running?")
    except Exception as e:
        logger.error(f"Error calling VLM: {e}", exc_info=True)
        print(f"Error calling VLM: {e}")
    return fallback_text

def translate_text_if_needed(text):
    """Detects language and translates to English if necessary."""
    try:
        detected_lang = detect(text)
        if detected_lang != 'en':
            logger.info(f"Detected {detected_lang}, translating to English...")
            print(f"Detected {detected_lang}, translating to English...")
            translation_prompt = f"Translate the following text to English: {text}"
            response = requests.post(OLLAMA_API_URL, json={
                "model": LLM_MODEL,
                "prompt": translation_prompt,
                "stream": False
            })
            response.raise_for_status()
            translated_text = response.json()["response"].strip()
            logger.info(f"Translated text: {translated_text[:200]}...")
            print(f"Translated text: {translated_text[:50]}...")
            return translated_text
        else:
            logger.info("English text detected. No translation needed.")
            print("English text detected. No translation needed.")
            return text
    except Exception as e:
        logger.error(f"Language detection or translation failed: {e}", exc_info=True)
        print(f"Language detection or translation failed: {e}")
        return text # Return original text on error

def parse_text_with_ai(text):
    """Uses an LLM to parse text and extract structured data."""
    prompt = f'''
Analyze this text from a screenshot. Extract phone numbers, their inferred context/name, links with their descriptions, product names, and any physical addresses.
If the text is a long narrative, also provide a concise summary and reformat the main points into bullet points.

Output the information in a clean JSON format:
{{
    "phones": [
        {{"number": "1234567890", "context": "Plumber"}}
    ],
    "links": [
        {{"url": "https://example.com", "description": "YouTube video title"}}
    ],
    "products": [
        {{"name": "iPhone 15"}}
    ],
    "addresses": [
        {{"address": "123 Main St, Anytown, USA"}}
    ],
    "summary": "A concise summary of the text.",
    "bullet_points": [
        "Main point one.",
        "Main point two."
    ]
}}

If a category is empty, use an empty array or string.

Text: {text}
'''
    ai_response_json = {}
    try:
        response = requests.post(OLLAMA_API_URL, json={
            "model": LLM_MODEL,
            "prompt": prompt,
            "stream": False
        })
        response.raise_for_status()
        ai_response_raw = response.json()["response"].strip()
        
        # Clean up potential markdown code blocks
        if ai_response_raw.startswith("```json"):
            ai_response_raw = ai_response_raw[7:]
        if ai_response_raw.endswith("```"):
            ai_response_raw = ai_response_raw[:-3]
        
        ai_response_json = json.loads(ai_response_raw)
    except requests.exceptions.RequestException as e:
        logger.error(f"AI API call failed: {e}. Is Ollama running?")
        print(f"AI API call failed: {e}. Is Ollama running?")
    except json.JSONDecodeError:
        logger.warning(f"AI response was not valid JSON: {ai_response_raw}")
        print(f"AI response was not valid JSON: {ai_response_raw[:100]}...")
    except Exception as e:
        logger.error(f"Error calling AI: {e}", exc_info=True)
        print(f"Error calling AI: {e}")

    return format_parsed_data(ai_response_json)

def format_parsed_data(data):
    """Formats the JSON data from the AI into a human-readable string."""
    output_lines = []

    if data.get("phones"):
        output_lines.append("Phone Numbers:")
        for item in data["phones"]:
            output_lines.append(f"- {item.get('number', 'N/A')}: {item.get('context', 'Unknown')}")

    if data.get("links"):
        output_lines.append("\nLinks:")
        for item in data["links"]:
            url = item.get('url', 'N/A')
            description = get_link_description(url)
            output_lines.append(f"- {url}: {description}")

    if data.get("products"):
        output_lines.append("\nProducts:")
        for item in data["products"]:
            output_lines.append(f"- {item.get('name', 'N/A')}")

    if data.get("addresses"):
        output_lines.append("\nAddresses:")
        for item in data["addresses"]:
            address = item.get('address', 'N/A')
            map_link = f"https://www.google.com/maps/search/?api=1&query={requests.utils.quote(address)}"
            output_lines.append(f"- {address} (Map: {map_link})")

    if data.get("summary"):
        output_lines.append("\nSummary:")
        output_lines.append(data["summary"])

    if data.get("bullet_points"):
        output_lines.append("\nBullet Points:")
        for point in data["bullet_points"]:
            output_lines.append(f"- {point}")

    return "\n".join(output_lines) if output_lines else "No relevant data extracted."

def get_link_description(url):
    """Fetches the title of a webpage or YouTube video."""
    try:
        response = requests.get(url, timeout=5, headers={'User-Agent': 'Mozilla/5.0'})
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # YouTube specific title
        if "youtube.com/watch" in url or "youtu.be/" in url:
            title_tag = soup.find('meta', property="og:title")
            if title_tag:
                return f"YouTube: {title_tag['content']}"

        # General page title
        title = soup.find('title')
        return title.text.strip() if title else "No title found"
    except requests.exceptions.RequestException as e:
        logger.warning(f"Could not fetch description for {url}: {e}")
        return "Description unavailable (network error)"
    except Exception as e:
        logger.warning(f"Error parsing description for {url}: {e}")
        return "Description unavailable (parsing error)"

def send_ntfy_notification(title, message):
    """Sends a notification to the configured ntfy.sh topic."""
    if not NTFY_TOPIC or NTFY_TOPIC == "your-ntfy-topic":
        return # Don't send if topic is not set
    try:
        requests.post(f"https://ntfy.sh/{NTFY_TOPIC}", data=message.encode('utf-8'), headers={
            "Title": title,
            "Priority": "default",
            "Tags": "bell"
        })
        logger.info(f"Sent ntfy notification: {title}")
        print(f"Sent ntfy notification: {title}")
    except Exception as e:
        logger.error(f"Failed to send ntfy notification: {e}", exc_info=True)
        print(f"Failed to send ntfy notification: {e}")

def main():
    """Main loop to monitor the watch folder for new files."""
    logger.info("Screenshot processor started.")
    print("Screenshot processor started. Monitoring for new screenshots...")
    print(f"Watching folder: {os.path.abspath(WATCH_FOLDER)}")
    while True:
        try:
            for filename in os.listdir(WATCH_FOLDER):
                file_path = os.path.join(WATCH_FOLDER, filename)
                if os.path.isfile(file_path) and file_path.lower().endswith((".png", ".jpg", ".jpeg", ".tmp")):
                    if file_path not in processed_files:
                        processed_files.add(file_path)
                        threading.Thread(target=check_and_process, args=(file_path,)).start()
            time.sleep(5)
        except Exception as e:
            logger.error(f"Error in main loop: {e}", exc_info=True)
            print(f"Error in main loop: {e}")
            time.sleep(10)

if __name__ == "__main__":
    main()
