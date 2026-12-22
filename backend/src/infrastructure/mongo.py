from datetime import UTC, datetime, timedelta

from motor.motor_asyncio import (
    AsyncIOMotorClient,
    AsyncIOMotorCollection,
    AsyncIOMotorDatabase,
)
from pycommontools.configs.logging import setup_logger
from pycommontools.resources.singleton import Singleton
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from src.core.i18n import DEFAULT_LANGUAGE
from src.core.settings import settings

logger = setup_logger("mongo")


def normalize_keyword(keyword: str) -> str:
    """
    Normalize keyword by removing common Russian endings for better matching.
    Keeps only the stem of the word.
    """
    keyword = keyword.lower().strip()

    suffixes = [
        "ами",
        "ями",
        "ах",
        "ях",
        "ом",
        "ем",
        "ам",
        "ям",
        "ов",
        "ев",
        "ой",
        "ей",
        "ий",
        "ый",
        "ая",
        "яя",
        "ое",
        "ее",
        "ие",
        "ые",
        "ого",
        "его",
        "ому",
        "ему",
        "ым",
        "им",
        "ом",
        "ем",
        "у",
        "ю",
        "а",
        "я",
        "ы",
        "и",
        "е",
        "о",
    ]

    suffixes.sort(key=len, reverse=True)

    for suffix in suffixes:
        if len(keyword) > 4 and keyword.endswith(suffix):
            stem = keyword[: -len(suffix)]
            if len(stem) >= 3:
                return stem

    return keyword


class MongoDBManager(metaclass=Singleton):
    def __init__(self) -> None:
        self._client: AsyncIOMotorClient | None = None
        self._db: AsyncIOMotorDatabase | None = None

    async def connect(self) -> None:
        self._client = AsyncIOMotorClient(settings.mongo_url)
        self._db = self._client[settings.mongo_db_name]

    @property
    def db(self) -> AsyncIOMotorDatabase:
        if self._db is None:
            raise RuntimeError("Database not initialized")

        return self._db

    async def disconnect(self) -> None:
        if self._client:
            self._client.close()


async def _ensure_unique_index(collection: AsyncIOMotorCollection, key: str) -> None:
    """Create a unique index, or a plain one if the data already has duplicates."""
    try:
        await collection.create_index([(key, ASCENDING)], unique=True)
    except DuplicateKeyError as e:
        logger.error(
            f"No unique index on {collection.name}.{key}, using a plain one; "
            f"remove the duplicates and restart to enforce uniqueness: {e}"
        )
        # Named differently so the unique index can still be built later.
        await collection.create_index([(key, ASCENDING)], name=f"{key}_non_unique")


async def ensure_channel_indexes(collection: AsyncIOMotorCollection) -> None:
    await _ensure_unique_index(collection, "message_id")
    await collection.create_index(
        [("posted_at", DESCENDING), ("message_id", DESCENDING)]
    )
    await collection.create_index([("reply_to_msg_id", ASCENDING)])
    await collection.create_index([("grouped_id", ASCENDING)])


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """Create every index the app relies on. Safe to run on each startup."""
    await _ensure_unique_index(db["users"], "user_id")
    await db["users"].create_index([("keywords", ASCENDING)])

    async for channel in db["channels"].find({}):
        await ensure_channel_indexes(db[channel["name"]])


def get_mongo_db() -> AsyncIOMotorDatabase:
    mongo_manager = MongoDBManager()

    return mongo_manager.db


