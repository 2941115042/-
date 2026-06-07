import sys
import json
from pathlib import Path

sys.path.append("backend")

from spiders.taobao_spider_v3 import TaobaoSpiderV3


def main():
    sp = TaobaoSpiderV3()
    sp.start()
    ok = sp._wait_for_search_results("机械键盘", 1, 25)
    d = sp.driver
    print("wait_ok=", ok)
    print("url=", d.current_url)
    print("title=", d.title)

    checks = {
        "doubleCard": "return document.querySelectorAll('[class*=\"doubleCard--\"]').length",
        "contentWrapAdapt": "return document.querySelectorAll('[class*=\"contentWrapAdapt\"]').length",
        "priceInt": "return document.querySelectorAll('[class*=\"priceInt\"]').length",
        "titleCls": "return document.querySelectorAll('[class*=\"title--\"], [class*=\"title\"]').length",
        "taobaoItemLink": (
            "return document.querySelectorAll('a[href*=\"item.taobao.com\"],"
            "a[href*=\"detail.tmall.com\"],a[href*=\"click.simba.taobao.com\"]').length"
        ),
    }
    for key, js in checks.items():
        try:
            print(key, "=", d.execute_script(js))
        except Exception as exc:
            print(key, "ERR", exc)

    snippet = d.execute_script(
        "return (document.body && document.body.innerText) ? document.body.innerText.slice(0,800) : ''"
    )
    html_head = d.execute_script(
        "return (document.body && document.body.outerHTML) ? document.body.outerHTML.slice(0,2000) : ''"
    )
    payload = {
        "wait_ok": ok,
        "url": d.current_url,
        "title": d.title,
        "checks": {k: d.execute_script(v) for k, v in checks.items()},
        "body_text_head": str(snippet),
        "body_html_head": str(html_head),
    }
    out = Path("docs/taobao_v3_dom_probe_result.json")
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out)
    sp.close()


if __name__ == "__main__":
    main()
