"""LinkedIn social interactions: like, comment, connect, message."""

from __future__ import annotations

import json
import logging

from .bridge import BridgePage
from .errors import InteractionError
from .human import sleep_random
from .selectors import (
    COMMENT_BTN,
    COMMENT_EDITOR,
    COMMENT_SUBMIT,
    PROFILE_CONNECT_BTN,
    PROFILE_MESSAGE_BTN,
)
from .types import ActionResult
from .urls import (
    extract_profile_vanity_name,
    make_invite_url,
    make_post_url,
    make_profile_url,
)

logger = logging.getLogger(__name__)
INVITE_NOTE_LIMIT = 200


def like_post(page: BridgePage, post_url: str) -> ActionResult:
    """Like a LinkedIn post.

    Args:
        page: BridgePage instance.
        post_url: Full post URL or URN.

    Returns:
        ActionResult indicating success or failure.
    """
    url = make_post_url(post_url)
    _navigate_and_settle(page, url, allow_load_timeout=True)
    sleep_random(500, 1000)

    try:
        state = _get_like_state(page)
        if state == "active":
            return ActionResult(success=True, message="Post already liked", url=url)

        result = _click_visible_like_button(page)
        if not result.get("clicked"):
            return ActionResult(
                success=False,
                message=f"Like button not clicked: {result.get('reason')}",
                url=url,
            )
        sleep_random(300, 600)

        if _get_like_state(page) != "active":
            return ActionResult(
                success=False,
                message="Clicked Like, but post did not show liked state",
                url=url,
            )

        logger.info("Post liked: %s", url)
        return ActionResult(success=True, message="Post liked", url=url)
    except Exception as e:
        logger.error("Like failed: %s", e)
        return ActionResult(success=False, message=str(e), url=url)


def comment_post(page: BridgePage, post_url: str, content: str) -> None:
    """Post a comment on a LinkedIn post.

    Args:
        page: BridgePage instance.
        post_url: Full post URL or URN.
        content: Comment text.
    """
    url = make_post_url(post_url)
    page.navigate(url)
    page.wait_for_load()
    page.wait_dom_stable()
    sleep_random(500, 1000)

    # Click the "Comment" button to reveal the comment box
    try:
        page.wait_for_element(COMMENT_BTN, timeout=15.0)
        page.click_element(COMMENT_BTN)
        sleep_random(600, 1000)
    except Exception:
        logger.debug("No comment trigger button — trying direct editor access")

    # Fill in the comment
    page.wait_for_element(COMMENT_EDITOR, timeout=15.0)
    page.click_element(COMMENT_EDITOR)
    sleep_random(200, 400)
    page.input_content_editable(COMMENT_EDITOR, content)
    sleep_random(300, 600)

    # Submit
    page.wait_for_element(COMMENT_SUBMIT, timeout=10.0)
    page.click_element(COMMENT_SUBMIT)
    sleep_random(1000, 1500)

    if not _comment_submit_cleared(page):
        raise InteractionError("Comment submit clicked, but editor still appears active")

    logger.info("Comment posted on: %s", url)


def _get_invite_url(page: BridgePage) -> str | None:
    """Extract the custom-invite URL and navigate to it.

    LinkedIn 2026 shows Connect either as:
    - A standalone <a href="/preload/custom-invite/?vanityName=..."> in the profile header
    - Inside the "More" dropdown as <a role="menuitem" href="/preload/custom-invite/?vanityName=...">

    Both have the same href pattern. Return the URL for direct navigation.
    """
    import time as _time

    # Strategy A: standalone Connect <a> in the profile header (y 100-650)
    url = page.evaluate(_GET_INVITE_URL_A_JS)
    if url:
        return url

    # Strategy B: open More dropdown and get the menuitem href
    more_clicked = page.evaluate(_GET_INVITE_URL_B_JS)
    if more_clicked:
        _time.sleep(1.0)
        url = page.evaluate(_GET_INVITE_URL_B_MENUITEM_JS)
        if url:
            return url

    return None


def _get_like_state(page: BridgePage) -> str:
    result = page.evaluate(_POST_LIKE_STATE_JS)
    return result if isinstance(result, str) else "unknown"


