"""LinkedIn URL constants and builder functions."""

from urllib.parse import parse_qs, quote, urlencode, urlparse

HOME_URL = "https://www.linkedin.com/feed/"
MESSAGING_URL = "https://www.linkedin.com/messaging/"
LOGOUT_URL = "https://www.linkedin.com/m/logout/"


def make_profile_url(username: str) -> str:
    """Build LinkedIn profile URL from a username/slug or return as-is if already a URL."""
    if username.startswith("http"):
        return username
    return f"https://www.linkedin.com/in/{username}/"


def extract_profile_vanity_name(value: str) -> str | None:
    """Extract a LinkedIn public profile vanity name from a slug or URL."""
    value = value.strip()
    if not value:
        return None
    if not value.startswith("http"):
        return value.strip("/")

    parsed = urlparse(value)
    query_vanity = parse_qs(parsed.query).get("vanityName", [""])[0].strip()
    if query_vanity:
        return query_vanity

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) >= 2 and path_parts[0] == "in":
        return path_parts[1]
    return None


def make_invite_url(profile_url: str) -> str | None:
    """Build LinkedIn's custom invite URL when a public profile vanity name is known."""
    vanity_name = extract_profile_vanity_name(profile_url)
    if not vanity_name:
        return None
    return (
        "https://www.linkedin.com/preload/custom-invite/"
        f"?vanityName={quote(vanity_name)}"
    )


def make_company_url(slug: str) -> str:
    """Build company page URL from slug or return as-is if already a URL."""
    if slug.startswith("http"):
        return slug
    return f"https://www.linkedin.com/company/{slug}/"


def make_company_people_url(slug: str, keywords: str = "") -> str:
    """Build a company people URL from a company slug or URL."""
    base_url = make_company_url(slug).rstrip("/")
    if not base_url.endswith("/people"):
        base_url = f"{base_url}/people"
    if keywords:
        qs = urlencode({"keywords": keywords})
        return f"{base_url}/?{qs}"
    return f"{base_url}/"


def make_search_url(
    query: str,
    search_type: str = "content",
    *,
    title: str = "",
    location_urn: str = "",
    company: str = "",
    network: str = "",
) -> str:
    """Build search URL with optional filters.

    Args:
        query: Search keywords.
        search_type: 'content' (posts), 'people', 'companies', 'jobs'.
        title: Job title filter (people only), e.g. "CTO".
        location_urn: LinkedIn geo URN, e.g. "103644278" for India.
        company: Company name filter (people only).
        network: Degree filter: "F"=1st, "S"=2nd, "O"=3rd+.
    """
    params: dict[str, str] = {"keywords": query}
    if title:
        params["titleFreeText"] = title
    if location_urn:
        params["geoUrn"] = f'["{location_urn}"]'
    if company:
        params["company"] = company
    if network:
        params["network"] = f'["{network}"]'
    qs = urlencode(params)
    return f"https://www.linkedin.com/search/results/{search_type}/?{qs}"


def make_post_url(post_url: str) -> str:
    """Normalize a post URL. Accepts full URL or URN."""
    if post_url.startswith("http"):
        return post_url
    # Handle urn:li:activity:... format
    return f"https://www.linkedin.com/feed/update/{post_url}/"
