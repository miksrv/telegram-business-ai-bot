"""
Shared test doubles for handler tests — a minimal stand-in for telebot.TeleBot
that captures registered handlers and outgoing calls, plus lightweight fakes
for the telebot objects handlers receive (Message, CallbackQuery, ...).

Not a test module itself (no test_ functions here), so pytest won't collect it.
"""

from types import SimpleNamespace


class FakeUser:
    def __init__(self, id=1, first_name="Test", last_name=None, username=None):  # noqa: A002
        self.id = id
        self.first_name = first_name
        self.last_name = last_name
        self.username = username


class FakeChat:
    def __init__(self, id):  # noqa: A002
        self.id = id


class FakeMessage:
    def __init__(
        self,
        text="",
        chat_id=1,
        user_id=1,
        business_connection_id=None,
        caption=None,
        from_user=None,
        message_id=1,
    ):
        self.text = text
        self.caption = caption
        self.chat = FakeChat(chat_id)
        self.from_user = from_user or FakeUser(user_id)
        self.business_connection_id = business_connection_id
        self.message_id = message_id


class FakeCallback:
    def __init__(self, data, user_id=1, chat_id=1, message_id=1):
        self.data = data
        self.id = "cbq1"
        self.from_user = FakeUser(user_id)
        self.message = FakeMessage(chat_id=chat_id, user_id=user_id, message_id=message_id)


class FakeBusinessConnection:
    def __init__(self, id, user_id, can_reply=True, is_enabled=True, user_chat_id=None):  # noqa: A002
        self.id = id
        self.user = FakeUser(user_id)
        self.can_reply = can_reply
        self.is_enabled = is_enabled
        self.user_chat_id = user_chat_id


class FakeDeletedMessages:
    def __init__(self, message_ids, chat_id, business_connection_id):
        self.message_ids = message_ids
        self.chat = FakeChat(chat_id)
        self.business_connection_id = business_connection_id


class FakeBot:
    """
    Captures handlers registered via telebot-style decorators and every
    outgoing call, so tests can dispatch a fake update straight into the
    handler under test and assert on what the bot tried to send.
    """

    def __init__(self):
        self.command_handlers = {}
        self.business_connection_handlers = []
        self.business_message_handlers = []
        self.edited_business_message_handlers = []
        self.deleted_business_messages_handlers = []
        self.callback_handlers = []  # list of (predicate, func)

        self.sent = []  # (chat_id, text, kwargs)
        self.answered = []  # (call_id, text)
        self.edited_markup = []  # (chat_id, message_id, reply_markup)

    # -- registration decorators (mirroring telebot.TeleBot's API surface) --

    def message_handler(self, commands=None, **kwargs):
        def decorator(func):
            for c in commands or []:
                self.command_handlers[c] = func
            return func

        return decorator

    def business_connection_handler(self, **kwargs):
        def decorator(func):
            self.business_connection_handlers.append(func)
            return func

        return decorator

    def business_message_handler(self, **kwargs):
        def decorator(func):
            self.business_message_handlers.append(func)
            return func

        return decorator

    def edited_business_message_handler(self, **kwargs):
        def decorator(func):
            self.edited_business_message_handlers.append(func)
            return func

        return decorator

    def deleted_business_messages_handler(self, **kwargs):
        def decorator(func):
            self.deleted_business_messages_handlers.append(func)
            return func

        return decorator

    def callback_query_handler(self, func=None, **kwargs):
        predicate = func

        def decorator(handler_func):
            self.callback_handlers.append((predicate, handler_func))
            return handler_func

        return decorator

    # -- outgoing API surface used by handlers --

    def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text, kwargs))
        return SimpleNamespace(message_id=len(self.sent))

    def answer_callback_query(self, call_id, text=None, **kwargs):
        self.answered.append((call_id, text))

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None, **kwargs):
        self.edited_markup.append((chat_id, message_id, reply_markup))

    # -- test-side dispatch helper --

    def dispatch_callback(self, call):
        for predicate, handler in self.callback_handlers:
            if predicate(call):
                handler(call)
                return
        raise AssertionError(f"no callback handler matched data={call.data!r}")


class FailingBot(FakeBot):
    """
    A FakeBot that can simulate the Telegram API failing, to exercise
    handlers' except-Exception fallback branches.
    """

    def __init__(self, raise_send_for=None, raise_edit=False):
        super().__init__()
        self._raise_send_for = raise_send_for
        self._raise_edit = raise_edit

    def send_message(self, chat_id, text, **kwargs):
        if self._raise_send_for is not None and chat_id == self._raise_send_for:
            raise RuntimeError("Telegram API is down")
        return super().send_message(chat_id, text, **kwargs)

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None, **kwargs):
        if self._raise_edit:
            raise RuntimeError("Telegram API is down")
        return super().edit_message_reply_markup(chat_id, message_id, reply_markup=reply_markup, **kwargs)
