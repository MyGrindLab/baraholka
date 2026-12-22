from fastapi import APIRouter

from src.core.categories import CATEGORIES, CATEGORY_NAMES_EN

router = APIRouter()


@router.get("/categories")
async def get_categories() -> dict[str, list[str]]:
    """Get all available categories with their subcategories."""
    return CATEGORIES


@router.get("/category-names")
async def get_category_names() -> dict[str, str]:
    """English display names, keyed by the name used in /categories and filters."""
    return CATEGORY_NAMES_EN
