import unittest

from content_generation import (
    PLATFORM_LIMITS,
    ContentGenerationError,
    ContentGenerator,
    Listing,
    generate_content,
)


LISTING = {
    "address": "123 Main Street",
    "city": "Austin",
    "state": "TX",
    "price": 725000,
    "beds": 4,
    "baths": 3.5,
    "property_type": "Single Family",
    "features": ["chef's kitchen", "pool", "solar panels"],
    "listing_url": "https://example.com/123-main",
    "agent_name": "Alex Morgan",
}


class ContentGeneratorTests(unittest.TestCase):
    def test_generates_platform_specific_content(self):
        content = ContentGenerator().generate(LISTING, "instagram")

        self.assertEqual(content.platform, "instagram")
        self.assertIn("123 Main Street", content.text)
        self.assertIn("$725,000", content.text)
        self.assertIn("#Austin", content.text)
        self.assertEqual(content.character_count, len(content.text))

    def test_x_content_respects_character_limit(self):
        listing = dict(LISTING, description="Spacious and updated. " * 100)
        listing.pop("features")

        content = ContentGenerator().generate(listing, "twitter")

        self.assertEqual(content.platform, "x")
        self.assertLessEqual(len(content.text), PLATFORM_LIMITS["x"])

    def test_rejects_missing_address(self):
        with self.assertRaises(ContentGenerationError):
            Listing.from_mapping({"price": 500000})

    def test_generate_content_convenience_api_returns_text(self):
        text = generate_content(LISTING, "linkedin", tone="luxury")

        self.assertIsInstance(text, str)
        self.assertIn("Populate", text)


if __name__ == "__main__":
    unittest.main()
