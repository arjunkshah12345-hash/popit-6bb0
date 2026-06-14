"""Generate and publish Populate listing posts."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from typing import Any, Callable, Mapping, Protocol, Sequence
from urllib import error, request
from uuid import uuid4

from content_generation import (
    PRODUCT_NAME,
    TAGLINE,
    ContentGenerator,
    GeneratedContent,
    Listing,
    normalize_platform,
)


class SocialMediaPostingError(RuntimeError):
    """Raised when a social post cannot be published."""


@dataclass(frozen=True)
class PostResult:
    platform: str
    post_id: str
    status: str
    text: str
    published_at: str
    provider_response: Mapping[str, Any] | None = None


class PostingClient(Protocol):
    def publish(self, platform: str, text: str) -> Mapping[str, Any]:
        """Publish text and return provider response data."""


class DryRunClient:
    """Record a successful local post without making a network request."""

    def publish(self, platform: str, text: str) -> Mapping[str, Any]:
        return {
            "id": f"dry-run-{uuid4().hex[:12]}",
            "status": "dry_run",
            "platform": platform,
        }


class WebhookPostingClient:
    """Publish normalized post data to a configured automation webhook."""

    def __init__(
        self,
        url: str,
        *,
        token: str | None = None,
        timeout: float = 15,
    ) -> None:
        if not url.strip():
            raise SocialMediaPostingError("A webhook URL is required.")
        self.url = url
        self.token = token
        self.timeout = timeout

    def publish(self, platform: str, text: str) -> Mapping[str, Any]:
        payload = json.dumps({"platform": platform, "text": text}).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "Populate/0.1"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        outbound = request.Request(
            self.url, data=payload, headers=headers, method="POST"
        )
        try:
            with request.urlopen(outbound, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8")
                if not raw_body:
                    return {"status": "published", "http_status": response.status}
                parsed = json.loads(raw_body)
                if not isinstance(parsed, Mapping):
                    return {
                        "status": "published",
                        "http_status": response.status,
                        "response": parsed,
                    }
                return parsed
        except (error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise SocialMediaPostingError(
                f"Failed to publish to {platform}: {exc}"
            ) from exc


class SocialMediaPoster:
    """Coordinate content generation and provider publishing."""

    def __init__(
        self,
        client: PostingClient | None = None,
        generator: ContentGenerator | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.client = client or DryRunClient()
        self.generator = generator or ContentGenerator()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def post(self, content: GeneratedContent | str, platform: str | None = None) -> PostResult:
        if isinstance(content, GeneratedContent):
            canonical_platform = content.platform
            text = content.text
        else:
            if platform is None:
                raise SocialMediaPostingError(
                    "A platform is required when posting plain text."
                )
            canonical_platform = normalize_platform(platform)
            text = content.strip()

        if not text:
            raise SocialMediaPostingError("Post text cannot be empty.")

        try:
            provider_response = self.client.publish(canonical_platform, text)
        except SocialMediaPostingError:
            raise
        except Exception as exc:
            raise SocialMediaPostingError(
                f"Failed to publish to {canonical_platform}: {exc}"
            ) from exc

        post_id = str(
            provider_response.get("id")
            or provider_response.get("post_id")
            or uuid4().hex
        )
        status = str(provider_response.get("status") or "published")
        return PostResult(
            platform=canonical_platform,
            post_id=post_id,
            status=status,
            text=text,
            published_at=self.clock().isoformat(),
            provider_response=provider_response,
        )

    def create_and_post(
        self,
        listing: Listing | Mapping[str, Any],
        platform: str,
        **generation_options: Any,
    ) -> PostResult:
        content = self.generator.generate(listing, platform, **generation_options)
        return self.post(content)

    def create_and_post_many(
        self,
        listing: Listing | Mapping[str, Any],
        platforms: Sequence[str],
        **generation_options: Any,
    ) -> dict[str, PostResult]:
        results = {}
        for platform in platforms:
            canonical_platform = normalize_platform(platform)
            results[canonical_platform] = self.create_and_post(
                listing, canonical_platform, **generation_options
            )
        return results


def post_to_social_media(
    listing_data: Listing | Mapping[str, Any],
    platform: str,
    *,
    client: PostingClient | None = None,
    **generation_options: Any,
) -> PostResult:
    """Convenience API that generates and posts listing content."""
    return SocialMediaPoster(client=client).create_and_post(
        listing_data, platform, **generation_options
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="populate",
        description=f"{PRODUCT_NAME} — {TAGLINE}. Generate and publish listing posts.",
    )
    parser.add_argument("--listing", required=True, help="Path to a listing JSON file.")
    parser.add_argument(
        "--platform",
        action="append",
        required=True,
        help="Target platform. Repeat for multiple platforms.",
    )
    parser.add_argument(
        "--tone",
        choices=("professional", "friendly", "luxury"),
        default="professional",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Send to POPULATE_WEBHOOK_URL. The default is a safe dry run.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        with open(args.listing, encoding="utf-8") as listing_file:
            listing_data = json.load(listing_file)
        if not isinstance(listing_data, Mapping):
            raise SocialMediaPostingError("Listing JSON must contain an object.")

        if args.publish:
            webhook_url = os.environ.get("POPULATE_WEBHOOK_URL", "")
            if not webhook_url:
                raise SocialMediaPostingError(
                    "POPULATE_WEBHOOK_URL is required with --publish."
                )
            client: PostingClient = WebhookPostingClient(
                webhook_url, token=os.environ.get("POPULATE_WEBHOOK_TOKEN")
            )
        else:
            client = DryRunClient()

        results = SocialMediaPoster(client=client).create_and_post_many(
            listing_data, args.platform, tone=args.tone
        )
        print(json.dumps({key: asdict(value) for key, value in results.items()}, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, ValueError, SocialMediaPostingError) as exc:
        print(f"{PRODUCT_NAME}: {exc}", file=__import__("sys").stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
