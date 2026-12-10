"""Generate only fixed Python templates from recorded, safe UI actions."""

import ast
import json
from urllib.parse import urlsplit


def locator_for(element: dict) -> str | None:
    if element["test_id"]:
        return f"page.get_by_test_id({element['test_id']!r})"
    if element["id"]:
        selector = "[id=" + json.dumps(element["id"]) + "]"
        return f"page.locator({selector!r})"
    if element["label"] and element["role"] in {"link", "button"}:
        return f"page.get_by_role({element['role']!r}, name={element['label']!r}, exact=True)"
    return None


def generate(
    candidate: dict, start: str, trace: list[dict], viewport: tuple[int, int]
) -> str | None:
    code = candidate["code"]
    if code not in {"navigation", "contract", "runtime", "image"} or any(
        item.get("approved") or item["tool"] not in {"click_element", "navigate", "go_back"}
        for item in trace
    ):
        return None
    if (
        code == "navigation"
        and trace
        and (trace[-1]["tool"] == "navigate" and not trace[-1].get("navigation_link"))
    ):
        return None
    lines = [
        *(
            ["from urllib.parse import urljoin, urlsplit", ""]
            if any(item.get("navigation_link") for item in trace)
            else []
        ),
        "from playwright.sync_api import sync_playwright",
        "",
        "",
        "def test_ghostqa_regression():",
        "    with sync_playwright() as playwright:",
        "        browser = playwright.chromium.launch()",
        f"        page = browser.new_page(viewport={{'width': {viewport[0]}, 'height': {viewport[1]}}})",
        "        errors = []",
        "        documents = {}",
        "        page.on('pageerror', lambda error: errors.append(str(error)))",
        "        page.on('response', lambda response: documents.update({response.url: response.status})",
        "                if response.request.resource_type == 'document' else None)",
        f"        page.goto({start!r}, wait_until='domcontentloaded')",
    ]
    for item in trace:
        if item["tool"] == "navigate":
            link = item.get("navigation_link")
            if not link:
                lines.append(f"        page.goto({item['value']!r}, wait_until='domcontentloaded')")
                continue
            locator = locator_for(link)
            if not locator:
                return None
            target = urlsplit(item["value"])
            origin = (target.scheme, target.netloc)
            lines.extend(
                [
                    f"        href = {locator}.get_attribute('href')",
                    "        assert href, 'Advertised link has a destination'",
                    "        destination = urljoin(page.url, href)",
                    "        parsed = urlsplit(destination)",
                    f"        assert (parsed.scheme, parsed.netloc) == {origin!r}, 'Destination origin changed'",
                    "        page.goto(destination, wait_until='domcontentloaded')",
                ]
            )
        elif item["tool"] == "go_back":
            lines.append("        page.go_back(wait_until='domcontentloaded')")
        else:
            locator = locator_for(item["element"])
            if not locator:
                return None
            lines.append(f"        {locator}.click()")
    lines.append("        page.wait_for_load_state('domcontentloaded')")
    if code == "navigation":
        lines.append(
            "        assert 200 <= documents.get(page.url, 0) < 400, 'Advertised page loads'"
        )
    elif code == "contract":
        lines.extend(
            [
                f"        value = page.get_by_test_id({candidate['test_id']!r}).inner_text()",
                f"        assert ' '.join(value.split()) == {candidate['expected']!r}",
            ]
        )
    elif code == "runtime":
        lines.append("        assert not errors, errors")
    else:
        lines.append(
            "        assert page.locator('img:visible').evaluate_all("
            "'imgs => imgs.every(i => i.complete && i.naturalWidth > 0)')"
        )
    source = "\n".join(lines) + "\n"
    ast.parse(source)
    return source
