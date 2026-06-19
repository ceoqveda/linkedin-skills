"""LinkedIn search (posts, people, companies)."""

from __future__ import annotations

import json
import logging
import time

from .bridge import BridgePage
from .human import sleep_random
from .selectors import SEARCH_RESULT
from .types import SearchResult
from .urls import make_search_url

logger = logging.getLogger(__name__)


def _navigate_and_settle(page: BridgePage, url: str) -> None:
    try:
        page.navigate(url)
    except Exception as e:
        if "Page load timeout" not in str(e):
            raise
        logger.warning("Continuing after LinkedIn page-load timeout: %s", url)
    page.wait_dom_stable()

_EXTRACT_PEOPLE_JS = """
(() => {
    const results = [];
    const seen = new Set();
    const anchors = Array.from(document.querySelectorAll('a'))
        .filter(a => (a.href || '').includes('/in/'));

    for (const link of anchors) {
        const url = (link.href || '').split('?')[0];
        if (seen.has(url)) continue;

        let root = link;
        for (let i = 0; i < 8 && root; i++) {
            const text = (root.innerText || '').trim();
            if (text.length > 40) break;
            root = root.parentElement;
        }

        const lines = (root?.innerText || link.innerText || '')
            .split('\\n')
            .map(s => s.trim())
            .filter(Boolean);
        const action = lines.includes('Message') || lines.includes('Connect') ||
            lines.includes('Follow') || lines.includes('Pending');
        const name = lines[0] || (link.innerText || '').trim();
        if (!name || !action || name.startsWith('View ')) continue;

        seen.add(url);
        const joined = lines.join(' | ');
        const degree = (joined.match(/(1st|2nd|3rd\\+)/) || ['',''])[1];
        const cleaned = lines.filter(l =>
            l !== name &&
            !['Message', 'Connect', 'Follow', 'Pending'].includes(l) &&
            !/^[\\u00b7\\u2022]?\\s*(1st|2nd|3rd\\+?)$/.test(l) &&
            !l.includes('mutual connection')
        );

        results.push({
            name: name.replace(/\\s*[\\u00b7\\u2022]\\s*(1st|2nd|3rd\\+).*$/, ''),
            subtitle: cleaned[0] || '',
            url: url,
            result_type: 'person',
            degree: degree,
            location: cleaned[1] || '',
        });
    }
    return JSON.stringify(results.slice(0, 20));
})()
"""

_EXTRACT_COMPANIES_JS = """
(() => {
    const results = [];
    const seen = new Set();
    document.querySelectorAll('a[href*="/company/"]').forEach(link => {
        const url = link.href.split('?')[0];
        if (seen.has(url)) return;
        if (!url.match(/\\/company\\/[\\w%-]{2,}/)) return;
        seen.add(url);

        const nameEl = link.querySelector('span[aria-hidden="true"]');
        const name = nameEl
            ? nameEl.innerText.trim()
            : link.innerText.trim().split('\\n')[0].trim();
        if (!name || name.length < 2 || name.startsWith('View ')) return;

        let container = link;
        for (let i = 0; i < 6; i++) {
            container = container.parentElement;
            if (!container) break;
        }
        const lines = (container?.innerText || '')
            .split('\\n')
            .map(l => l.trim())
            .filter(l => l.length > 2 && l !== name && !l.startsWith('View ') && l !== 'Follow');
        const subtitle = lines[0] || '';

        results.push({ name, subtitle, url, result_type: 'company' });
    });
    return JSON.stringify(results.slice(0, 15));
})()
"""

_EXTRACT_POSTS_JS = """
(() => {
    const results = [];
    const menuBtns = document.querySelectorAll(
        'button[aria-label^="Open control menu for post by"]'
    );
    menuBtns.forEach(btn => {
        try {
            const authorName = btn.getAttribute('aria-label')
                .replace('Open control menu for post by ', '').trim();

            let root = btn;
            for (let i = 0; i < 12; i++) {
                root = root.parentElement;
                if (!root) break;
                if (root.offsetHeight > 100) break;
            }
            if (!root) return;

            const profileLink = root.querySelector('a[href*="/in/"], a[href*="/company/"]');
            const url = profileLink ? profileLink.href.split('?')[0] : '';
            const lines = (root.innerText || '').split('\\n').map(l => l.trim())
                .filter(l => l && l !== 'Feed post' && l !== authorName);
            const subtitle = lines.slice(0, 3).join(' | ');

            results.push({ name: authorName, subtitle, url, result_type: 'post' });
        } catch (e) {}
    });
    return JSON.stringify(results);
})()
"""

_JS_MAP: dict[str, str] = {
    "people": _EXTRACT_PEOPLE_JS,
    "companies": _EXTRACT_COMPANIES_JS,
    "content": _EXTRACT_POSTS_JS,
    "posts": _EXTRACT_POSTS_JS,
}


def search(
    page: BridgePage,
    query: str,
    search_type: str = "content",
    *,
    title: str = "",
    location_urn: str = "",
    company: str = "",
    network: str = "",
) -> list[SearchResult]:
    """Search LinkedIn for posts, people, or companies.

    Args:
        page: BridgePage instance.
        query: Search terms.
        search_type: 'content' (posts), 'people', or 'companies'.
        title: Job title filter (people search only).
        location_urn: LinkedIn geo URN e.g. "103644278" for India.
        company: Company name filter (people search only).
        network: Connection degree filter: "F"=1st, "S"=2nd, "O"=3rd+.

    Returns:
        List of SearchResult objects.
    """
    url = make_search_url(
        query, search_type,
        title=title, location_urn=location_urn,
        company=company, network=network,
    )
    _navigate_and_settle(page, url)
    sleep_random(500, 1000)

    _wait_for_results(page)

    extract_js = _JS_MAP.get(search_type, _EXTRACT_PEOPLE_JS)
    result = page.evaluate(extract_js)
    if not result:
        return []

    data = json.loads(result)
    return [SearchResult(**r) for r in data]


def _wait_for_results(page: BridgePage, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        count = page.get_elements_count('a[href*="/in/"], a[href*="/company/"]')
        if count > 2:
            return
        time.sleep(0.5)
    logger.warning("Timeout waiting for search results")
