"""Platform-aware social content generation for Populate."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Iterable, Mapping


PRODUCT_NAME = "Populate"
TAGLINE = "Automate your listings"

PLATFORM_LIMITS = {
    "facebook": 63_206,
    "instagram": 2_200,
    "linkedin": 3_000,
    "x": 280,
}

PLATFORM_HASHTAG_LIMITS = {
    "facebook": 3,
    "instagram": 12,
    "linkedin": 5,
    "x": 3,
}

SUPPORTED_TONES = {"professional", "friendly", "luxury"}


class ContentGenerationError(ValueError):
    """Raised when listing data cannot produce usable social content."""


def normalize_platform(platform: str) -> str:
    """Return a canonical platform name."""
    normalized = platform.strip().lower()
    aliases = {"twitter": "x", "ig": "instagram", "fb": "facebook"}
    normalized = aliases.get(normalized, normalized)
    if normalized not in PLATFORM_LIMITS:
        supported = ", ".join(sorted(PLATFORM_LIMITS))
        raise ContentGenerationError(
            f"Unsupported platform {platform!r}. Choose one of: {supported}."
        )
    return normalized


@dataclass(frozen=True)
class Listing:
    """The minimum useful listing data for social content generation."""

    address: str
    price: int | float | Decimal | str | None = None
    bedrooms: int | None = None
    bathrooms: int | float | Decimal | None = None
    property_type: str = "home"
    description: str = ""
    features: tuple[str, ...] = field(default_factory=tuple)
    city: str = ""
    state: str = ""
    listing_url: str = ""
    agent_name: str = ""
    brokerage: str = ""
    status: str = "for sale"

    def __post_init__(self) -> None:
        if not self.address or not self.address.strip():
            raise ContentGenerationError("A listing address is required.")
        if self.bedrooms is not None and self.bedrooms < 0:
            raise ContentGenerationError("Bedrooms cannot be negative.")
        if self.bathrooms is not None and Decimal(str(self.bathrooms)) < 0:
            raise ContentGenerationError("Bathrooms cannot be negative.")

        clean_features = tuple(
            str(feature).strip() for feature in self.features if str(feature).strip()
        )
        object.__setattr__(self, "features", clean_features)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "Listing":
        """Build a listing from common MLS-style dictionary fields."""
        address = data.get("address") or data.get("street_address")
        if not address:
            raise ContentGenerationError("A listing address is required.")

        features = data.get("features") or data.get("highlights") or ()
        if isinstance(features, str):
            features = tuple(part.strip() for part in features.split(","))

        return cls(
            address=str(address),
            price=data.get("price") or data.get("list_price"),
            bedrooms=_optional_int(data.get("bedrooms", data.get("beds"))),
            bathrooms=_optional_number(data.get("bathrooms", data.get("baths"))),
            property_type=str(data.get("property_type") or "home"),
            description=str(data.get("description") or ""),
            features=tuple(features),
            city=str(data.get("city") or ""),
            state=str(data.get("state") or ""),
            listing_url=str(data.get("listing_url") or data.get("url") or ""),
            agent_name=str(data.get("agent_name") or ""),
            brokerage=str(data.get("brokerage") or ""),
            status=str(data.get("status") or "for sale"),
        )

    @property
    def location(self) -> str:
        locality = ", ".join(part for part in (self.city, self.state) if part)
        return locality or self.address

    @property
    def formatted_price(self) -> str:
        if self.price in (None, ""):
            return ""
        try:
            amount = Decimal(str(self.price).replace("$", "").replace(",", ""))
        except InvalidOperation as exc:
            raise ContentGenerationError(f"Invalid listing price: {self.price!r}.") from exc
        if amount < 0:
            raise ContentGenerationError("Price cannot be negative.")
        return f"${amount:,.0f}"

    @property
    def facts(self) -> str:
        parts = []
        if self.bedrooms is not None:
            parts.append(f"{self.bedrooms} bed")
        if self.bathrooms is not None:
            baths = f"{Decimal(str(self.bathrooms)):g}"
            parts.append(f"{baths} bath")
        if self.formatted_price:
            parts.append(self.formatted_price)
        return " | ".join(parts)


@dataclass(frozen=True)
class GeneratedContent:
    """Generated post text and useful posting metadata."""

    platform: str
    text: str
    hashtags: tuple[str, ...]
    character_count: int

    def __str__(self) -> str:
        return self.text


class ContentGenerator:
    """Generate deterministic, editable listing posts without an AI dependency."""

    _OPENERS = {
        "professional": {
            "default": "Now available",
            "new": "New to market",
            "open": "Open house",
            "sold": "Just sold",
        },
        "friendly": {
            "default": "Meet your next home",
            "new": "Fresh on the market",
            "open": "Come take a look",
            "sold": "This home has new owners",
        },
        "luxury": {
            "default": "An exceptional residence",
            "new": "Introducing an exceptional residence",
            "open": "A private invitation",
            "sold": "Represented and sold",
        },
    }

    def __init__(self, brand_name: str = PRODUCT_NAME, tagline: str = TAGLINE) -> None:
        self.brand_name = brand_name.strip() or PRODUCT_NAME
        self.tagline = tagline.strip() or TAGLINE

    def generate(
        self,
        listing: Listing | Mapping[str, Any],
        platform: str,
        *,
        tone: str = "professional",
        call_to_action: str | None = None,
        extra_hashtags: Iterable[str] = (),
    ) -> GeneratedContent:
        """Generate a ready-to-post caption for one platform."""
        canonical_platform = normalize_platform(platform)
        normalized_tone = tone.strip().lower()
        if normalized_tone not in SUPPORTED_TONES:
            choices = ", ".join(sorted(SUPPORTED_TONES))
            raise ContentGenerationError(
                f"Unsupported tone {tone!r}. Choose one of: {choices}."
            )

        normalized_listing = (
            listing if isinstance(listing, Listing) else Listing.from_mapping(listing)
        )
        body = self._build_body(
            normalized_listing,
            canonical_platform,
            normalized_tone,
            call_to_action,
        )
        hashtags = self._hashtags(
            normalized_listing, canonical_platform, extra_hashtags
        )
        text = self._fit_to_platform(body, hashtags, canonical_platform)
        included_hashtags = tuple(
            tag for tag in hashtags if re.search(rf"(?<!\w){re.escape(tag)}\b", text)
        )
        return GeneratedContent(
            platform=canonical_platform,
            text=text,
            hashtags=included_hashtags,
            character_count=len(text),
        )

    def generate_for_platforms(
        self,
        listing: Listing | Mapping[str, Any],
        platforms: Iterable[str],
        **kwargs: Any,
    ) -> dict[str, GeneratedContent]:
        """Generate one tailored post for each requested platform."""
        return {
            normalize_platform(platform): self.generate(listing, platform, **kwargs)
            for platform in platforms
        }

    def _build_body(
        self,
        listing: Listing,
        platform: str,
        tone: str,
        call_to_action: str | None,
    ) -> str:
        status_key = _status_key(listing.status)
        opener = self._OPENERS[tone][status_key]
        headline = f"{opener}: {listing.address}"
        if listing.city or listing.state:
            headline += f", {listing.location}"

        lines = [headline]
        if listing.facts:
            lines.append(listing.facts)

        feature_text = self._feature_sentence(listing)
        if feature_text:
            lines.append(feature_text)

        cta = call_to_action or self._default_call_to_action(listing)
        if cta:
            lines.append(cta.strip())
        if listing.listing_url:
            lines.append(listing.listing_url)

        attribution = " · ".join(
            value for value in (listing.agent_name, listing.brokerage) if value
        )
        if attribution:
            lines.append(attribution)

        if platform == "linkedin":
            lines.append(f"Created with {self.brand_name} — {self.tagline}.")
        return "\n\n".join(lines)

    @staticmethod
    def _feature_sentence(listing: Listing) -> str:
        if listing.features:
            selected = listing.features[:3]
            if len(selected) == 1:
                return f"Highlight: {selected[0]}."
            return f"Highlights: {', '.join(selected[:-1])}, and {selected[-1]}."
        return _clean_description(listing.description)

    @staticmethod
    def _default_call_to_action(listing: Listing) -> str:
        if _status_key(listing.status) == "sold":
            return "Thinking about selling? Get in touch for a local market strategy."
        if _status_key(listing.status) == "open":
            return "Stop by or contact the listing agent for open house details."
        return "Contact the listing agent to schedule a private tour."

    @staticmethod
    def _hashtags(
        listing: Listing, platform: str, extra_hashtags: Iterable[str]
    ) -> tuple[str, ...]:
        candidates = [
            "RealEstate",
            "HomeForSale" if _status_key(listing.status) != "sold" else "JustSold",
            _hashtag(listing.city),
            _hashtag(listing.property_type),
            *(_hashtag(tag) for tag in extra_hashtags),
        ]
        unique = []
        seen = set()
        for candidate in candidates:
            if not candidate:
                continue
            tag = f"#{candidate.lstrip('#')}"
            key = tag.lower()
            if key not in seen:
                seen.add(key)
                unique.append(tag)
        return tuple(unique[: PLATFORM_HASHTAG_LIMITS[platform]])

    @staticmethod
    def _fit_to_platform(
        body: str, hashtags: tuple[str, ...], platform: str
    ) -> str:
        limit = PLATFORM_LIMITS[platform]
        hashtag_text = " ".join(hashtags)
        suffix = f"\n\n{hashtag_text}" if hashtag_text else ""
        if len(body + suffix) <= limit:
            return body + suffix

        available = limit - len(suffix)
        if available < 24:
            suffix = ""
            available = limit
        return _truncate(body, available) + suffix


def generate_content(
    listing_data: Listing | Mapping[str, Any],
    platform: str,
    *,
    tone: str = "professional",
    call_to_action: str | None = None,
    extra_hashtags: Iterable[str] = (),
) -> str:
    """Convenience API that returns only the generated caption text."""
    return ContentGenerator().generate(
        listing_data,
        platform,
        tone=tone,
        call_to_action=call_to_action,
        extra_hashtags=extra_hashtags,
    ).text


def _optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ContentGenerationError(f"Expected an integer, received {value!r}.") from exc


def _optional_number(value: Any) -> int | float | Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ContentGenerationError(f"Expected a number, received {value!r}.") from exc


def _status_key(status: str) -> str:
    normalized = status.strip().lower().replace("_", " ")
    if "sold" in normalized:
        return "sold"
    if "open" in normalized:
        return "open"
    if "new" in normalized:
        return "new"
    return "default"


def _hashtag(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(value).title())


def _clean_description(description: str, limit: int = 220) -> str:
    cleaned = re.sub(r"\s+", " ", description).strip()
    if not cleaned:
        return ""
    return _truncate(cleaned, limit)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    shortened = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not shortened:
        shortened = text[: limit - 1]
    return f"{shortened}…"
