# -*- coding: utf-8 -*-
import logging

from .dingtalk_client import DingTalkClient

_logger = logging.getLogger(__name__)

# Department ids that belong to the school / family address book, never synchronized
EXCLUDED_DEPT_IDS = frozenset({-7})
# DingTalk accepts at most 100 members per page
MAX_PAGE_SIZE = 100


def as_bool(value):
    """DingTalk sometimes answers with the strings "true" / "false" instead of booleans."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


def as_int_list(value):
    """Accept a list, a JSON encoded list or a comma separated string, return a list of ints."""
    if not value:
        return []
    if isinstance(value, str):
        value = value.strip().strip("[]")
        value = [item for item in value.replace('"', "").split(",") if item.strip()]
    result = []
    for item in value:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result


class DingTalkHr(DingTalkClient):
    """Wrapper of the DingTalk contacts APIs (departments and employees)."""

    def get_sub_departments(self, dept_id=1, language="zh_CN"):
        """Return the direct child departments of a department.

        POST /topapi/v2/department/listsub - the current recommended endpoint,
        the legacy /department/list is frozen and can no longer be granted to
        new applications.

        :param dept_id: parent department id, 1 being the root department
        :param language: language of the contacts (zh_CN / en_US)
        :return: list of {"dept_id", "name", "parent_id"} dictionaries
        """
        result = self.call(
            "POST", "/topapi/v2/department/listsub",
            json_data={"dept_id": int(dept_id), "language": language},
        )
        return result.get("result") or []

    def get_department_list(self, root_dept_id=1, language="zh_CN"):
        """Walk the whole department tree from the root department, breadth first.

        :param root_dept_id: id of the department to start from, 1 by default
        :return: flat list of {"id", "name", "parent_id"} dictionaries
        """
        departments = []
        visited = set()
        queue = [int(root_dept_id)]
        while queue:
            current_id = queue.pop(0)
            if current_id in visited:
                continue
            visited.add(current_id)
            children = self.get_sub_departments(current_id, language)
            _logger.info("DingTalk department %s: %s child department(s) found", current_id, len(children))
            for child in children:
                child_id = child.get("dept_id")
                if child_id is None:
                    continue
                child_id = int(child_id)
                if child_id in EXCLUDED_DEPT_IDS or child_id in visited:
                    continue
                departments.append({
                    "id": child_id,
                    "name": child.get("name"),
                    "parent_id": int(child.get("parent_id") or current_id),
                })
                queue.append(child_id)
        return departments

    def get_user_list(self, dept_id=1, size=MAX_PAGE_SIZE, language="zh_CN"):
        """Return every employee of a department, paging until the last page.

        POST /topapi/v2/user/list - only the members of the given department are
        returned, the sub departments are handled by the caller.

        :param dept_id: DingTalk department id
        :param size: page size, 100 at most
        :return: list of employee dictionaries as returned by DingTalk
        """
        size = max(1, min(int(size), MAX_PAGE_SIZE))
        employee_list = []
        cursor = 0
        while True:
            result = self.call(
                "POST", "/topapi/v2/user/list",
                json_data={
                    "dept_id": int(dept_id),
                    "cursor": cursor,
                    "size": size,
                    "language": language,
                },
            )
            payload = result.get("result") or {}
            page = payload.get("list") or []
            employee_list.extend(page)
            if not as_bool(payload.get("has_more")):
                break
            next_cursor = payload.get("next_cursor")
            if next_cursor in (None, "", cursor):
                _logger.warning("DingTalk returned has_more without a usable next_cursor, stopping the paging")
                break
            cursor = next_cursor
        return employee_list