class MongoDBRepository:
    def __init__(self, db: AsyncIOMotorDatabase | None = None) -> None:
        if db is None:
            db = get_mongo_db()

        self.db: AsyncIOMotorDatabase = db
        self.client = self.db.client if self.db is not None else None

    async def get_last_message_id(self, channel: str) -> int | None:
        result = await self.db[channel].find_one(sort=[("message_id", -1)])

        if result and "message_id" in result:
            return result["message_id"]

        return None

    async def get_last_datetime(self, channel: str) -> datetime:
        result = await self.db[channel].find_one(sort=[("posted_at", -1)])

        if result and "posted_at" in result:
            return result["posted_at"]

        return datetime.now(UTC) - timedelta(days=7)

    async def save_messages(self, channel: str, items: list[dict]) -> int:
        out_ = 0

        for item in items:
            item["created_at"] = datetime.now(UTC)

            await self.db[channel].update_one(
                {"message_id": item["message_id"]}, {"$set": item}, upsert=True
            )

            out_ += 1

        return out_

    async def ensure_user(
        self, user_id: int, username: str, language: str = DEFAULT_LANGUAGE
    ) -> dict:
        """Create or refresh a user. `language` only applies to a new one."""
        result = await self.db.users.find_one_and_update(
            {"user_id": user_id},
            {
                "$set": {
                    "username": username,
                    "last_active": datetime.now(UTC),
                },
                "$setOnInsert": {
                    "user_id": user_id,
                    "subscriptions": {},
                    "keywords": [],
                    "channels": [],
                    "language": language,
                    "created_at": datetime.now(UTC),
                },
                # /start means the user is talking to the bot again: un-block.
                "$unset": {"blocked_at": "", "blocked_reason": ""},
            },
            upsert=True,
            return_document=True,
        )
        return result

    async def mark_user_blocked(self, user_id: int, reason: str) -> None:
        """Flag a user as having blocked the bot so notifications skip them."""
        await self.db.users.update_one(
            {"user_id": user_id},
            {"$set": {"blocked_at": datetime.now(UTC), "blocked_reason": reason}},
        )

    async def clear_user_blocked(self, user_id: int) -> None:
        """Remove the blocked flag; a no-op for users that aren't blocked."""
        await self.db.users.update_one(
            {"user_id": user_id, "blocked_at": {"$ne": None}},
            {"$unset": {"blocked_at": "", "blocked_reason": ""}},
        )

    async def get_user_language(self, user_id: int) -> str | None:
        """Language of a user, or None if the user is unknown."""
        user = await self.db.users.find_one({"user_id": user_id})
        return user.get("language", DEFAULT_LANGUAGE) if user else None

    async def set_user_language(self, user_id: int, language: str) -> None:
        await self.db.users.update_one(
            {"user_id": user_id}, {"$set": {"language": language}}
        )

    async def get_user_subscriptions(self, user_id: int) -> dict:
        result = await self.db.users.find_one({"user_id": user_id})
        if result is None:
            return {"subscriptions": {}}
        return result

    async def toggle_subcategory_subscription(
        self, user_id: int, category: str, subcategory: str
    ):
        user = await self.get_user_subscriptions(user_id)
        subscriptions = user.get("subscriptions", {})

        category_subs = subscriptions.get(category, [])

        if subcategory in category_subs:
            await self.db.users.update_one(
                {"user_id": user_id},
                {"$pull": {f"subscriptions.{category}": subcategory}},
            )
            user = await self.get_user_subscriptions(user_id)
            if not user.get("subscriptions", {}).get(category):
                await self.db.users.update_one(
                    {"user_id": user_id}, {"$unset": {f"subscriptions.{category}": ""}}
                )
        else:
            await self.db.users.update_one(
                {"user_id": user_id},
                {"$addToSet": {f"subscriptions.{category}": subcategory}},
            )

    async def subscribe_to_subcategories(
        self, user_id: int, category: str, subcategories: list[str]
    ) -> None:
        """Subscribe to several subcategories, keeping those already subscribed to."""
        await self.db.users.update_one(
            {"user_id": user_id},
            {"$addToSet": {f"subscriptions.{category}": {"$each": subcategories}}},
        )

    async def remove_subcategory_subscription(
        self, user_id: int, category: str, subcategory: str
    ):
        await self.db.users.update_one(
            {"user_id": user_id},
            {"$pull": {f"subscriptions.{category}": subcategory}},
        )
        user = await self.get_user_subscriptions(user_id)
        if not user.get("subscriptions", {}).get(category):
            await self.db.users.update_one(
                {"user_id": user_id}, {"$unset": {f"subscriptions.{category}": ""}}
            )

    @staticmethod
    def _channel_filter(channel_name: str) -> dict:
        """Match users who selected this channel, or who selected none (= all)."""
        if not channel_name:
            return {}

        return {
            "$or": [
                {"channels": {"$size": 0}},
                {"channels": {"$exists": False}},
                {"channels": channel_name},
            ]
        }

    async def get_subscribers_for_item(
        self, category: str, subcategory: str, channel_name: str = ""
    ) -> list[dict]:
        # `"blocked_at": None` matches both a missing field and an explicit null.
        query: dict = {
            f"subscriptions.{category}": subcategory,
            "blocked_at": None,
            **self._channel_filter(channel_name),
        }

        cursor = self.db.users.find(query)
        subscribers = await cursor.to_list(length=None)
        return subscribers

    async def add_keyword(self, user_id: int, keyword: str) -> None:
        """Add a keyword to user's keyword subscriptions."""
        # Normalize keyword to lowercase for case-insensitive matching
        keyword = keyword.lower().strip()
        await self.db.users.update_one(
            {"user_id": user_id}, {"$addToSet": {"keywords": keyword}}
        )

    async def remove_keyword(self, user_id: int, keyword: str) -> None:
        """Remove a keyword from user's keyword subscriptions."""
        keyword = keyword.lower().strip()
        await self.db.users.update_one(
            {"user_id": user_id}, {"$pull": {"keywords": keyword}}
        )

    async def get_user_keywords(self, user_id: int) -> list[str]:
        """Get all keywords for a user."""
        user = await self.db.users.find_one({"user_id": user_id})
        if user:
            return user.get("keywords", [])
        return []

    async def get_subscribers_by_keyword(self, keyword: str) -> list[dict]:
        """Get all users subscribed to a specific keyword."""
        # Case-insensitive search
        keyword = keyword.lower().strip()
        cursor = self.db.users.find({"keywords": keyword})
        subscribers = await cursor.to_list(length=None)
        return subscribers

    async def get_all_keyword_subscribers(self, channel_name: str = "") -> list[dict]:
        """Get users with at least one keyword who follow the given channel."""
        cursor = self.db.users.find(
            {
                "keywords": {"$exists": True, "$ne": []},
                "blocked_at": None,
                **self._channel_filter(channel_name),
            }
        )
        subscribers = await cursor.to_list(length=None)
        return subscribers

    async def toggle_channel(self, user_id: int, channel_name: str) -> None:
        """Toggle channel subscription for a user."""
        user = await self.db.users.find_one({"user_id": user_id})
        if not user:
            return

        channels = user.get("channels", [])

        if channel_name in channels:
            await self.db.users.update_one(
                {"user_id": user_id}, {"$pull": {"channels": channel_name}}
            )
        else:
            await self.db.users.update_one(
                {"user_id": user_id}, {"$addToSet": {"channels": channel_name}}
            )

    async def get_user_channels(self, user_id: int) -> list[str]:
        """Get all channels for a user."""
        user = await self.db.users.find_one({"user_id": user_id})
        if user:
            return user.get("channels", [])
        return []

    async def set_all_channels(self, user_id: int, channels: list[str]) -> None:
        """Set all channels for a user."""
        await self.db.users.update_one(
            {"user_id": user_id}, {"$set": {"channels": channels}}
        )

    async def clear_all_channels(self, user_id: int) -> None:
        """Clear all channel subscriptions for a user."""
        await self.db.users.update_one({"user_id": user_id}, {"$set": {"channels": []}})