def _click_visible_like_button(page: BridgePage) -> dict:
    result = page.evaluate(_CLICK_VISIBLE_LIKE_BUTTON_JS)
    if isinstance(result, str):
        return json.loads(result)
    return {"clicked": False, "reason": "unexpected result", "raw": result}


def _comment_submit_cleared(page: BridgePage) -> bool:
    result = page.evaluate(_COMMENT_SUBMIT_CLEARED_JS)
    return bool(result)


def _submit_visible_invite_dialog(page: BridgePage, note: str) -> dict:
    result = page.evaluate(
        _SUBMIT_VISIBLE_INVITE_DIALOG_JS % json.dumps(note[:INVITE_NOTE_LIMIT])
    )
    if isinstance(result, str):
        return json.loads(result)
    return {"submitted": False, "reason": "unexpected result", "raw": result}


def _navigate_and_settle(
    page: BridgePage,
    url: str,
    *,
    allow_load_timeout: bool = False,
) -> None:
    try:
        page.navigate(url)
    except Exception as e:
        if not allow_load_timeout or "Page load timeout" not in str(e):
            raise
        logger.warning("Continuing after LinkedIn page-load timeout: %s", url)
    page.wait_dom_stable()


def _verify_profile_pending(page: BridgePage, url: str) -> bool:
    _navigate_and_settle(page, url, allow_load_timeout=True)
    state = page.evaluate(_PROFILE_INVITE_STATE_JS)
    return state == "pending"


def _get_message_compose_url(page: BridgePage) -> str | None:
    result = page.evaluate(_GET_MESSAGE_COMPOSE_URL_JS)
    return result if isinstance(result, str) and result else None


def _submit_visible_message_composer(page: BridgePage, message_text: str) -> dict:
    result = page.evaluate(_SUBMIT_VISIBLE_MESSAGE_COMPOSER_JS % json.dumps(message_text))
    if isinstance(result, str):
        return json.loads(result)
    return {"submitted": False, "reason": "unexpected result", "raw": result}


_GET_INVITE_URL_A_JS = r"""
(() => {
  const body = document.body;
  if (!body) return null;
  function isVisible(el) {
    const s = window.getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    let p = el.parentElement;
    while (p && p !== body) {
      const ps = window.getComputedStyle(p);
      if (ps.display === 'none' || ps.visibility === 'hidden') return false;
      p = p.parentElement;
    }
    return true;
  }
  // Find the profile action row by locating Follow/Message/More buttons
  const btns = Array.from(document.querySelectorAll('main button, main a[class*="artdeco"]'));
  const followBtn = btns.find(b => {
    const t = (b.textContent || '').trim().toLowerCase();
    const a = (b.getAttribute('aria-label') || '').toLowerCase();
    return (t === 'follow' || a.startsWith('follow')) && isVisible(b);
  });
  if (!followBtn) return null;
  const fr = followBtn.getBoundingClientRect();
  // Action row y-range
  const topY = fr.y - 20;
  const bottomY = fr.y + 40;
  // Look for a standalone Connect element in the same row
  for (const el of btns) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.y < topY || r.y > bottomY) continue;
    const t = (el.textContent || '').trim().toLowerCase();
    const a = (el.getAttribute('aria-label') || '').toLowerCase();
    if (t !== 'connect' && a !== 'connect' && !a.includes('connect with') && !a.includes('invite')) continue;
    const href = el.getAttribute('href') || '';
    if (href) {
      return href.startsWith('http') ? href : 'https://www.linkedin.com' + href;
    }
  }
  return null;
})();
"""

_GET_INVITE_URL_B_JS = r"""
(() => {
  window.scrollTo(0, 0);
  const btns = Array.from(document.querySelectorAll('button'));
  const followBtn = btns.find(b => {
    const t = (b.textContent || '').trim().toLowerCase();
    const a = (b.getAttribute('aria-label') || '').toLowerCase();
    const r = b.getBoundingClientRect();
    return (t === 'follow' || a.startsWith('follow')) && r.y >= 100 && r.y < 800 && r.width >= 80;
  });
  if (!followBtn) return null;
  const fr = followBtn.getBoundingClientRect();
  const moreBtn = btns.find(b => {
    const t = (b.textContent || '').trim().toLowerCase();
    if (t !== 'more') return false;
    const r = b.getBoundingClientRect();
    return r.y >= 100 && r.y < 800 && r.width > 0 && r.x > fr.x && Math.abs(r.y - fr.y) < 30;
  });
  if (!moreBtn) return null;
  moreBtn.click();
  return true;
})();
"""

