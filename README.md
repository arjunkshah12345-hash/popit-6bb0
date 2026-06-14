# Populate

**Automate your listings.**

Populate turns real estate listing data into platform-aware social posts and
publishes them through a pluggable provider client. The current MVP supports
Facebook, Instagram, LinkedIn, and X with no runtime dependencies.

## Quick start

```python
from social_media_posting import post_to_social_media

result = post_to_social_media(
    {
        "address": "123 Main Street",
        "city": "Austin",
        "state": "TX",
        "price": 725000,
        "beds": 4,
        "baths": 3.5,
        "features": ["chef's kitchen", "pool"],
        "listing_url": "https://example.com/listings/123-main",
    },
    "instagram",
)

print(result.text)
```

The default posting client is a safe dry run. To publish through an automation
provider, set `POPULATE_WEBHOOK_URL` and run the CLI with `--publish`:

```bash
populate --listing listing.json --platform instagram --platform linkedin
populate --listing listing.json --platform facebook --publish
```

The webhook receives JSON in the form
`{"platform": "facebook", "text": "..."}`. An optional bearer token can be set
with `POPULATE_WEBHOOK_TOKEN`.

## Development

```bash
python -m unittest discover -v
```
