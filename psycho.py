import os
import sys
import logging
import threading
from dotenv import load_dotenv
from openai import OpenAI
from fb_api import FBMessengerClient

# Set up logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

openrouter_api_key = os.getenv('OPENROUTER_API_KEY')
if not openrouter_api_key:
    logger.error('Specify OPENROUTER_API_KEY as environment variable.')
    sys.exit(1)

# Setup OpenRouter Client (Using sync client since fb_client is sync)
openai_client = OpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key=openrouter_api_key,
)

# Define the persona by reading from persona.txt
try:
    with open("persona.txt", "r", encoding="utf-8") as f:
        PERSONA = f.read().strip()
except FileNotFoundError:
    PERSONA = "You are Kagami, a psychological profiling bot. Analyze the chat."
    logger.warning("No persona.txt found. Using default persona.")

def get_thread_history(fb_client, thread_id, limit=150):
    logger.info(f"Fetching last {limit} messages from thread {thread_id}")
    try:
        messages = fb_client.fetch_thread_messages(thread_id, limit=limit)
        # fbchat returns messages from newest to oldest, reverse them for chronological order
        messages.reverse()
        return messages
    except Exception as e:
        logger.error(f"Error fetching messages: {e}")
        return []

def profile_thread(fb_client, thread_id, thread_type):
    messages = get_thread_history(fb_client, thread_id, limit=150)
    if not messages:
         logger.warning("No messages fetched.")
         return

    # Extract unique author IDs
    author_ids = list(set([m.author for m in messages if m.author]))

    # Get user names
    logger.info(f"Fetching user names for {len(author_ids)} authors...")
    user_names = fb_client.get_user_names(author_ids)

    # Format history
    history_text = ""
    for m in messages:
        if m.text: # Only log text messages
            name = user_names.get(m.author, m.author)
            history_text += f"[{name}]: {m.text}\n"

    logger.info(f"Generated chat history text of length {len(history_text)}")

    # Call LLM
    prompt = (
        "以下是該群組最近的 150 則對話紀錄：\n\n"
        f"{history_text}\n\n"
        "請根據上述對話紀錄與指示，為群組對話中的發言者進行心理分析與側寫報告。"
    )

    try:
        logger.info("Sending request to Gemini 2.5 Flash Lite via OpenRouter...")
        response = openai_client.chat.completions.create(
            model="google/gemini-2.5-flash-lite",
            messages=[
                {"role": "system", "content": PERSONA},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=3000
        )
        report = response.choices[0].message.content
        logger.info("Received profile report from LLM.")

        # Send back to thread
        fb_client.send_text_message(thread_id, thread_type, report)
        logger.info("Report sent to Messenger.")

    except Exception as e:
        logger.error(f"Error calling LLM or sending message: {e}")
        error_msg = "系統錯誤無法給予分析結果。"
        try:
            fb_client.send_text_message(thread_id, thread_type, error_msg)
        except Exception as inner_e:
            logger.error(f"Failed to send error message: {inner_e}")

def on_message(message_object, thread_id, thread_type, is_own_message):
    if is_own_message:
        return

    is_tagged = False
    logger.info(f"Received message: {message_object.text}, mentions: {getattr(message_object, 'mentions', [])}")

    # Check if we are tagged via fbchat mentions
    if hasattr(message_object, 'mentions') and message_object.mentions:
        for mention in message_object.mentions:
            if str(mention.thread_id) == str(fb_client.uid):
                is_tagged = True
                break

    # Fallback to check if bot's known identifiers are in the text
    if not is_tagged and message_object.text:
        text_lower = message_object.text.lower()
        if "kagami" in text_lower:
            is_tagged = True

    if is_tagged:
        logger.info(f"Bot tagged in thread {thread_id}! Initiating profile task.")
        # Run profiling in a separate thread so we don't block the listen loop
        t = threading.Thread(target=profile_thread, args=(fb_client, thread_id, thread_type))
        t.daemon = True
        t.start()


if __name__ == "__main__":
    cookies = FBMessengerClient.load_cookies_from_file()
    if not cookies:
        logger.error("No fb_cookies.json found. Please login first to perform this action.")
        sys.exit(1)

    try:
        global fb_client
        fb_client = FBMessengerClient(session_cookies=cookies)
        if not fb_client.isLoggedIn():
            logger.error("Failed to login with existing cookies.")
            sys.exit(1)

        logger.info(f"Logged in successfully. Bot UID: {fb_client.uid}")

        # Override the callback to trigger our application logic
        fb_client.set_message_callback(on_message)
        logger.info("Kagami Profiling Bot is now listening for mentions...")
        fb_client.listen()
    except Exception as e:
        logger.exception("Initialization error:")
