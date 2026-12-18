from motor.motor_asyncio import AsyncIOMotorCollection, AsyncIOMotorDatabase


async def find_feed_page(
    db: AsyncIOMotorDatabase, channels: list[str], query: dict, skip: int, limit: int
) -> tuple[list[dict], int]:
    """Return one page of the feed, newest first, and the total number of matches.

    Takes three queries however many items or channels there are.
    """
    first, *rest = channels

    # posted_at alone isn't unique: without a tiebreaker, ads posted in the same
    # second could repeat or go missing between pages.
    newest_first = {"posted_at": -1, "message_id": -1}

    # Each channel walks its own posted_at index and stops after skip + limit
    # documents, so only those are merged and sorted.
    newest: list[dict] = [
        {"$match": query},
        {"$sort": newest_first},
        {"$limit": skip + limit},
    ]
    page_pipeline = [
        *newest,
        {"$addFields": {"_channel": first}},
        *(
            {
                "$unionWith": {
                    "coll": name,
                    "pipeline": [*newest, {"$addFields": {"_channel": name}}],
                }
            }
            for name in rest
        ),
        {"$sort": {**newest_first, "_channel": 1}},
        {"$skip": skip},
        {"$limit": limit},
    ]
    items = await db[first].aggregate(page_pipeline).to_list(length=limit)

    count: list[dict] = [{"$match": query}, {"$count": "count"}]
    count_pipeline = [
        *count,
        *({"$unionWith": {"coll": name, "pipeline": count}} for name in rest),
        {"$group": {"_id": None, "total": {"$sum": "$count"}}},
    ]
    counted = await db[first].aggregate(count_pipeline).to_list(length=1)
    total = counted[0]["total"] if counted else 0

    await _set_has_replies(db, items)

    return items, total


async def _set_has_replies(db: AsyncIOMotorDatabase, items: list[dict]) -> None:
    """Set `is_has_replies` on every item with a single query."""
    ids_by_channel: dict[str, list[int]] = {}

    for item in items:
        ids_by_channel.setdefault(item["_channel"], []).append(item["message_id"])

    if not ids_by_channel:
        return

    def parents(channel: str) -> list[dict]:
        match = {"reply_to_msg_id": {"$in": ids_by_channel[channel]}, "is_reply": True}
        return [
            {"$match": match},
            {"$group": {"_id": "$reply_to_msg_id"}},
            {"$addFields": {"channel": channel}},
        ]

    first, *rest = ids_by_channel
    pipeline = [
        *parents(first),
        *({"$unionWith": {"coll": name, "pipeline": parents(name)}} for name in rest),
    ]
    found = await db[first].aggregate(pipeline).to_list(length=None)
    with_replies = {(doc["channel"], doc["_id"]) for doc in found}

    for item in items:
        item["is_has_replies"] = (item["_channel"], item["message_id"]) in with_replies


async def get_all_replies(
    collection: AsyncIOMotorCollection, message_id: int
) -> list[dict]:
    """Return direct and nested replies to a message, oldest first."""
    pipeline: list[dict] = [
        {"$match": {"message_id": message_id}},
        {"$limit": 1},
        {
            "$graphLookup": {
                "from": collection.name,
                "startWith": "$message_id",
                "connectFromField": "message_id",
                "connectToField": "reply_to_msg_id",
                "as": "replies",
                "restrictSearchWithMatch": {"is_reply": True},
            }
        },
    ]
    result = await collection.aggregate(pipeline).to_list(length=1)
    replies = result[0]["replies"] if result else []

    return sorted(replies, key=lambda reply: (reply["posted_at"], reply["message_id"]))
