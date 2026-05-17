import re

import httpx

BASE_URL = "https://www.themealdb.com/api/json/v1/1"


def _normalize_meal(meal: dict) -> dict:
    ingredients = []
    for i in range(1, 21):
        name = meal.get(f"strIngredient{i}", "").strip()
        measure = meal.get(f"strMeasure{i}", "").strip()
        if name:
            ingredients.append({"name": name, "measure": measure})
    return {
        "id": meal["idMeal"],
        "title": meal["strMeal"],
        "category": meal.get("strCategory", ""),
        "instructions": meal.get("strInstructions", ""),
        "ingredients": ingredients,
        "thumbnail": meal.get("strMealThumb", ""),
    }


def _split_steps(instructions: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", instructions.strip())
    return [s.strip() for s in parts if s.strip()]


async def search_meals(name: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/search.php", params={"s": name})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [
        {"id": m["idMeal"], "title": m["strMeal"], "description": m.get("strCategory", "")}
        for m in meals
    ]


async def lookup_meal(meal_id: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/lookup.php", params={"i": meal_id})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    if not meals:
        raise ValueError(f"Meal {meal_id!r} not found")
    meal = _normalize_meal(meals[0])
    meal["steps"] = _split_steps(meal.pop("instructions"))
    return meal


async def filter_by_ingredient(ingredient: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/filter.php", params={"i": ingredient})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [{"id": m["idMeal"], "title": m["strMeal"], "description": ""} for m in meals]


async def filter_by_category(category: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/filter.php", params={"c": category})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [{"id": m["idMeal"], "title": m["strMeal"], "description": ""} for m in meals]
