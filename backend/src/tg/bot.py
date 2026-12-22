from html import escape

from pycommontools.configs.logging import setup_logger
from pycommontools.resources.singleton import Singleton
from telegram import (
    ChatMember,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    Update,
    User,
)
from telegram.constants import MessageLimit
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

from src.core.categories import CATEGORIES
from src.core.i18n import LANGUAGES, category_name, detect_language, tr
from src.core.keywords import (
    MAX_KEYWORD_LENGTH,
    MIN_KEYWORD_LENGTH,
    find_keyword,
    keyword_id,
    tokenize,
)
from src.core.settings import settings
from src.infrastructure.mongo import MongoDBRepository
from src.services.channels import ChannelService
from src.services.translations import TranslationLimitReached, get_translation

logger = setup_logger("bot")

# Создаем маппинг категорий и подкатегорий на короткие ID
CATEGORY_IDS = {cat: str(idx) for idx, cat in enumerate(CATEGORIES.keys())}
ID_TO_CATEGORY = {v: k for k, v in CATEGORY_IDS.items()}

# Создаем маппинг подкатегорий на короткие ID для каждой категории
SUBCATEGORY_IDS = {}
ID_TO_SUBCATEGORY = {}

for cat_idx, (category, subcategories) in enumerate(CATEGORIES.items()):
    SUBCATEGORY_IDS[category] = {
        subcat: str(subcat_idx) for subcat_idx, subcat in enumerate(subcategories)
    }
    ID_TO_SUBCATEGORY[str(cat_idx)] = {
        str(subcat_idx): subcat for subcat_idx, subcat in enumerate(subcategories)
    }


# Menu buttons, by the suffix of their text key, in keyboard order.
MENU_ROWS = [
    ["subscribe", "unsubscribe"],
    ["keywords", "channels"],
    ["list", "help"],
    ["language"],
]

# A button sends its label as a message. Labels in every language are recognised,
# because the keyboard on screen can be older than the language setting.
MENU_ACTIONS = {
    tr(f"menu_{action}", language): action
    for row in MENU_ROWS
    for action in row
    for language in LANGUAGES
}


def get_main_menu_keyboard(language: str) -> ReplyKeyboardMarkup:
    """Создает главное меню с кнопками команд."""
    keyboard = [
        [KeyboardButton(tr(f"menu_{action}", language)) for action in row]
        for row in MENU_ROWS
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)


