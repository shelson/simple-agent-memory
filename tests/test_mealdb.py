import pytest
from kitchen_agent.mealdb import _normalize_meal, _split_steps


def test_normalize_meal_extracts_ingredients():
    meal = {
        "idMeal": "52772",
        "strMeal": "Spaghetti Carbonara",
        "strCategory": "Pasta",
        "strInstructions": "Boil water. Cook pasta.",
        "strMealThumb": "https://example.com/img.jpg",
        "strIngredient1": "spaghetti",
        "strMeasure1": "200g",
        "strIngredient2": "eggs",
        "strMeasure2": "2",
        "strIngredient3": "",
        "strMeasure3": "",
    }
    result = _normalize_meal(meal)
    assert result["id"] == "52772"
    assert result["title"] == "Spaghetti Carbonara"
    assert result["ingredients"] == [
        {"name": "spaghetti", "measure": "200g"},
        {"name": "eggs", "measure": "2"},
    ]


def test_normalize_meal_skips_whitespace_only_ingredients():
    meal = {
        "idMeal": "1",
        "strMeal": "Test",
        "strCategory": "",
        "strInstructions": "",
        "strMealThumb": "",
        "strIngredient1": "  ",
        "strMeasure1": "100g",
        "strIngredient2": "salt",
        "strMeasure2": "pinch",
    }
    result = _normalize_meal(meal)
    assert result["ingredients"] == [{"name": "salt", "measure": "pinch"}]


def test_split_steps_splits_on_sentence_boundaries():
    text = "Boil salted water. Add pasta and cook for 10 minutes. Drain and serve."
    steps = _split_steps(text)
    assert steps == [
        "Boil salted water.",
        "Add pasta and cook for 10 minutes.",
        "Drain and serve.",
    ]


def test_split_steps_ignores_empty_strings():
    steps = _split_steps("  ")
    assert steps == []


def test_split_steps_handles_newline_separated_instructions():
    text = "Step one.\nStep two.\nStep three."
    steps = _split_steps(text)
    assert len(steps) == 3
    assert steps[0] == "Step one."
