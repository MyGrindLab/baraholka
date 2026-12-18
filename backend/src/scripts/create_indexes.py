import asyncio

from pycommontools.configs.logging import setup_logger

from src.infrastructure.mongo import MongoDBManager, ensure_indexes

logger = setup_logger("create_indexes")


async def create_indexes() -> None:
    mongo_manager = MongoDBManager()
    await mongo_manager.connect()

    try:
        await ensure_indexes(mongo_manager.db)
        logger.info("MongoDB indexes are in place")
    finally:
        await mongo_manager.disconnect()


if __name__ == "__main__":
    asyncio.run(create_indexes())
