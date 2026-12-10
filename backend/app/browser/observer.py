"""Fixed browser-side inspection scripts. No code comes from the model."""

from playwright.async_api import Page

from ..security import public_url, redact

SCAN = """() => {
    const css = el => {
        const path = [];
        for (; el && el !== document.body; el = el.parentElement) {
            const index = Array.from(el.parentElement.children).indexOf(el) + 1;
            path.unshift(el.tagName.toLowerCase() + ':nth-child(' + index + ')');
        }
        return 'body > ' + path.join(' > ');
    };
    const visible = el => !!el.getClientRects().length &&
        getComputedStyle(el).visibility === 'visible';
    return {
        headings: Array.from(document.querySelectorAll('h1,h2,h3')).filter(visible)
            .slice(0, 12).map(el => el.innerText.slice(0, 140)),
        alerts: Array.from(document.querySelectorAll('[role=alert],[aria-live],.error'))
            .filter(visible).slice(0, 8).map(el => el.innerText.slice(0, 160)),
        text: (document.body?.innerText || '').slice(0, 1400),
        elements: Array.from(document.querySelectorAll(
            'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link]'
        )).slice(0, 78).map(el => ({
            selector: css(el), tag: el.tagName.toLowerCase(),
            role: el.getAttribute('role') || ({A: 'link', BUTTON: 'button', SELECT: 'combobox',
                TEXTAREA: 'textbox', INPUT: ({submit: 'button', checkbox: 'checkbox',
                radio: 'radio'})[el.type] || 'textbox'})[el.tagName],
            label: (el.getAttribute('aria-label') || Array.from(el.labels || [])
                .map(l => l.innerText).join(' ') || el.innerText || el.placeholder ||
                (['BUTTON','INPUT'].includes(el.tagName) && el.type === 'submit'
                    ? el.getAttribute('value') || 'Submit' : '')).trim().slice(0, 100),
            href: el.tagName === 'A' ? el.href : '', type: el.type || '',
            id: (el.id || '').slice(0, 80), name: (el.name || '').slice(0, 80),
            test_id: (el.dataset.testid || '').slice(0, 80),
            form_action: el.form ? (el.getAttribute('formaction') || el.form.action) : '',
            form_method: el.form ? (el.getAttribute('formmethod') || el.form.method) : '',
            required: !!el.required, disabled: el.matches(':disabled,[aria-disabled=true]'),
            visible: visible(el), submit: !!el.form &&
              (el.type === 'submit' || el.type === 'image'),
            options: Array.from(el.options || []).slice(0, 12).map(option =>
                ({label: option.label.slice(0, 80), disabled: option.disabled,
                    selected: option.selected}))
        }))
    };
}"""


async def observe(page: Page, revision: int, secrets: tuple[str, ...]) -> tuple[dict, dict]:
    raw = await page.evaluate(SCAN)
    elements = {}
    for index, element in enumerate(raw["elements"]):
        ref = f"e{revision}-{index + 1}"
        if element["href"]:
            element["href"] = redact(public_url(element["href"]), secrets)
        for key in ("label", "id", "name", "test_id"):
            element[key] = redact(element[key], secrets, 100)
        for option in element["options"]:
            option["label"] = redact(option["label"], secrets, 80)
        elements[ref] = element
    result = {
        "url": redact(public_url(page.url), secrets),
        "title": redact(await page.title(), secrets, 150),
        "headings": [redact(item, secrets, 140) for item in raw["headings"]],
        "alerts": [redact(item, secrets, 160) for item in raw["alerts"]],
        "text": redact(raw["text"], secrets, 1000),
        "elements": [
            {
                "ref": ref,
                **{
                    k: v
                    for k, v in element.items()
                    if k not in ("selector", "submit", "form_action", "form_method")
                },
            }
            for ref, element in elements.items()
        ],
    }
    return result, elements


def identity(element: dict) -> tuple:
    return tuple(element[key] for key in ("tag", "label", "type", "href", "id", "name", "test_id"))
