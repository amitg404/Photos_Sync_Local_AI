# Screenshot Processor Automation

This app processes screenshots from your phone, extracts data (phones, links, products), and saves to TXT files.

## Features
- **OCR and Vision Analysis**: Extracts text from images using Tesseract. If text is minimal, it uses a Vision Language Model (VLM) like Llava for a detailed image description.
- **AI-Powered Data Extraction**: Uses a local LLM (e.g., Mistral-7B) via Ollama to parse text, identify entities (phone numbers, links, products, addresses), and generate summaries.
- **Automatic Translation**: Detects non-English text and translates it to English before processing.
- **Rich Content Generation**:
    - Fetches titles for web links and YouTube videos.
    - Generates Google Maps links for physical addresses.
- **File Monitoring**: Watches a directory for new screenshots, perfect for integrating with tools like Syncthing.
- **Notifications**: Sends a notification via ntfy.sh upon successful processing.

## Setup
1.  **Install Tesseract OCR**: Download and install from the official repository. Ensure `tesseract.exe` is in your system's PATH or update the path in `screenshot_processor.py`.
2.  **Install Ollama**: Set up [Ollama](https://ollama.ai/) and pull the required models:
    ```bash
    ollama pull mistral:7b  # For text processing and translation
    ollama pull llava       # For image analysis (VLM)
    ```
    Ensure the Ollama server is running (`ollama serve`) before starting the script.
3.  **Install Python Dependencies**:
    ```bash
    pip install pytesseract pillow requests beautifulsoup4 langdetect
    ```

## Configuration
Before running, edit `screenshot_processor.py` to configure the following variables:

-   `TESSERACT_CMD_PATH`: Set the full path to your `tesseract.exe` if it's not in your PATH.
-   `WATCH_FOLDER`: The directory where new screenshots will appear.
-   `OUTPUT_FOLDER`: The directory where processed `.txt` files will be saved.
-   `PHONE_SYNC_FOLDER`: A directory to copy the `.txt` files for syncing back to another device.
-   `NTFY_TOPIC`: Your topic name for [ntfy.sh](https://ntfy.sh/) notifications.

## Running
-   Run the script directly from your terminal:
    ```bash
    python screenshot_processor.py
    ```
-   Or, on Windows, you can use the `start_screenshot_processor.bat` file to run the script.

