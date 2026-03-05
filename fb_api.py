import json
import os
from fbchat import Client, ThreadType
from fbchat.models import Message

class FBMessengerClient(Client):
    def __init__(self, session_cookies=None, logging_level=30):
        # logging_level 30 is WARNING, silences info logs
        self.message_callback = None
        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        if session_cookies:
            super().__init__("", "", session_cookies=session_cookies, logging_level=logging_level, user_agent=user_agent)
        else:
            raise ValueError("Session cookies are required.")

    def set_message_callback(self, callback):
        """Set a callback function to be called when a new message is received."""
        self.message_callback = callback

    def onMessage(self, author_id, message_object, thread_id, thread_type, **kwargs):
        """Override the fbchat onMessage event to trigger our callback."""
        if self.message_callback:
            # Prevent echoing our own messages back if needed
            is_own_message = (str(author_id) == str(self.uid))
            self.message_callback(message_object, thread_id, thread_type, is_own_message)

    def fetch_recent_threads(self, limit=20):
        """Fetch a list of recent thread objects."""
        return self.fetchThreadList(limit=limit)

    def fetch_thread_messages(self, thread_id, limit=50):
        """Fetch historical messages for a specific thread."""
        return self.fetchThreadMessages(thread_id=thread_id, limit=limit)

    def send_text_message(self, thread_id, thread_type, text):
        """Send a plain text message to a thread."""
        return self.send(Message(text=text), thread_id=thread_id, thread_type=thread_type)

    def get_user_names(self, user_ids):
        """Fetch user names for a list of user IDs, handling fallbacks and returning a dict mapping uid -> name."""
        names = {}
        if not user_ids:
            return names

        try:
            users = self.fetchUserInfo(*user_ids)
            for uid, user in users.items():
                names[uid] = user.name
        except Exception:
            # Fallback to fetching individually just in case one bad ID broke the batch request
            for uid in user_ids:
                try:
                    user = self.fetchUserInfo(uid)
                    names[uid] = user[uid].name
                except Exception:
                    names[uid] = uid  # Fallback to ID if fetch fails
        return names

    def search_users(self, query, limit=10):
        """Search for users by name using the friend list (since GraphQL search is broken)."""
        try:
            users = self.fetchAllUsers()
            query_lower = query.lower()
            results = [u for u in users if u.name and query_lower in u.name.lower()]
            return results[:limit]
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Error searching users: {e}")
            return []

    @staticmethod
    def construct_cookies(c_user, xs):
        """Helper to format the raw cookie strings into the dict fbchat expects."""
        return {
            "c_user": c_user,
            "xs": xs
        }

    @staticmethod
    def save_cookies_to_file(cookies, filepath="fb_cookies.json"):
        with open(filepath, "w") as f:
            json.dump(cookies, f)

    @staticmethod
    def load_cookies_from_file(filepath="fb_cookies.json"):
        if os.path.exists(filepath):
            with open(filepath, "r") as f:
                return json.load(f)
        return None
