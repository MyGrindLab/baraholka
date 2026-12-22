"""Translations of ads, Russian to English and English to Russian.

The monitor asks for one for every new ad. The site and the bot ask when a reader wants
one, which also covers ads that are older or whose translation failed.
"""

import asyncio
import hashlib

from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.i18n import OTHER_LANGUAGE, text_language
from src.services.chatgpt import translate_ad

# Everybody asking for the same text at once shares one paid request.
_in_flight: dict[str, asyncio.Task[str]] = {}


async def translate_text(db: AsyncIOMotorDatabase, text: str) -> str:
    """Translate an ad's text, paying only once for each distinct text.

    The same ad is often posted again, or in several channels. Raises if translating
    fails.
    """
    text = text.strip()
    key = hashlib.sha256(text.encode()).hexdigest()

    saved = await db["translations"].find_one({"_id": key})
    if saved:
        return saved["text"]

    task = _in_flight.get(key)
    if task is None:
        task = asyncio.create_task(_translate_and_save(db, key, text))
        _in_flight[key] = task
        task.add_done_callback(lambda _: _in_flight.pop(key, None))

    # One visitor leaving must not cancel the translation for the others.
    return await asyncio.shield(task)


async def _translate_and_save(db: AsyncIOMotorDatabase, key: str, text: str) -> str:
    translation = await translate_ad(text)
    await db["translations"].update_one(
        {"_id": key}, {"$set": {"text": translation}}, upsert=True
    )
    return translation


async def get_translation(
    db: AsyncIOMotorDatabase, channel: str, message_id: int
) -> str | None:
    """Return a saved ad's translation, making it if there is none yet.

    None if there is no such ad in the feed, or it has no words. Raises if
    translating fails.
    """
    ad = await db[channel].find_one(
        {
            "message_id": message_id,
            "is_reply": {"$ne": True},
            "classifications": {"$exists": True, "$ne": {}},
        }
    )
    if ad is None:
        return None

    text = ad.get("text") or ""
    language = text_language(text)
    if language is None:
        return None

    field = f"text_{OTHER_LANGUAGE[language]}"
    if ad.get(field):
        return ad[field]

    translation = await translate_text(db, text)
    await db[channel].update_one(
        {"message_id": message_id}, {"$set": {field: translation}}
    )
    return translation