_GET_INVITE_URL_B_MENUITEM_JS = r"""
(() => {
  const menus = document.querySelectorAll('[role="menu"]');
  for (const menu of menus) {
    const mr = menu.getBoundingClientRect();
    if (mr.y < 100 || mr.y > 900) continue;  // must be near profile action row
    const t = (menu.textContent || '').toLowerCase();
    if (!t.includes('connect')) continue;
    const menuitems = menu.querySelectorAll('[role="menuitem"]');
    for (const mi of menuitems) {
      const miText = (mi.textContent || '').trim().toLowerCase();
      if (miText !== 'connect') continue;
      if (mi.getBoundingClientRect().width === 0) continue;
      const href = mi.getAttribute('href') || '';
      if (href) {
        return href.startsWith('http') ? href : 'https://www.linkedin.com' + href;
      }
    }
  }
  return null;
})();
"""

_POST_LIKE_STATE_JS = r"""
(() => {
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const buttons = Array.from(document.querySelectorAll('button')).filter(visible);
  const likeButton = buttons.find((button) => {
    const text = (button.innerText || button.textContent || '').trim().toLowerCase();
    const aria = (button.getAttribute('aria-label') || '').toLowerCase();
    return text === 'like' || aria.includes('react like') || aria === 'like';
  });
  if (!likeButton) return 'missing';
  const ariaPressed = likeButton.getAttribute('aria-pressed');
  const aria = (likeButton.getAttribute('aria-label') || '').toLowerCase();
  const classes = likeButton.className || '';
  if (ariaPressed === 'true' || aria.includes('active') || classes.includes('active')) {
    return 'active';
  }
  return 'inactive';
})()
"""

_CLICK_VISIBLE_LIKE_BUTTON_JS = r"""
(() => {
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const buttons = Array.from(document.querySelectorAll('button')).filter(visible);
  const likeButton = buttons.find((button) => {
    const text = (button.innerText || button.textContent || '').trim().toLowerCase();
    const aria = (button.getAttribute('aria-label') || '').toLowerCase();
    return text === 'like' || aria.includes('react like') || aria === 'like';
  });
  if (!likeButton) {
    return JSON.stringify({clicked: false, reason: 'visible like button not found'});
  }
  if (likeButton.disabled || likeButton.getAttribute('aria-disabled') === 'true') {
    return JSON.stringify({clicked: false, reason: 'like button disabled'});
  }
  likeButton.click();
  return JSON.stringify({clicked: true});
})()
"""

_COMMENT_SUBMIT_CLEARED_JS = r"""
(() => {
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const enabledSubmit = Array.from(document.querySelectorAll('button')).find((button) => {
    const text = (button.innerText || button.textContent || '').trim().toLowerCase();
    const aria = (button.getAttribute('aria-label') || '').toLowerCase();
    const disabled = button.disabled || button.getAttribute('aria-disabled') === 'true';
    return visible(button) && !disabled && (text === 'post' || aria.includes('post'));
  });
  const activeEditor = Array.from(
    document.querySelectorAll('.comments-comment-box .ql-editor, .comments-comment-box--cr-redesign .ql-editor')
  ).find((editor) => visible(editor) && (editor.innerText || '').trim().length > 0);
  return !enabledSubmit && !activeEditor;
})()
"""

