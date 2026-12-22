import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pycommontools.configs.logging import setup_logger

from src.infrastructure.mongo import MongoDBRepository
from src.schemas.message import (
    MessageItem,
    MessagePaginationSearchParams,
    Translation,
)
from src.schemas.pagination import PaginatedResponse
from src.services.channels import ChannelService
from src.services.messages import find_feed_page, get_all_replies
from src.services.translations import TranslationLimitReached, get_translation

logger = setup_logger("api.messages")


router = APIRouter()

# The ads and their audience are in Dubai, which has no daylight saving time.
DUBAI_TZ = timezone(timedelta(hours=4))


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=DUBAI_TZ)


async def ensure_channel(name: str) -> None:
    if not await ChannelService().get_channel_by_name(name):
        raise HTTPException(status_code=404, detail=f"Channel '{name}' not found")


@router.get("/items", response_model=PaginatedResponse)
async def get_items(
    params: Annotated[MessagePaginationSearchParams, Query()],
) -> PaginatedResponse:
    repository = MongoDBRepository()

    query: dict = {
        "is_reply": {"$ne": True},
        "classifications": {"$exists": True, "$ne": {}},
    }

    if params.category and params.subcategory:
        query[f"classifications.{params.category}"] = params.subcategory
    elif params.category:
        query[f"classifications.{params.category}"] = {"$exists": True}

    if params.search:
        pattern = {"$regex": re.escape(params.search), "$options": "i"}
        query["$or"] = [{"text": pattern}, {"text_en": pattern}, {"text_ru": pattern}]

    if params.date_from or params.date_to:
        date_query = {}

        if params.date_from:
            date_query["$gte"] = day_start(params.date_from)
        if params.date_to:
            date_query["$lt"] = day_start(params.date_to) + timedelta(days=1)

        query["posted_at"] = date_query

    collection_name = params.channel if params.channel else "all"

    if collection_name == "all":
        channels = [c["name"] for c in await ChannelService().get_all_channels()]
    else:
        await ensure_channel(collection_name)
        channels = [collection_name]

    if channels:
        items, total = await find_feed_page(
            repository.db,
            channels,
            query,
            skip=(params.page - 1) * params.page_size,
            limit=params.page_size,
        )
    else:
        items, total = [], 0

    message_items = [MessageItem(**item) for item in items]

    total_pages = (total + params.page_size - 1) // params.page_size

    return PaginatedResponse(
        items=message_items,
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=total_pages,
    )


@router.get("/{channel}/{message_id}", response_model=MessageItem)
async def get_item_by_id(channel: str, message_id: int) -> MessageItem:
    await ensure_channel(channel)

    repository = MongoDBRepository()

    item = await repository.db[channel].find_one(
        {
            "message_id": message_id,
            "is_reply": {"$ne": True},
            "classifications": {"$exists": True, "$ne": {}},
        }
    )

    if not item:
        raise HTTPException(
            status_code=404,
            detail=f"Item with message_id {message_id} in channel {channel} not found",
        )

    return MessageItem(**item)


@router.post("/{channel}/{message_id}/translation")
async def translate_item(channel: str, message_id: int) -> Translation:
    """Translation of an ad into the other language, made now if there is none yet."""
    await ensure_channel(channel)

    try:
        text = await get_translation(MongoDBRepository().db, channel, message_id)
    except TranslationLimitReached as e:
        logger.warning("The daily limit of on-demand translations is reached")
        raise HTTPException(
            status_code=429, detail="Too many translations today"
        ) from e
    except Exception as e:
        logger.exception(f"Failed to translate {channel}/{message_id}: {e}")
        raise HTTPException(status_code=502, detail="Translation failed") from e

    if text is None:
        raise HTTPException(
            status_code=404,
            detail=f"Item with message_id {message_id} in channel {channel} not found",
        )

    return Translation(text=text)


@router.get("/{channel}/{message_id}/replies")
async def get_message_replies(channel: str, message_id: int) -> list[MessageItem]:
    await ensure_channel(channel)

    repository = MongoDBRepository()

    parent = await repository.db[channel].find_one({"message_id": message_id})

    if not parent:
        raise HTTPException(
            status_code=404,
            detail=f"Message {message_id} not found in channel {channel}",
        )

    replies = await get_all_replies(repository.db[channel], message_id)

    return [MessageItem(**reply) for reply in replies]
