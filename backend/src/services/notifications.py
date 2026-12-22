import asyncio
from html import escape

from pycommontools.configs.logging import setup_logger
from pycommontools.resources.singleton import Singleton
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import Forbidden, TelegramError

from src.core.i18n import DEFAULT_LANGUAGE, category_name, text_language, tr
from src.core.keywords import MIN_PREFIX_LENGTH, keyword_id, tokenize
from src.core.settings import settings
from src.infrastructure.mongo import MongoDBRepository, normalize_keyword

logger = setup_logger("notifications")

# Telegram caps a message at 4096 characters; the full ad is one tap away anyway.
MAX_TRANSLATION_LENGTH = 1000


class NotificationService(metaclass=Singleton):
    def __init__(self) -> None:
        self.bot = Bot(token=settings.telegram_bot_token)
        self.mongo = MongoDBRepository()

    async def send_notification(
        self,
        user_id: int,
        message_text: str,
        parse_mode: str = "HTML",
        link_preview: bool = True,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool:
        try:
            await self.bot.send_message(
                chat_id=user_id,
                text=message_text,
                parse_mode=parse_mode,
                disable_web_page_preview=not link_preview,
                reply_markup=reply_markup,
            )
            logger.debug(f"Notification sent to user {user_id}")
            return True
        except Forbidden as e:
            logger.warning(f"User {user_id} blocked the bot; marking blocked: {e}")
            try:
                await self.mongo.mark_user_blocked(user_id, str(e))
            except Exception as db_error:
                logger.error(f"Failed to mark user {user_id} as blocked: {db_error}")
            return False
        except TelegramError as e:
            logger.error(f"Failed to send notification to user {user_id}: {e}")
            return False

    async def notify_new_item(self, item: dict) -> set[int]:
        """Send category notifications and return the ids of the users who got one."""
        classifications = item.get("classifications", {})
        link = item.get("tg_link", "")
        channel_name = item.get("channel_name", "")

        notified: set[int] = set()

        if not classifications:
            return notified

        all_subscribers: dict[int, str] = {}  # user id -> language
        notification_pairs = []

        for category, subcategories in classifications.items():
            if not isinstance(subcategories, list):
                continue

            for subcategory in subcategories:
                subscribers = await self.mongo.get_subscribers_for_item(
                    category, subcategory, channel_name
                )

                for subscriber in subscribers:
                    user_id = subscriber.get("user_id")
                    if user_id:
                        all_subscribers[user_id] = subscriber.get(
                            "language", DEFAULT_LANGUAGE
                        )

                notification_pairs.append((category, subcategory))

        if not all_subscribers:
            logger.debug(
                f"No subscribers for item {item.get('message_id')} "
                f"with classifications: {classifications}"
            )
            return notified

        public_link = self._convert_to_public_link(link, channel_name)

        for user_id, language in all_subscribers.items():
            notification_text = self._format_notification_multi(
                notification_pairs,
                public_link,
                channel_name,
                language,
                self._translation_for(item, language),
            )
            keyboard = self._add_translate_button(
                self._create_unsubscribe_keyboard_multi(notification_pairs, language),
                item,
                language,
            )

            success = await self.send_notification(
                user_id, notification_text, reply_markup=keyboard
            )

            if success:
                notified.add(user_id)

            await asyncio.sleep(0.1)

        logger.info(
            f"Category notifications sent: {len(notified)}/{len(all_subscribers)} "
            f"for {classifications} in channel {channel_name}"
        )

        return notified

    async def notify_keyword_subscribers(
        self, item: dict, already_notified: set[int] | None = None
    ) -> None:
        """Send keyword notifications, except to users already told about the item."""
        text = item.get("text", "")
        link = item.get("tg_link", "")
        channel_name = item.get("channel_name", "")

        if not text:
            return

        subscribers = await self.mongo.get_all_keyword_subscribers(channel_name)

        if not subscribers:
            return

        public_link = self._convert_to_public_link(link, channel_name)
        success_count = 0

        for subscriber in subscribers:
            user_id = subscriber.get("user_id")
            keywords = subscriber.get("keywords", [])

            if not user_id or not keywords:
                continue

            if already_notified and user_id in already_notified:
                continue

            # Check if any keywords match
            language = subscriber.get("language", DEFAULT_LANGUAGE)
            translation = self._translation_for(item, language)
            matched = {
                *self._match_keywords(text, keywords),
                *self._match_keywords(translation, keywords),
            }
            matched_keywords = [keyword for keyword in keywords if keyword in matched]

            if matched_keywords:
                notification_text = self._format_notification(
                    ", ".join(matched_keywords), "", public_link, language, translation
                )
                keyboard = self._add_translate_button(
                    self._create_keyword_unsubscribe_keyboard(
                        matched_keywords, language
                    ),
                    item,
                    language,
                )

                success = await self.send_notification(
                    user_id, notification_text, reply_markup=keyboard
                )

                if success:
                    success_count += 1

                await asyncio.sleep(0.1)

        if success_count > 0:
            logger.info(
                f"Keyword notifications sent: {success_count} users "
                f"for message {item.get('message_id')}"
            )

    async def notify_new_items_batch(self, items: list[dict]) -> None:
        for item in items:
            try:
                notified = await self.notify_new_item(item)
                await self.notify_keyword_subscribers(item, notified)
            except Exception as e:
                logger.error(
                    f"Error sending notification for item {item.get('message_id')}: {e}"
                )

    def _convert_to_public_link(self, private_link: str, channel_name: str = "") -> str:
        if not private_link:
            return private_link

        if "/c/" in private_link:
            parts = private_link.split("/")
            if len(parts) >= 2:
                message_id = parts[-1]
                if channel_name:
                    return f"https://t.me/{channel_name}/{message_id}"
                return f"https://t.me/baraholka_dubai/{message_id}"

        return private_link

    def _match_keywords(self, text: str, keywords: list[str]) -> list[str]:
        """Return the keywords whose words appear in the text, in order, side by side.

        Words are compared by stem; longer stems also match the start of a word.
        """
        words = [(word, normalize_keyword(word)) for word in tokenize(text)]

        def word_matches(stem: str, word: str, word_stem: str) -> bool:
            return stem == word_stem or (
                len(stem) >= MIN_PREFIX_LENGTH and word.startswith(stem)
            )

        def phrase_matches(stems: list[str]) -> bool:
            return any(
                all(
                    word_matches(stem, *word)
                    for stem, word in zip(stems, words[start:], strict=False)
                )
                for start in range(len(words) - len(stems) + 1)
            )

        matched = []
        for keyword in keywords:
            stems = [normalize_keyword(word) for word in tokenize(keyword)]
            if stems and phrase_matches(stems):
                matched.append(keyword)

        return matched

    @staticmethod
    def _translation_for(item: dict, language: str) -> str:
        """The ad's translation into the user's language, or "" if there is none."""
        return item.get(f"text_{language}") or ""

    @staticmethod
    def _format_translation(translation: str) -> str:
        if not translation:
            return ""

        if len(translation) > MAX_TRANSLATION_LENGTH:
            translation = translation[:MAX_TRANSLATION_LENGTH].rstrip() + "…"

        return f"{escape(translation)}\n\n"

    @staticmethod
    def _add_translate_button(
        keyboard: InlineKeyboardMarkup | None, item: dict, language: str
    ) -> InlineKeyboardMarkup | None:
        """Put a translate button on top if the user needs a translation we lack."""
        channel_name = item.get("channel_name")
        readable = text_language(item.get("text")) in (None, language)
        if readable or item.get(f"text_{language}") or not channel_name:
            return keyboard

        button = InlineKeyboardButton(
            tr("translate", language),
            callback_data=f"tl_{item['message_id']}_{channel_name}",
        )
        rows = keyboard.inline_keyboard if keyboard else ()
        return InlineKeyboardMarkup([[button], *rows])

    def _format_notification_multi(
        self,
        pairs: list[tuple[str, str]],
        link: str,
        channel_name: str,
        language: str = DEFAULT_LANGUAGE,
        translation: str = "",
    ) -> str:
        message = tr("new_ad", language)

        for category, subcategory in pairs:
            message += (
                f"📁 <b>{escape(category_name(category, language))}:</b> "
                f"{escape(category_name(subcategory, language))}\n"
            )

        message += "\n" + self._format_translation(translation)

        if link:
            message += f"{escape(link)}\n\n"

        if channel_name:
            channel = escape(channel_name)
            message += (
                tr("ad_channel", language)
                + f"<a href='https://t.me/{channel}'>{channel}</a>\n\n"
            )

        return message

    def _format_notification(
        self,
        category: str,
        subcategory: str,
        link: str,
        language: str = DEFAULT_LANGUAGE,
        translation: str = "",
    ) -> str:
        message = tr("new_ad", language)
        message += f"📁 <b>{escape(category)}</b>"

        if subcategory:
            message += f"\n   └ {escape(subcategory)}"

        message += "\n\n" + self._format_translation(translation)

        if link:
            message += escape(link)

        return message

    def _create_unsubscribe_keyboard_multi(
        self, pairs: list[tuple[str, str]], language: str = DEFAULT_LANGUAGE
    ) -> InlineKeyboardMarkup | None:
        from src.tg.bot import CATEGORY_IDS, SUBCATEGORY_IDS

        if not pairs:
            return None

        keyboard = []

        for category, subcategory in pairs[:3]:
            cat_id = CATEGORY_IDS.get(category)
            subcat_id = SUBCATEGORY_IDS.get(category, {}).get(subcategory)

            if cat_id is not None and subcat_id is not None:
                callback_data = f"notif_{cat_id}_{subcat_id}"
                cat_name = category_name(category, language)
                subcat_name = category_name(subcategory, language)
                button_text = f"🔕 {cat_name} → {subcat_name}"
                if len(button_text) > 40:
                    button_text = f"🔕 {cat_name[:15]}... → {subcat_name[:15]}..."
                keyboard.append(
                    [InlineKeyboardButton(button_text, callback_data=callback_data)]
                )

        return InlineKeyboardMarkup(keyboard) if keyboard else None

    def _create_keyword_unsubscribe_keyboard(
        self, matched_keywords: list[str], language: str = DEFAULT_LANGUAGE
    ) -> InlineKeyboardMarkup:
        """Create keyboard with unsubscribe buttons for matched keywords."""
        keyboard = []

        # Only the first matched keyword gets a button
        if matched_keywords:
            keyword = matched_keywords[0]
            keyboard.append(
                [
                    InlineKeyboardButton(
                        tr("unsubscribe_from", language, name=keyword),
                        callback_data=f"kw_notif_{keyword_id(keyword)}",
                    )
                ]
            )

        return InlineKeyboardMarkup(keyboard)

    def _create_unsubscribe_keyboard(
        self, category: str, subcategory: str, language: str = DEFAULT_LANGUAGE
    ) -> InlineKeyboardMarkup | None:
        """Create inline keyboard with unsubscribe button."""
        # Import here to avoid circular dependency
        from src.tg.bot import CATEGORY_IDS, SUBCATEGORY_IDS

        cat_id = CATEGORY_IDS.get(category)
        subcat_id = SUBCATEGORY_IDS.get(category, {}).get(subcategory)

        if cat_id is None or subcat_id is None:
            logger.warning(
                f"Could not create unsubscribe button for {category} → {subcategory}"
            )
            return None

        # Format: notif_{cat_id}_{subcat_id}
        callback_data = f"notif_{cat_id}_{subcat_id}"

        keyboard = [
            [
                InlineKeyboardButton(
                    tr("unsubscribe_from_category", language),
                    callback_data=callback_data,
                )
            ]
        ]

        return InlineKeyboardMarkup(keyboard)

    async def close(self) -> None:
        if self.mongo.client:
            self.mongo.client.close()