_SUBMIT_VISIBLE_INVITE_DIALOG_JS = r"""
(async () => {
  const note = %s;
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const textOf = (el) => ((el.innerText || el.textContent || '').trim());
  const isDisabled = (el) => el.disabled || el.getAttribute('aria-disabled') === 'true' ||
    el.classList.contains('artdeco-button--disabled');
  const modal = document.querySelector('.artdeco-modal') || document;
  const modalText = () => (modal.innerText || modal.textContent || '').toLowerCase();
  const visibleButtons = () => Array.from(modal.querySelectorAll('button')).filter(visible);
  const findButton = (labels) => visibleButtons().find((button) => {
    const text = textOf(button).toLowerCase();
    const aria = (button.getAttribute('aria-label') || '').toLowerCase();
    return labels.some((label) => text === label || aria === label);
  });
  const waitFor = async (getter, timeoutMs = 10000) => {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const value = getter();
      if (value) return value;
      await sleep(100);
    }
    return null;
  };

  if (modalText().includes('please enter their email to connect')) {
    return JSON.stringify({submitted: false, reason: 'email verification required'});
  }

  if (note) {
    let textarea = Array.from(modal.querySelectorAll('textarea')).find(visible);
    if (!textarea) {
      const addNote = findButton(['add a note']);
      if (!addNote || isDisabled(addNote)) {
        return JSON.stringify({submitted: false, reason: 'add note button unavailable'});
      }
      addNote.click();
      textarea = await waitFor(
        () => Array.from(modal.querySelectorAll('textarea')).find(visible),
        12000,
      );
    }
    if (!textarea) {
      return JSON.stringify({submitted: false, reason: 'visible note textarea not found'});
    }
    textarea.focus();
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLTextAreaElement.prototype,
      'value',
    )?.set;
    if (setter) setter.call(textarea, note);
    else textarea.value = note;
    textarea.dispatchEvent(new InputEvent('input', {
      bubbles: true,
      inputType: 'insertText',
      data: note,
    }));
    textarea.dispatchEvent(new Event('change', {bubbles: true}));
  }

  const labels = note ? ['send invitation', 'send'] : ['send without a note', 'send now'];
  const send = await waitFor(() => {
    if (modalText().includes('please enter their email to connect')) {
      return 'email_verification_required';
    }
    const button = findButton(labels);
    return button && !isDisabled(button) ? button : null;
  }, 12000);
  if (send === 'email_verification_required') {
    return JSON.stringify({submitted: false, reason: 'email verification required'});
  }
  if (!send) {
    return JSON.stringify({
      submitted: false,
      reason: 'enabled send button not found',
      noteLength: note.length,
      bodyText: (document.body.innerText || '').slice(0, 500),
    });
  }
  send.click();
  await sleep(2500);
  return JSON.stringify({submitted: true, reason: 'clicked enabled send button'});
})()
"""

_PROFILE_INVITE_STATE_JS = r"""
(() => {
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const controls = Array.from(document.querySelectorAll('main button, main a'))
    .filter((el) => visible(el) && el.getBoundingClientRect().y < 900)
    .map((el) => [
      el.innerText || el.textContent || '',
      el.getAttribute('aria-label') || '',
    ].join(' ').trim().toLowerCase());
  if (controls.some((text) => text.includes('pending'))) return 'pending';
  if (controls.some((text) => text.includes('connect'))) return 'connect_available';
  if (controls.some((text) => text.includes('message'))) return 'connected_or_messageable';
  return 'unknown';
})()
"""

_GET_MESSAGE_COMPOSE_URL_JS = r"""
(() => {
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const link = Array.from(document.querySelectorAll('main a')).find((a) => {
    const text = (a.innerText || a.textContent || '').trim().toLowerCase();
    return visible(a) && text === 'message' && (a.href || '').includes('/messaging/compose/');
  });
  return link ? link.href : null;
})()
"""

_SUBMIT_VISIBLE_MESSAGE_COMPOSER_JS = r"""
(async () => {
  const message = %s;
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const visible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      rect.width > 0 && rect.height > 0;
  };
  const isDisabled = (el) => el.disabled || el.getAttribute('aria-disabled') === 'true' ||
    el.classList.contains('artdeco-button--disabled');
  const waitFor = async (getter, timeoutMs = 10000) => {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const value = getter();
      if (value) return value;
      await sleep(100);
    }
    return null;
  };
  const editors = () => Array.from(
    document.querySelectorAll('.msg-form__contenteditable[contenteditable="true"], [contenteditable="true"]')
  ).filter(visible);
  const editor = await waitFor(() => editors()[0], 12000);
  if (!editor) {
    return JSON.stringify({submitted: false, reason: 'visible message editor not found'});
  }

  editor.focus();
  document.execCommand('selectAll', false, null);
  document.execCommand('delete', false, null);
  await sleep(100);
  document.execCommand('insertText', false, message);
  editor.dispatchEvent(new InputEvent('input', {
    bubbles: true,
    inputType: 'insertText',
    data: message,
  }));

  const send = await waitFor(() => {
    const button = Array.from(document.querySelectorAll('button')).find((candidate) => {
      const text = (candidate.innerText || candidate.textContent || '').trim().toLowerCase();
      return visible(candidate) && !isDisabled(candidate) &&
        (candidate.classList.contains('msg-form__send-button') || text === 'send');
    });
    return button || null;
  }, 12000);
  if (!send) {
    return JSON.stringify({submitted: false, reason: 'enabled send button not found'});
  }

  send.click();
  const cleared = await waitFor(() => {
    const activeEditor = editors()[0];
    return activeEditor && (activeEditor.innerText || '').trim().length === 0;
  }, 12000);
  if (!cleared) {
    return JSON.stringify({submitted: false, reason: 'send clicked but editor did not clear'});
  }
  return JSON.stringify({submitted: true});
})()
"""


