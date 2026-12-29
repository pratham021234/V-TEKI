"""Identity-scoped Streamlit session state and cache helpers.

Crucial security invariant: cached API payloads are ALWAYS keyed by the
currently selected ``employee_id``. Switching employee identity automatically
purges authorization-sensitive state (selected request detail, approvals,
execution lookups, pending confirmation dialogs, and identity-scoped cache).
"""

from __future__ import annotations

from typing import Any, Callable, MutableMapping

KEY_EMPLOYEE_ID = "wfg_employee_id"
KEY_ACTIVE_PAGE = "wfg_active_page"
KEY_PENDING_PAGE = "wfg_pending_page"
KEY_SELECTED_REQUEST_ID = "wfg_selected_request_id"
KEY_SELECTED_EXECUTION_ID = "wfg_selected_execution_id"
KEY_SCOPED_CACHE = "wfg_scoped_cache"
KEY_LAST_SUBMISSION = "wfg_last_submission"
KEY_CONFIRM_ACTION = "wfg_confirm_action"
KEY_CACHE_EPOCH = "wfg_cache_epoch"

NAV_PAGES: tuple[str, ...] = (
    "Overview",
    "Requests",
    "New Request",
    "My Approvals",
    "Execution Monitor",
    "Audit Explorer",
)


def init_session_state(state: MutableMapping[str, Any], default_employee_id: str) -> None:
    state.setdefault(KEY_EMPLOYEE_ID, default_employee_id)
    state.setdefault(KEY_ACTIVE_PAGE, "Overview")
    state.setdefault(KEY_PENDING_PAGE, None)
    state.setdefault(KEY_SELECTED_REQUEST_ID, None)
    state.setdefault(KEY_SELECTED_EXECUTION_ID, None)
    state.setdefault(KEY_SCOPED_CACHE, {})
    state.setdefault(KEY_LAST_SUBMISSION, None)
    state.setdefault(KEY_CONFIRM_ACTION, None)
    state.setdefault(KEY_CACHE_EPOCH, 0)


def switch_employee_identity(state: MutableMapping[str, Any], new_employee_id: str) -> bool:
    """Switch active development identity and clear all identity-scoped state.

    Returns ``True`` if the identity actually changed.
    """
    current = state.get(KEY_EMPLOYEE_ID)
    if current == new_employee_id:
        return False
    state[KEY_EMPLOYEE_ID] = new_employee_id
    state[KEY_SCOPED_CACHE] = {}
    state[KEY_CONFIRM_ACTION] = None
    state[KEY_LAST_SUBMISSION] = None
    state[KEY_SELECTED_EXECUTION_ID] = None
    state[KEY_CACHE_EPOCH] = int(state.get(KEY_CACHE_EPOCH, 0)) + 1
    return True


def invalidate_scoped_cache(state: MutableMapping[str, Any]) -> None:
    state[KEY_SCOPED_CACHE] = {}
    state[KEY_CACHE_EPOCH] = int(state.get(KEY_CACHE_EPOCH, 0)) + 1


def get_cached_for_employee(
    state: MutableMapping[str, Any],
    *,
    employee_id: str,
    cache_key: str,
    loader: Callable[[], Any],
) -> Any:
    """Fetch a read-only payload cached strictly under ``(employee_id, epoch, cache_key)``.

    Never shares cached results across different employee identities.
    """
    bucket = state.get(KEY_SCOPED_CACHE)
    if not isinstance(bucket, dict):
        bucket = {}
        state[KEY_SCOPED_CACHE] = bucket

    scoped_key = (employee_id, int(state.get(KEY_CACHE_EPOCH, 0)), cache_key)
    if scoped_key in bucket:
        return bucket[scoped_key]
    value = loader()
    bucket[scoped_key] = value
    return value


def navigate_to(
    state: MutableMapping[str, Any],
    page: str,
    *,
    request_id: str | None = None,
    execution_id: str | None = None,
) -> None:
    if page in NAV_PAGES:
        state[KEY_ACTIVE_PAGE] = page
        state[KEY_PENDING_PAGE] = page
    if request_id is not None:
        state[KEY_SELECTED_REQUEST_ID] = request_id
    if execution_id is not None:
        state[KEY_SELECTED_EXECUTION_ID] = execution_id
