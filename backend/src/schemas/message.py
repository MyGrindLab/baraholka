from datetime import date, datetime

from pydantic import BaseModel, Field, computed_field

from src.core.i18n import text_language
from src.schemas.pagination import PaginationParams


class MessageItem(BaseModel):
    message_id: int
    grouped_id: int | None = None
    posted_at: datetime
    channel_name: str
    text: str | None = None
    tg_link: str
    classifications: dict[str, list[str]] = {}
    created_at: datetime
    reply_to_msg_id: int | None = None
    is_has_replies: bool = False
    is_reply: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def text_language(self) -> str | None:
        """ "ru", "en", or null if there are no words to translate."""
        return text_language(self.text)


class Translation(BaseModel):
    text: str


class MessagePaginationSearchParams(PaginationParams):
    channel: str = Field(default="baraholka_dubai", max_length=100)
    search: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    subcategory: str | None = Field(default=None, max_length=100)
    # Whole days in Dubai time, both inclusive.
    date_from: date | None = None
    date_to: date | None = None