class SubscriptionBot(metaclass=Singleton):
    def __init__(self) -> None:
        self.mongo = MongoDBRepository()
        self.application: Application | None = None

    async def _language(self, user: User) -> str:
        """The language the user chose, or a guess for someone we don't know yet."""
        stored = await self.mongo.get_user_language(user.id)
        return stored or detect_language(user.language_code)

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user

        if not user:
            raise ValueError("User information is missing")

        language = await self._language(user)
        await self.mongo.ensure_user(
            user.id, user.username or user.first_name, language
        )

        if update.message is None:
            return

        await update.message.reply_text(
            tr("welcome", language, name=escape(user.first_name)),
            reply_markup=get_main_menu_keyboard(language),
            parse_mode="HTML",
        )

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /help - помощь."""
        if update.message is None or update.effective_user is None:
            return

        language = await self._language(update.effective_user)
        await update.message.reply_text(
            tr("help", language),
            reply_markup=get_main_menu_keyboard(language),
            parse_mode="HTML",
        )

    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /cancel - отмена текущей операции."""
        if context.user_data is not None:
            context.user_data.clear()
        if update.message is None or update.effective_user is None:
            return

        language = await self._language(update.effective_user)
        await update.message.reply_text(
            tr("cancelled", language), reply_markup=get_main_menu_keyboard(language)
        )

    async def choose_language(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Команда /language - выбор языка."""
        if update.message is None:
            return

        await update.message.reply_text(
            "Выберите язык / Choose your language:",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("Русский", callback_data="lang_ru"),
                        InlineKeyboardButton("English", callback_data="lang_en"),
                    ]
                ]
            ),
        )

    async def subscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /subscribe - показать категории для подписки."""
        if update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)

        # Получаем текущие подписки пользователя
        subscriptions = await self.mongo.get_user_subscriptions(user_id)
        user_subscriptions = subscriptions.get("subscriptions", {})

        # Создаем клавиатуру с категориями
        keyboard = []
        for category in CATEGORIES.keys():
            # Подсчитываем подписки в этой категории
            subscribed_count = len(user_subscriptions.get(category, []))
            total_count = len(CATEGORIES[category])
            name = category_name(category, language)

            if subscribed_count == 0:
                emoji = "⬜"
                button_text = f"{emoji} {name}"
            elif subscribed_count == total_count:
                emoji = "✅"
                button_text = f"{emoji} {name}"
            else:
                emoji = "🔵"
                button_text = f"{emoji} {name} ({subscribed_count}/{total_count})"

            # Используем короткий ID вместо полного названия
            cat_id = CATEGORY_IDS[category]
            callback_data = f"sc_{cat_id}"

            keyboard.append(
                [InlineKeyboardButton(button_text, callback_data=callback_data)]
            )

        # Добавляем кнопку "Готово"
        keyboard.append(
            [InlineKeyboardButton(tr("done", language), callback_data="sub_done")]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)
        text = tr("subscribe_prompt", language)

        if update.callback_query:
            await update.callback_query.edit_message_text(
                text, reply_markup=reply_markup
            )
        elif update.message is not None:
            await update.message.reply_text(text, reply_markup=reply_markup)

    async def show_subcategories(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, category: str
    ):
        """Показать подкатегории для выбранной категории."""
        query = update.callback_query
        if query is None or update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)

        # Получаем текущие подписки пользователя
        subscriptions = await self.mongo.get_user_subscriptions(user_id)
        user_subscriptions = subscriptions.get("subscriptions", {})
        category_subs = user_subscriptions.get(category, [])

        # Создаем клавиатуру с подкатегориями
        keyboard = []
        subcategories = CATEGORIES.get(category, [])
        cat_id = CATEGORY_IDS[category]

        for subcategory in subcategories:
            # Помечаем подписанные подкатегории
            emoji = "✅" if subcategory in category_subs else "⬜"
            button_text = f"{emoji} {category_name(subcategory, language)}"

            # Используем короткие ID: ss_{cat_id}_{subcat_id}
            subcat_id = SUBCATEGORY_IDS[category][subcategory]
            callback_data = f"ss_{cat_id}_{subcat_id}"

            keyboard.append(
                [InlineKeyboardButton(button_text, callback_data=callback_data)]
            )

        # Добавляем кнопки управления
        keyboard.append(
            [
                InlineKeyboardButton(
                    tr("select_all", language), callback_data=f"sa_{cat_id}"
                ),
                InlineKeyboardButton(
                    tr("clear_all", language), callback_data=f"sn_{cat_id}"
                ),
            ]
        )
        keyboard.append(
            [InlineKeyboardButton(tr("back", language), callback_data="sub_back")]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = tr(
            "subcategories_prompt",
            language,
            category=category_name(category, language),
        )

        await query.edit_message_text(text, reply_markup=reply_markup)

    async def unsubscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /unsubscribe - показать категории для отписки."""
        if update.message is None or update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)

        # Получаем текущие подписки пользователя
        subscriptions = await self.mongo.get_user_subscriptions(user_id)
        user_subscriptions = subscriptions.get("subscriptions", {})

        if not user_subscriptions:
            await update.message.reply_text(tr("nothing_to_unsubscribe", language))
            return

        # Создаем клавиатуру только с подписанными категориями
        keyboard = []
        for category, subcategories in user_subscriptions.items():
            if subcategories:
                count = len(subcategories)
                button_text = f"❌ {category_name(category, language)} ({count})"
                cat_id = CATEGORY_IDS[category]
                callback_data = f"uc_{cat_id}"
                keyboard.append(
                    [InlineKeyboardButton(button_text, callback_data=callback_data)]
                )

        # Добавляем кнопку "Отменить"
        keyboard.append(
            [
                InlineKeyboardButton(
                    tr("unsubscribe_cancel", language), callback_data="unsub_cancel"
                )
            ]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            tr("unsubscribe_prompt", language), reply_markup=reply_markup
        )

    async def show_unsubscribe_subcategories(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE, category: str
    ):
        """Показать подкатегории для отписки."""
        query = update.callback_query
        if query is None or update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)

        # Получаем текущие подписки пользователя
        subscriptions = await self.mongo.get_user_subscriptions(user_id)
        user_subscriptions = subscriptions.get("subscriptions", {})
        category_subs = user_subscriptions.get(category, [])

        if not category_subs:
            await query.answer(tr("category_empty", language))
            return

        # Создаем клавиатуру с подкатегориями
        keyboard = []
        cat_id = CATEGORY_IDS[category]

        for subcategory in category_subs:
            button_text = f"❌ {category_name(subcategory, language)}"
            subcat_id = SUBCATEGORY_IDS[category][subcategory]
            callback_data = f"us_{cat_id}_{subcat_id}"
            keyboard.append(
                [InlineKeyboardButton(button_text, callback_data=callback_data)]
            )

        # Добавляем кнопки управления
        keyboard.append(
            [
                InlineKeyboardButton(
                    tr("unsubscribe_all", language), callback_data=f"ua_{cat_id}"
                )
            ]
        )
        keyboard.append(
            [InlineKeyboardButton(tr("back", language), callback_data="unsub_back")]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = tr(
            "unsubscribe_subcategories_prompt",
            language,
            category=category_name(category, language),
        )

        await query.edit_message_text(text, reply_markup=reply_markup)

    async def list_subscriptions(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ):
        """Команда /list - показать подписки пользователя."""
        if update.message is None or update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)

        subscriptions = await self.mongo.get_user_subscriptions(user_id)
        user_subscriptions = subscriptions.get("subscriptions", {})
        keywords = await self.mongo.get_user_keywords(user_id)
        channels = await self.mongo.get_user_channels(user_id)

        has_subs = bool(user_subscriptions)
        has_keywords = bool(keywords)
        has_channels = bool(channels)

        if not has_subs and not has_keywords and not has_channels:
            text = tr("list_empty", language)
        else:
            text = tr("list_title", language)

            if has_subs:
                text += tr("list_categories", language)
                for category, subcategories in user_subscriptions.items():
                    if subcategories:
                        text += f"  • {escape(category_name(category, language))}:\n"
                        for subcategory in subcategories:
                            name = category_name(subcategory, language)
                            text += f"    - {escape(name)}\n"
                text += "\n"

            if has_keywords:
                text += tr("list_keywords", language, count=len(keywords))
                for kw in keywords:
                    text += f"  • {escape(kw)}\n"
                text += "\n"

            if has_channels:
                text += tr("list_channels", language, count=len(channels))
                for ch in channels:
                    text += f"  • {escape(ch)}\n"
            else:
                text += tr("list_all_channels", language)

        await update.message.reply_text(text, parse_mode="HTML")

    async def manage_keywords(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Manage keyword subscriptions."""
        if update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)
        keywords = await self.mongo.get_user_keywords(user_id)

        keyboard = []

        # Show existing keywords with remove buttons
        if keywords:
            for keyword in keywords:
                keyboard.append(
                    [
                        InlineKeyboardButton(
                            f"❌ {keyword}",
                            callback_data=f"kw_remove_{keyword_id(keyword)}",
                        )
                    ]
                )

        # Add buttons for adding new keyword and done
        keyboard.append(
            [
                InlineKeyboardButton(
                    tr("keyword_add_button", language), callback_data="kw_add"
                )
            ]
        )
        keyboard.append(
            [InlineKeyboardButton(tr("done", language), callback_data="kw_done")]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = tr("keywords_intro", language)

        if keywords:
            text += tr("keywords_yours", language, count=len(keywords))
            for kw in keywords:
                text += f"  • {escape(kw)}\n"
            text += tr("keywords_remove_hint", language)
        else:
            text += tr("keywords_none_yet", language)

        if update.callback_query:
            await update.callback_query.edit_message_text(
                text, reply_markup=reply_markup, parse_mode="HTML"
            )
        elif update.message is not None:
            await update.message.reply_text(
                text, reply_markup=reply_markup, parse_mode="HTML"
            )

    async def request_keyword(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Request user to send a keyword."""
        if (
            context.user_data is None
            or update.callback_query is None
            or update.effective_user is None
        ):
            return

        # Set state to expect keyword input
        context.user_data["awaiting_keyword"] = True

        language = await self._language(update.effective_user)
        await update.callback_query.edit_message_text(
            tr("keyword_request", language), parse_mode="HTML"
        )

    async def manage_channels(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if update.effective_user is None:
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)
        user_channels = await self.mongo.get_user_channels(user_id)

        channel_service = ChannelService()
        all_channels = await channel_service.get_all_channels()

        keyboard = []

        for channel in all_channels:
            channel_name = channel["name"]
            is_selected = channel_name in user_channels
            emoji = "✅" if is_selected else "⬜"
            button_text = f"{emoji} {channel_name}"

            keyboard.append(
                [
                    InlineKeyboardButton(
                        button_text, callback_data=f"ch_toggle_{channel_name}"
                    )
                ]
            )

        keyboard.append(
            [
                InlineKeyboardButton(
                    tr("select_all", language), callback_data="ch_select_all"
                ),
                InlineKeyboardButton(
                    tr("clear_all", language), callback_data="ch_clear_all"
                ),
            ]
        )
        keyboard.append(
            [InlineKeyboardButton(tr("done", language), callback_data="ch_done")]
        )

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = tr("channels_intro", language)

        if user_channels:
            text += tr("channels_yours", language, count=len(user_channels))
            for ch in user_channels:
                text += f"  • {escape(ch)}\n"
            text += "\n"
        else:
            text += tr("channels_none_selected", language)

        text += tr("channels_hint", language)

        if update.callback_query:
            await update.callback_query.edit_message_text(
                text, reply_markup=reply_markup, parse_mode="HTML"
            )
        elif update.message is not None:
            await update.message.reply_text(
                text, reply_markup=reply_markup, parse_mode="HTML"
            )

    async def handle_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Обработка текстовых сообщений от пользователя."""
        if (
            not update.message
            or not update.message.text
            or update.effective_user is None
        ):
            return

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)
        text = update.message.text.strip()
        user_data = context.user_data

        # Check if we're waiting for keyword input
        if user_data is not None and user_data.get("awaiting_keyword"):
            keyword = text.lower().strip()

            # Считаем только буквы и цифры: по остальным символам поиск не работает
            if len("".join(tokenize(keyword))) < MIN_KEYWORD_LENGTH:
                await update.message.reply_text(
                    tr("keyword_too_short", language, min=MIN_KEYWORD_LENGTH)
                )
                return

            if len(keyword) > MAX_KEYWORD_LENGTH:
                await update.message.reply_text(
                    tr("keyword_too_long", language, max=MAX_KEYWORD_LENGTH)
                )
                return

            # Add keyword
            await self.mongo.add_keyword(user_id, keyword)
            user_data["awaiting_keyword"] = False

            await update.message.reply_text(
                tr("keyword_added", language, keyword=escape(keyword)),
                parse_mode="HTML",
            )

            # Show keywords management again
            await self.manage_keywords(update, context)
            return

        # Handle menu buttons
        action = MENU_ACTIONS.get(text)
        if action == "subscribe":
            await self.subscribe(update, context)
        elif action == "unsubscribe":
            await self.unsubscribe(update, context)
        elif action == "keywords":
            await self.manage_keywords(update, context)
        elif action == "channels":
            await self.manage_channels(update, context)
        elif action == "list":
            await self.list_subscriptions(update, context)
        elif action == "help":
            await self.help_command(update, context)
        elif action == "language":
            await self.choose_language(update, context)
        else:
            await update.message.reply_text(
                tr("unknown_message", language),
                reply_markup=get_main_menu_keyboard(language),
            )

    async def _pop_keyword(self, user_id: int, token: str) -> str | None:
        """Remove the keyword a button refers to and return it, if it still exists."""
        keyword = find_keyword(token, await self.mongo.get_user_keywords(user_id))
        if keyword is not None:
            await self.mongo.remove_keyword(user_id, keyword)
        return keyword

    async def _translate(self, data: str) -> str | None:
        """Translate the ad a button refers to (tl_{message_id}_{channel})."""
        message_id, _, channel = data.removeprefix("tl_").partition("_")

        if not message_id.isdecimal():
            return None
        if not await ChannelService().get_channel_by_name(channel):
            return None

        try:
            return await get_translation(self.mongo.db, channel, int(message_id))
        except TranslationLimitReached:
            logger.warning("The daily limit of on-demand translations is reached")
            return None
        except Exception as e:
            logger.exception(f"Failed to translate {channel}/{message_id}: {e}")
            return None

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработка нажатий на inline кнопки."""
        query = update.callback_query
        if not query or not query.data or not update.effective_user:
            return

        await query.answer()

        user_id = update.effective_user.id
        language = await self._language(update.effective_user)
        data = query.data

        # Язык
        if data.startswith("lang_"):
            chosen = data.removeprefix("lang_")
            if chosen not in LANGUAGES:
                return

            await self.mongo.set_user_language(user_id, chosen)
            await query.edit_message_text(tr("language_changed", chosen))

            # Only a new message can replace the menu keyboard
            if isinstance(query.message, Message):
                await query.message.reply_text(
                    tr("help", chosen),
                    reply_markup=get_main_menu_keyboard(chosen),
                    parse_mode="HTML",
                )

        # Перевод объявления
        elif data.startswith("tl_"):
            if not isinstance(query.message, Message):
                return

            translation = await self._translate(data)
            if translation is None:
                text = tr("translation_failed", language)
            else:
                text = tr("translation", language) + translation

            await query.message.reply_text(
                text[: MessageLimit.MAX_TEXT_LENGTH], do_quote=True
            )

        # Подписка
        elif data.startswith("sc_"):
            # Показать подкатегории для выбранной категории
            cat_id = data.replace("sc_", "")
            category = ID_TO_CATEGORY[cat_id]
            await self.show_subcategories(update, context, category)

        elif data.startswith("ss_"):
            # Переключить подписку на подкатегорию (ss_{cat_id}_{subcat_id})
            parts = data.replace("ss_", "").split("_")
            if len(parts) == 2:
                cat_id, subcat_id = parts
                category = ID_TO_CATEGORY[cat_id]
                subcategory = ID_TO_SUBCATEGORY[cat_id][subcat_id]
                await self.mongo.toggle_subcategory_subscription(
                    user_id, category, subcategory
                )
                # Обновляем клавиатуру
                await self.show_subcategories(update, context, category)

        elif data.startswith("sa_"):
            # Подписаться на все подкатегории в категории
            cat_id = data.replace("sa_", "")
            category = ID_TO_CATEGORY[cat_id]
            await self.mongo.subscribe_to_subcategories(
                user_id, category, CATEGORIES[category]
            )
            # Обновляем клавиатуру
            await self.show_subcategories(update, context, category)

        elif data.startswith("sn_"):
            # Отписаться от всех подкатегорий в категории
            cat_id = data.replace("sn_", "")
            category = ID_TO_CATEGORY[cat_id]
            subscriptions = await self.mongo.get_user_subscriptions(user_id)
            user_subscriptions = subscriptions.get("subscriptions", {})
            category_subs = user_subscriptions.get(category, [])

            for subcategory in category_subs:
                await self.mongo.remove_subcategory_subscription(
                    user_id, category, subcategory
                )
            # Обновляем клавиатуру
            await self.show_subcategories(update, context, category)

        elif data == "sub_back":
            # Вернуться к списку категорий
            await self.subscribe(update, context)

        elif data == "sub_done":
            # Завершение подписки
            subscriptions = await self.mongo.get_user_subscriptions(user_id)
            user_subscriptions = subscriptions.get("subscriptions", {})

            if user_subscriptions:
                text = tr("subscriptions_updated", language)
                for category, subcategories in user_subscriptions.items():
                    if subcategories:
                        text += f"📁 {category_name(category, language)}:\n"
                        for subcategory in subcategories:
                            text += f"  • {category_name(subcategory, language)}\n"
                        text += "\n"
            else:
                text = tr("no_subscriptions", language)

            await query.edit_message_text(text)

        # Отписка
        elif data.startswith("uc_"):
            # Показать подкатегории для отписки
            cat_id = data.replace("uc_", "")
            category = ID_TO_CATEGORY[cat_id]
            await self.show_unsubscribe_subcategories(update, context, category)

        elif data.startswith("us_"):
            # Отписаться от подкатегории (us_{cat_id}_{subcat_id})
            parts = data.replace("us_", "").split("_")
            if len(parts) == 2:
                cat_id, subcat_id = parts
                category = ID_TO_CATEGORY[cat_id]
                subcategory = ID_TO_SUBCATEGORY[cat_id][subcat_id]
                await self.mongo.remove_subcategory_subscription(
                    user_id, category, subcategory
                )
                # Обновляем клавиатуру
                await self.show_unsubscribe_subcategories(update, context, category)

        elif data.startswith("ua_"):
            # Отписаться от всех подкатегорий в категории
            cat_id = data.replace("ua_", "")
            category = ID_TO_CATEGORY[cat_id]
            subscriptions = await self.mongo.get_user_subscriptions(user_id)
            user_subscriptions = subscriptions.get("subscriptions", {})
            category_subs = user_subscriptions.get(category, [])

            for subcategory in list(category_subs):
                await self.mongo.remove_subcategory_subscription(
                    user_id, category, subcategory
                )

            text = tr(
                "unsubscribed_category",
                language,
                category=category_name(category, language),
            )
            await query.edit_message_text(text)

        elif data == "unsub_back":
            # Вернуться к списку категорий для отписки
            # Нужно создать новое сообщение, так как метод unsubscribe ожидает message
            await query.edit_message_text(tr("unsubscribe_back", language))

        elif data == "unsub_cancel":
            # Отмена отписки
            await query.edit_message_text(tr("unsubscribe_cancelled", language))

        elif data.startswith("notif_"):
            # Отписаться от подкатегории из уведомления (notif_{cat_id}_{subcat_id})
            parts = data.replace("notif_", "").split("_")
            if len(parts) == 2:
                cat_id, subcat_id = parts
                notif_category = ID_TO_CATEGORY.get(cat_id)
                notif_subcategory = ID_TO_SUBCATEGORY.get(cat_id, {}).get(subcat_id)

                if notif_category and notif_subcategory:
                    await self.mongo.remove_subcategory_subscription(
                        user_id, notif_category, notif_subcategory
                    )

                    # Show quick confirmation
                    await query.answer(
                        tr("unsubscribed", language),
                        show_alert=False,
                    )

                    # Get updated subscriptions
                    subscriptions = await self.mongo.get_user_subscriptions(user_id)
                    user_subscriptions = subscriptions.get("subscriptions", {})

                    # Format subscription list
                    text = tr(
                        "unsubscribed_from",
                        language,
                        category=escape(category_name(notif_category, language)),
                        subcategory=escape(category_name(notif_subcategory, language)),
                    )
                    if user_subscriptions:
                        text += tr("current_subscriptions", language)
                        for cat, subcats in user_subscriptions.items():
                            if subcats:
                                name = category_name(cat, language)
                                text += f"📁 <b>{escape(name)}</b>:\n"
                                for subcat in subcats:
                                    name = category_name(subcat, language)
                                    text += f"  • {escape(name)}\n"
                                text += "\n"
                    else:
                        text += tr("no_subscriptions_left", language)

                    # Send new message with updated subscriptions
                    if isinstance(query.message, Message):
                        await query.message.reply_text(text, parse_mode="HTML")

                    logger.info(
                        f"User {user_id} unsubscribed from "
                        f"{notif_category} → {notif_subcategory} "
                        "via notification button"
                    )
                else:
                    await query.answer(
                        tr("category_not_found", language), show_alert=True
                    )

        # Keyword management
        elif data == "kw_add":
            # Request keyword from user
            await self.request_keyword(update, context)

        elif data.startswith("kw_remove_"):
            # Remove keyword from management UI
            keyword = await self._pop_keyword(user_id, data.removeprefix("kw_remove_"))
            if keyword:
                await query.answer(
                    tr("keyword_removed", language, keyword=keyword), show_alert=False
                )
            # Refresh keywords list
            await self.manage_keywords(update, context)

        elif data.startswith("kw_notif_"):
            # Remove keyword from notification
            keyword = await self._pop_keyword(user_id, data.removeprefix("kw_notif_"))
            if keyword is None:
                # The button was already used, or the keyword was removed elsewhere
                if isinstance(query.message, Message):
                    await query.message.reply_text(
                        tr("keyword_already_removed", language)
                    )
                return

            # Show confirmation
            await query.answer(tr("unsubscribed", language), show_alert=False)

            # Get updated keywords
            keywords = await self.mongo.get_user_keywords(user_id)

            # Format message with updated keywords list
            text = tr("keyword_unsubscribed", language, keyword=escape(keyword))
            if keywords:
                text += tr("keywords_left", language, count=len(keywords))
                for kw in keywords:
                    text += f"  • {escape(kw)}\n"
            else:
                text += tr("no_keywords_left", language)

            # Send new message with updated info
            if isinstance(query.message, Message):
                await query.message.reply_text(text, parse_mode="HTML")

            logger.info(
                f"User {user_id} unsubscribed from keyword '{keyword}' "
                "via notification button"
            )

        elif data == "kw_done":
            # Finish keyword management
            keywords = await self.mongo.get_user_keywords(user_id)
            if keywords:
                text = tr("keywords_done", language, count=len(keywords))
                for kw in keywords:
                    text += f"  • {kw}\n"
                text += tr("keywords_done_hint", language)
            else:
                text = tr("no_keywords", language)

            await query.edit_message_text(text)

        # Channel management
        elif data.startswith("ch_toggle_"):
            channel_name = data.replace("ch_toggle_", "")
            await self.mongo.toggle_channel(user_id, channel_name)
            await self.manage_channels(update, context)

        elif data == "ch_select_all":
            channel_service = ChannelService()
            all_channels = await channel_service.get_all_channels()
            channel_names = [ch["name"] for ch in all_channels]
            await self.mongo.set_all_channels(user_id, channel_names)
            await self.manage_channels(update, context)

        elif data == "ch_clear_all":
            await self.mongo.clear_all_channels(user_id)
            await self.manage_channels(update, context)

        elif data == "ch_done":
            user_channels = await self.mongo.get_user_channels(user_id)
            if user_channels:
                text = tr("channels_done", language, count=len(user_channels))
                for ch in user_channels:
                    text += f"  • {escape(ch)}\n"
                text += tr("channels_done_hint", language)
            else:
                text = tr("channels_done_all", language)

            await query.edit_message_text(text, parse_mode="HTML")

    async def track_activity(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Clear the blocked flag for any user who interacts with the bot.

        Runs in group -1 ahead of every other handler; must never raise.
        """
        user = update.effective_user
        if user is None:
            return

        try:
            await self.mongo.clear_user_blocked(user.id)
        except Exception as e:
            logger.error(f"Failed to clear blocked flag for user {user.id}: {e}")

    async def on_my_chat_member(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Track the user blocking (kicked) / unblocking (member) the bot."""
        member_update = update.my_chat_member
        if member_update is None or member_update.chat.type != "private":
            return

        user_id = member_update.from_user.id
        new_status = member_update.new_chat_member.status

        try:
            if new_status == ChatMember.BANNED:
                await self.mongo.mark_user_blocked(user_id, "my_chat_member: kicked")
                logger.info(f"User {user_id} blocked the bot (my_chat_member)")
            elif new_status == ChatMember.MEMBER:
                await self.mongo.clear_user_blocked(user_id)
                logger.info(f"User {user_id} unblocked the bot (my_chat_member)")
        except Exception as e:
            logger.error(f"Failed to update blocked flag for user {user_id}: {e}")

    def register_activity_handlers(self, application: Application | None) -> None:
        """Register blocked-user tracking handlers on the application."""
        if application is None:
            raise RuntimeError("Application is not initialized")

        # group=-1 runs before the default group 0, so it never shadows commands.
        application.add_handler(TypeHandler(Update, self.track_activity), group=-1)
        application.add_handler(
            ChatMemberHandler(self.on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
        )

    async def setup(self):
        """Настройка бота (регистрация обработчиков)."""
        logger.info("Setting up subscription bot...")

        # Создаем приложение
        app = Application.builder().token(settings.telegram_bot_token).build()
        self.application = app

        # Отслеживание блокировки бота пользователями
        self.register_activity_handlers(app)

        # Регистрируем обработчики команд
        app.add_handler(CommandHandler("start", self.start))
        app.add_handler(CommandHandler("help", self.help_command))
        app.add_handler(CommandHandler("subscribe", self.subscribe))
        app.add_handler(CommandHandler("unsubscribe", self.unsubscribe))
        app.add_handler(CommandHandler("keywords", self.manage_keywords))
        app.add_handler(CommandHandler("channels", self.manage_channels))
        app.add_handler(CommandHandler("list", self.list_subscriptions))
        app.add_handler(CommandHandler("language", self.choose_language))
        app.add_handler(CommandHandler("cancel", self.cancel))

        # Регистрируем обработчик callback
        app.add_handler(CallbackQueryHandler(self.handle_callback))

        # Регистрируем обработчик текстовых сообщений (должен быть последним)
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message)
        )

        # Инициализируем приложение
        await app.initialize()
        await app.start()

        logger.info("Bot setup complete")

        return self.application

    async def shutdown(self):
        """Остановка бота."""
        if self.application:
            logger.info("Shutting down bot application...")
            await self.application.stop()
            await self.application.shutdown()

        if self.mongo.client:
            self.mongo.client.close()
