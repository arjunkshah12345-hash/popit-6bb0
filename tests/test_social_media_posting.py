from datetime import datetime, timezone
import unittest

from social_media_posting import (
    SocialMediaPoster,
    SocialMediaPostingError,
    post_to_social_media,
)


LISTING = {
    "address": "123 Main Street",
    "city": "Austin",
    "state": "TX",
    "price": 725000,
    "bedrooms": 4,
    "bathrooms": 3,
}


class RecordingClient:
    def __init__(self):
        self.calls = []

    def publish(self, platform, text):
        self.calls.append((platform, text))
        return {"id": "provider-123", "status": "published"}


class SocialMediaPosterTests(unittest.TestCase):
    def test_create_and_post_integrates_generation_with_client(self):
        client = RecordingClient()
        clock = lambda: datetime(2026, 6, 14, tzinfo=timezone.utc)
        poster = SocialMediaPoster(client=client, clock=clock)

        result = poster.create_and_post(LISTING, "facebook")

        self.assertEqual(result.post_id, "provider-123")
        self.assertEqual(result.status, "published")
        self.assertEqual(result.published_at, "2026-06-14T00:00:00+00:00")
        self.assertEqual(client.calls[0][0], "facebook")
        self.assertIn("123 Main Street", client.calls[0][1])

    def test_convenience_api_defaults_to_dry_run(self):
        result = post_to_social_media(LISTING, "instagram")

        self.assertEqual(result.status, "dry_run")
        self.assertTrue(result.post_id.startswith("dry-run-"))

    def test_plain_text_requires_platform(self):
        with self.assertRaises(SocialMediaPostingError):
            SocialMediaPoster().post("hello")


if __name__ == "__main__":
    unittest.main()
