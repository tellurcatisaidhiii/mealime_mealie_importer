import json
import unittest

from mealime_to_mealie import (
    build_ingredients,
    extract_next_data,
    parse_catalog_links,
    to_schema_recipe,
    variant_id_from_url,
)


class MealimeToMealieTests(unittest.TestCase):
    def test_extracts_next_data(self):
        payload = {"props": {"pageProps": {"hello": "world"}}}
        html = f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script></html>'
        self.assertEqual(extract_next_data(html), payload)

    def test_extracts_exact_recipe_urls_and_page_count(self):
        html = """
            <a href="/recipes/real-meal-slug/123">Meal</a>
            <a href="/recipes/real-meal-slug/123">Duplicate</a>
            <a href="/recipes">Not a meal</a>
            <a href="/recipes?page=68">Last</a>
        """
        urls, max_page = parse_catalog_links(html)
        self.assertEqual(urls, ["https://www.mealime.com/recipes/real-meal-slug/123"])
        self.assertEqual(max_page, 68)
        self.assertEqual(variant_id_from_url(urls[0]), 123)

    def test_step_ingredients_fill_missing_line_items(self):
        recipe = {
            "instructions": [
                {"secondary_message": "2 tsp salt\n1 tbsp oil"},
                {"secondary_message": "1 tbsp oil"},
            ],
            "line_items": [
                {"ingredient_name": "salt", "quantity": ""},
                {"ingredient_name": "carrots", "quantity": "3"},
            ],
        }
        self.assertEqual(build_ingredients(recipe), ["2 tsp salt", "1 tbsp oil", "3 carrots"])

    def test_maps_detail_payload_to_schema_org(self):
        page_data = {
            "props": {
                "pageProps": {
                    "canonicalVariantUrl": "https://www.mealime.com/recipes/a/1",
                    "schemaMetadata": {"category": "Dinner", "cuisine": "Italian"},
                    "publishedRecipe": {
                        "name": "A Recipe",
                        "serving_count": 4,
                        "cooking_minutes": 30,
                        "presentation_image_url": "https://example.test/image.jpg",
                        "instructions": [{"primary_message": "Cook it.", "secondary_message": "2 eggs"}],
                        "line_items": [{"ingredient_name": "eggs", "quantity": "2"}],
                        "cookwares": [{"name": "skillet"}],
                        "nutrition": {"energy": 123, "protein": 4.5},
                    },
                }
            }
        }
        result = to_schema_recipe(page_data, "https://fallback.test")
        self.assertEqual(result["@type"], "Recipe")
        self.assertEqual(result["recipeIngredient"], ["2 eggs"])
        self.assertEqual(result["recipeInstructions"][0]["text"], "Cook it.")
        self.assertEqual(result["totalTime"], "PT30M")
        self.assertEqual(result["nutrition"]["calories"], "123 kcal")


if __name__ == "__main__":
    unittest.main()
