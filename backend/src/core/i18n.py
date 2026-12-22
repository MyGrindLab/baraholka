"""Interface languages: bot texts, and English names for the categories.

Categories are stored, subscribed to and filtered by their Russian name; only what
people read is translated.
"""

import re

from src.core.categories import CATEGORY_NAMES_EN

LANGUAGES = ("ru", "en")

# Users from before the bot had languages keep getting Russian.
DEFAULT_LANGUAGE = "ru"

# Telegram interface languages whose speakers most likely read Russian.
RUSSIAN_SPEAKING = {"ru", "uk", "be", "kk", "ky", "uz", "tg", "hy", "az"}

# Ads are translated from either language into the other.
OTHER_LANGUAGE = {"ru": "en", "en": "ru"}

# Links and usernames are Latin whatever language the ad is in.
LINKS = re.compile(r"\S+://\S+|@\w+")

# Russian ads are full of Latin brand names, so this share of Cyrillic is enough.
MIN_RUSSIAN_SHARE = 0.2

TEXTS: dict[str, dict[str, str]] = {
    # ---- main menu
    "menu_subscribe": {"ru": "🔔 Подписаться", "en": "🔔 Subscribe"},
    "menu_unsubscribe": {"ru": "🔕 Отписаться", "en": "🔕 Unsubscribe"},
    "menu_keywords": {"ru": "🔑 Ключевые слова", "en": "🔑 Keywords"},
    "menu_channels": {"ru": "📡 Каналы", "en": "📡 Channels"},
    "menu_list": {"ru": "📋 Мои подписки", "en": "📋 My subscriptions"},
    "menu_help": {"ru": "❓ Помощь", "en": "❓ Help"},
    # Readable in either language, for whoever ended up in the wrong one.
    "menu_language": {"ru": "🌐 Язык / Language", "en": "🌐 Language / Язык"},
    # ---- shared buttons
    "done": {"ru": "✔️ Готово", "en": "✔️ Done"},
    "back": {"ru": "↩️ Назад", "en": "↩️ Back"},
    "select_all": {"ru": "✔️ Выбрать все", "en": "✔️ Select all"},
    "clear_all": {"ru": "✖️ Очистить все", "en": "✖️ Clear all"},
    # ---- general
    "welcome": {
        "ru": (
            "👋 Привет, {name}!\n\n"
            "Я бот для уведомлений о новых объявлениях на Baraholka Dubai.\n\n"
            "🌐 Просматривайте все объявления на "
            "<a href='https://baraholka.site'>baraholka.site</a>\n\n"
            "Используйте кнопки меню ниже или команды:\n"
            "/subscribe - Подписаться на категории\n"
            "/unsubscribe - Отписаться от категорий\n"
            "/keywords - Управление ключевыми словами\n"
            "/channels - Выбрать каналы\n"
            "/list - Посмотреть свои подписки\n"
            "/language - Язык / Language\n"
            "/help - Помощь\n"
        ),
        "en": (
            "👋 Hi, {name}!\n\n"
            "I send notifications about new ads on Baraholka Dubai.\n\n"
            "🌐 Browse all ads at "
            "<a href='https://baraholka.site'>baraholka.site</a>\n\n"
            "Use the menu buttons below or these commands:\n"
            "/subscribe - Subscribe to categories\n"
            "/unsubscribe - Unsubscribe from categories\n"
            "/keywords - Manage keywords\n"
            "/channels - Choose channels\n"
            "/list - See your subscriptions\n"
            "/language - Language / Язык\n"
            "/help - Help\n"
        ),
    },
    "help": {
        "ru": (
            "📚 Помощь по использованию бота\n\n"
            "🌐 Просматривайте объявления на "
            "<a href='https://baraholka.site'>baraholka.site</a>\n\n"
            "🔔 /subscribe - Подписаться на категории\n"
            "Выберите категории, о которых хотите получать уведомления.\n\n"
            "🔕 /unsubscribe - Отписаться от категорий\n"
            "Отмените подписку на категории.\n\n"
            "🔑 /keywords - Управление ключевыми словами\n"
            "Добавьте слова, и получайте уведомления при их упоминании "
            "в объявлении или в его переводе на русский.\n\n"
            "📡 /channels - Выбрать каналы\n"
            "Выберите каналы, от которых хотите получать уведомления.\n"
            "Если не выбрано ни одного канала - уведомления приходят от всех.\n\n"
            "📋 /list - Список ваших подписок\n"
            "Посмотрите, на какие категории вы подписаны.\n\n"
            "🌐 /language - Язык / Language\n"
            "Выберите русский или английский.\n\n"
            "При появлении нового объявления в выбранной категории "
            "или с вашим ключевым словом вы получите уведомление."
        ),
        "en": (
            "📚 How to use this bot\n\n"
            "🌐 Browse ads at "
            "<a href='https://baraholka.site'>baraholka.site</a>\n\n"
            "🔔 /subscribe - Subscribe to categories\n"
            "Choose the categories you want to be notified about.\n\n"
            "🔕 /unsubscribe - Unsubscribe from categories\n"
            "Stop notifications for a category.\n\n"
            "🔑 /keywords - Manage keywords\n"
            "Add words and get notified when an ad mentions them, "
            "in the original or in its English translation.\n\n"
            "📡 /channels - Choose channels\n"
            "Choose the channels you want notifications from.\n"
            "If none are selected, you get notifications from all of them.\n\n"
            "📋 /list - Your subscriptions\n"
            "See which categories you are subscribed to.\n\n"
            "🌐 /language - Language / Язык\n"
            "Choose English or Russian.\n\n"
            "You will be notified when a new ad appears in one of your categories "
            "or contains one of your keywords."
        ),
    },
    "cancelled": {"ru": "Операция отменена.", "en": "Cancelled."},
    "unknown_message": {
        "ru": (
            "Извините, я не понимаю это сообщение. 🤔\n\n"
            "Используйте /help для получения помощи.\n\n"
        ),
        "en": (
            "Sorry, I don't understand this message. 🤔\n\n"
            "Use /help to see what I can do.\n\n"
        ),
    },
    "language_changed": {
        "ru": "✅ Язык бота: русский",
        "en": "✅ Bot language: English",
    },
    # ---- subscribing
    "subscribe_prompt": {
        "ru": (
            "🔔 Выберите категории для подписки:\n\n"
            "✅ - Все подкатегории выбраны\n"
            "🔵 - Частично выбрано\n"
            "⬜ - Не выбрано\n\n"
            "Нажмите на категорию, чтобы выбрать подкатегории."
        ),
        "en": (
            "🔔 Choose categories to subscribe to:\n\n"
            "✅ - All subcategories selected\n"
            "🔵 - Some selected\n"
            "⬜ - None selected\n\n"
            "Tap a category to choose its subcategories."
        ),
    },
    "subcategories_prompt": {
        "ru": (
            '🔔 Подкатегории в категории "{category}":\n\n'
            "✅ - Вы подписаны\n"
            "⬜ - Не подписаны\n\n"
            "Выберите подкатегории для подписки."
        ),
        "en": (
            '🔔 Subcategories of "{category}":\n\n'
            "✅ - Subscribed\n"
            "⬜ - Not subscribed\n\n"
            "Choose subcategories to subscribe to."
        ),
    },
    "subscriptions_updated": {
        "ru": "✅ Подписки обновлены!\n\nВы подписаны на:\n\n",
        "en": "✅ Subscriptions updated!\n\nYou are subscribed to:\n\n",
    },
    "no_subscriptions": {
        "ru": "У вас нет активных подписок.",
        "en": "You have no active subscriptions.",
    },
    # ---- unsubscribing
    "nothing_to_unsubscribe": {
        "ru": (
            "У вас нет активных подписок.\n"
            "Используйте /subscribe чтобы подписаться на категории."
        ),
        "en": (
            "You have no active subscriptions.\n"
            "Use /subscribe to subscribe to categories."
        ),
    },
    "unsubscribe_prompt": {
        "ru": "🔕 Выберите категорию для отписки:",
        "en": "🔕 Choose a category to unsubscribe from:",
    },
    "unsubscribe_cancel": {"ru": "↩️ Отменить", "en": "↩️ Cancel"},
    "unsubscribe_cancelled": {
        "ru": "Отписка отменена.",
        "en": "Nothing was changed.",
    },
    "unsubscribe_all": {
        "ru": "✖️ Отписаться от всех",
        "en": "✖️ Unsubscribe from all",
    },
    "unsubscribe_subcategories_prompt": {
        "ru": (
            '🔕 Ваши подписки в категории "{category}":\n\n'
            "Выберите подкатегории для отписки."
        ),
        "en": (
            '🔕 Your subscriptions in "{category}":\n\n'
            "Choose subcategories to unsubscribe from."
        ),
    },
    "category_empty": {
        "ru": "Нет подписок в этой категории",
        "en": "No subscriptions in this category",
    },
    "unsubscribed_category": {
        "ru": "✅ Вы отписались от всех подкатегорий в категории: {category}",
        "en": "✅ You unsubscribed from everything in: {category}",
    },
    "unsubscribe_back": {
        "ru": "↩️ Используйте /unsubscribe чтобы вернуться к списку категорий.",
        "en": "↩️ Use /unsubscribe to go back to the list of categories.",
    },
    "unsubscribed": {"ru": "✅ Отписка выполнена", "en": "✅ Unsubscribed"},
    "unsubscribed_from": {
        "ru": "✅ Вы отписались от: <b>{category}</b> → {subcategory}\n\n",
        "en": "✅ You unsubscribed from: <b>{category}</b> → {subcategory}\n\n",
    },
    "current_subscriptions": {
        "ru": "📋 Ваши текущие подписки:\n\n",
        "en": "📋 Your current subscriptions:\n\n",
    },
    "no_subscriptions_left": {
        "ru": (
            "У вас больше нет активных подписок.\n"
            "Используйте /subscribe для новых подписок."
        ),
        "en": (
            "You have no active subscriptions left.\nUse /subscribe to add new ones."
        ),
    },
    "category_not_found": {
        "ru": "Ошибка: категория не найдена",
        "en": "Error: category not found",
    },
    # ---- /list
    "list_empty": {
        "ru": (
            "У вас нет активных подписок.\n\n"
            "Используйте /subscribe для подписки на категории\n"
            "или /keywords для добавления ключевых слов\n"
            "или /channels для выбора каналов."
        ),
        "en": (
            "You have no active subscriptions.\n\n"
            "Use /subscribe to subscribe to categories,\n"
            "/keywords to add keywords\n"
            "or /channels to choose channels."
        ),
    },
    "list_title": {"ru": "📋 Ваши подписки:\n\n", "en": "📋 Your subscriptions:\n\n"},
    "list_categories": {
        "ru": "📁 <b>Категории:</b>\n",
        "en": "📁 <b>Categories:</b>\n",
    },
    "list_keywords": {
        "ru": "🔑 <b>Ключевые слова ({count}):</b>\n",
        "en": "🔑 <b>Keywords ({count}):</b>\n",
    },
    "list_channels": {
        "ru": "📡 <b>Каналы ({count}):</b>\n",
        "en": "📡 <b>Channels ({count}):</b>\n",
    },
    "list_all_channels": {
        "ru": "📡 <b>Каналы:</b> Все каналы\n",
        "en": "📡 <b>Channels:</b> All channels\n",
    },
    # ---- keywords
    "keyword_add_button": {
        "ru": "➕ Добавить ключевое слово",
        "en": "➕ Add a keyword",
    },
    "keywords_intro": {
        "ru": (
            "🔑 <b>Ключевые слова</b>\n\n"
            "Вы будете получать уведомления, когда в объявлении встретится "
            "одно из ваших ключевых слов.\n\n"
        ),
        "en": (
            "🔑 <b>Keywords</b>\n\n"
            "You will be notified when an ad contains one of your keywords.\n\n"
        ),
    },
    "keywords_yours": {
        "ru": "📝 Ваши ключевые слова ({count}):\n",
        "en": "📝 Your keywords ({count}):\n",
    },
    "keywords_remove_hint": {
        "ru": "\nНажмите на слово, чтобы удалить его.",
        "en": "\nTap a keyword to remove it.",
    },
    "keywords_none_yet": {
        "ru": 'У вас пока нет ключевых слов.\nНажмите "➕ Добавить" чтобы добавить.',
        "en": 'You have no keywords yet.\nTap "➕ Add a keyword" to add one.',
    },
    "keyword_request": {
        "ru": (
            "🔑 Отправьте ключевое слово, которое хотите добавить.\n\n"
            "Например: <code>iPhone</code>, <code>квартира</code>, "
            "<code>авто</code>\n\n"
            "Отправьте /cancel чтобы отменить."
        ),
        "en": (
            "🔑 Send the keyword you want to add.\n\n"
            "For example: <code>iPhone</code>, <code>apartment</code>, "
            "<code>sofa</code>\n\n"
            "Send /cancel to cancel."
        ),
    },
    "keyword_too_short": {
        "ru": (
            "❌ Ключевое слово слишком короткое "
            "(минимум {min} буквы или цифры). Попробуйте снова."
        ),
        "en": (
            "❌ This keyword is too short "
            "(at least {min} letters or digits). Please try again."
        ),
    },
    "keyword_too_long": {
        "ru": "❌ Ключевое слово слишком длинное (максимум {max} символов).",
        "en": "❌ This keyword is too long (at most {max} characters).",
    },
    "keyword_added": {
        "ru": "✅ Ключевое слово добавлено: <b>{keyword}</b>",
        "en": "✅ Keyword added: <b>{keyword}</b>",
    },
    "keyword_removed": {"ru": "✅ Удалено: {keyword}", "en": "✅ Removed: {keyword}"},
    "keyword_already_removed": {
        "ru": (
            "Вы уже отписались от этого ключевого слова.\n"
            "Ваши ключевые слова: /keywords"
        ),
        "en": ("You already unsubscribed from this keyword.\nYour keywords: /keywords"),
    },
    "keyword_unsubscribed": {
        "ru": "✅ Вы отписались от ключевого слова: <b>{keyword}</b>\n\n",
        "en": "✅ You unsubscribed from the keyword: <b>{keyword}</b>\n\n",
    },
    "keywords_left": {
        "ru": "🔑 Ваши оставшиеся ключевые слова ({count}):\n",
        "en": "🔑 Your remaining keywords ({count}):\n",
    },
    "no_keywords_left": {
        "ru": (
            "У вас больше нет ключевых слов.\n"
            "Используйте /keywords для добавления новых."
        ),
        "en": "You have no keywords left.\nUse /keywords to add new ones.",
    },
    "keywords_done": {
        "ru": "✅ У вас {count} ключевых слов:\n\n",
        "en": "✅ Your keywords ({count}):\n\n",
    },
    "keywords_done_hint": {
        "ru": "\n Вы будете получать уведомления о новых объявлениях!",
        "en": "\nYou will be notified about new ads!",
    },
    "no_keywords": {"ru": "У вас нет ключевых слов.", "en": "You have no keywords."},
    # ---- channels
    "channels_intro": {
        "ru": (
            "📡 <b>Выбор каналов</b>\n\n"
            "Выберите каналы, от которых хотите получать уведомления.\n\n"
            "✅ - Выбран\n"
            "⬜ - Не выбран\n\n"
        ),
        "en": (
            "📡 <b>Channels</b>\n\n"
            "Choose the channels you want notifications from.\n\n"
            "✅ - Selected\n"
            "⬜ - Not selected\n\n"
        ),
    },
    "channels_yours": {
        "ru": "📝 Вы подписаны на каналы ({count}):\n",
        "en": "📝 Your channels ({count}):\n",
    },
    "channels_none_selected": {
        "ru": (
            "📌 Каналы не выбраны - уведомления будут приходить "
            "от <b>всех каналов</b>.\n\n"
        ),
        "en": (
            "📌 No channels selected, so you get notifications "
            "from <b>all channels</b>.\n\n"
        ),
    },
    "channels_hint": {
        "ru": "Нажмите на канал, чтобы включить/выключить его.",
        "en": "Tap a channel to turn it on or off.",
    },
    "channels_done": {
        "ru": "✅ Вы подписаны на {count} каналов:\n\n",
        "en": "✅ Your channels ({count}):\n\n",
    },
    "channels_done_hint": {
        "ru": "\nВы будете получать уведомления только от выбранных каналов!",
        "en": "\nYou will only get notifications from these channels!",
    },
    "channels_done_all": {
        "ru": (
            "📡 Каналы не выбраны.\n\n"
            "Вы будете получать уведомления от <b>всех каналов</b>."
        ),
        "en": (
            "📡 No channels selected.\n\n"
            "You will get notifications from <b>all channels</b>."
        ),
    },
    # ---- notifications
    "new_ad": {
        "ru": "🔔 <b>Новое объявление</b>\n\n",
        "en": "🔔 <b>New ad</b>\n\n",
    },
    "ad_channel": {"ru": "📡 <b>Канал:</b> ", "en": "📡 <b>Channel:</b> "},
    "translate": {"ru": "🌐 Перевести", "en": "🌐 Translate"},
    "translation": {
        "ru": "🌐 Автоматический перевод:\n\n",
        "en": "🌐 Automatic translation:\n\n",
    },
    "translation_failed": {
        "ru": "Не удалось перевести объявление. Попробуйте позже.",
        "en": "Couldn't translate this ad. Please try again later.",
    },
    "unsubscribe_from": {
        "ru": "🔕 Отписаться от: {name}",
        "en": "🔕 Unsubscribe from: {name}",
    },
    "unsubscribe_from_category": {
        "ru": "🔕 Отписаться от этой категории",
        "en": "🔕 Unsubscribe from this category",
    },
}


def tr(key: str, language: str, **values: object) -> str:
    """Text in the given language. Escape values yourself if it is sent as HTML."""
    return TEXTS[key][language].format(**values)


def category_name(name: str, language: str) -> str:
    """Display name of a category or subcategory."""
    return CATEGORY_NAMES_EN.get(name, name) if language == "en" else name


def text_language(text: str | None) -> str | None:
    """Language of an ad, or None if it has no words to translate."""
    text = LINKS.sub("", text or "")
    cyrillic = len(re.findall(r"[\u0400-\u04FF]", text))
    latin = len(re.findall(r"[a-zA-Z]", text))

    if not cyrillic and not latin:
        return None

    return "ru" if cyrillic / (cyrillic + latin) >= MIN_RUSSIAN_SHARE else "en"


def detect_language(language_code: str | None) -> str:
    """Pick a language for a new user from their Telegram interface language."""
    if not language_code:
        return DEFAULT_LANGUAGE

    primary = language_code.lower().split("-")[0]
    return "ru" if primary in RUSSIAN_SPEAKING else "en"