def send_connection_request(
    page: BridgePage,
    profile_url: str,
    note: str = "",
) -> ActionResult:
    """Send a connection request to a LinkedIn profile.

    Args:
        page: BridgePage instance.
        profile_url: Profile URL or slug.
        note: Optional personalised connection note (max 300 chars).

    Returns:
        ActionResult indicating success or failure.
    """
    vanity_name = extract_profile_vanity_name(profile_url)
    url = make_profile_url(vanity_name) if vanity_name else make_profile_url(profile_url)
    invite_url = make_invite_url(profile_url)

    try:
        if invite_url:
            logger.info("Invite URL: %s", invite_url)
            _navigate_and_settle(page, invite_url, allow_load_timeout=True)
            sleep_random(600, 1000)
        else:
            _navigate_and_settle(page, url, allow_load_timeout=True)
            sleep_random(800, 1500)
            invite_url = _get_invite_url(page)
            if invite_url:
                logger.info("Invite URL: %s", invite_url)
                _navigate_and_settle(page, invite_url, allow_load_timeout=True)
                sleep_random(600, 1000)
                return _submit_connection_dialog(page, url, note)
            page.wait_for_element(PROFILE_CONNECT_BTN, timeout=15.0)
            page.click_element(PROFILE_CONNECT_BTN)
            sleep_random(600, 1000)

        return _submit_connection_dialog(page, url, note)

    except Exception as e:
        logger.error("Connection request failed: %s", e)
        return ActionResult(success=False, message=str(e), url=url)


def _submit_connection_dialog(page: BridgePage, url: str, note: str) -> ActionResult:
    result = _submit_visible_invite_dialog(page, note)
    if not result.get("submitted"):
        return ActionResult(
            success=False,
            message=f"Connection dialog not submitted: {result.get('reason')}",
            url=url,
        )

    if not _verify_profile_pending(page, url):
        return ActionResult(
            success=False,
            message="Clicked invite send button, but profile did not show Pending",
            url=url,
        )

    sleep_random(800, 1200)
    logger.info("Connection request sent to %s", url)
    return ActionResult(success=True, message="Connection request sent", url=url)


def send_message(
    page: BridgePage,
    profile_url: str,
    message_text: str,
) -> ActionResult:
    """Send a direct message to a LinkedIn connection.

    Args:
        page: BridgePage instance.
        profile_url: Profile URL or slug of the recipient.
        message_text: Message body.

    Returns:
        ActionResult indicating success or failure.
    """
    url = make_profile_url(profile_url)
    _navigate_and_settle(page, url, allow_load_timeout=True)
    sleep_random(800, 1500)

    try:
        compose_url = _get_message_compose_url(page)
        if compose_url:
            _navigate_and_settle(page, compose_url, allow_load_timeout=True)
        else:
            page.wait_for_element(PROFILE_MESSAGE_BTN, timeout=15.0)
            page.click_element(PROFILE_MESSAGE_BTN)
        sleep_random(1000, 1500)

        result = _submit_visible_message_composer(page, message_text)
        if not result.get("submitted"):
            return ActionResult(
                success=False,
                message=f"Message not submitted: {result.get('reason')}",
                url=url,
            )

        logger.info("Message sent to %s", url)
        return ActionResult(success=True, message="Message sent", url=url)

    except Exception as e:
        logger.error("Message failed: %s", e)
        return ActionResult(success=False, message=str(e), url=url)
