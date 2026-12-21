import json
import hashlib
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlsplit

from jinja2.sandbox import SandboxedEnvironment

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
sys.path.insert(0, str(ROOT / "tools"))

import normalize  # noqa: E402

OFFICIAL_PUBLIC_SLUGS = {
    "hdsky-daily-signin",
    "lwgod",
    "3dm-daily-login-reward",
    "fnnas-forum-daily-signin",
    "ymlyhd-daily-signin",
    "bilibili-daily-suite",
    "right-forum-daily-signin",
    "huorong-forum-daily-login",
    "chiphell-daily-login",
    "pcbeta-daily-login",
    "koolcenter-daily-login",
    "smzdm-daily-signin",
    "hdduck-daily-signin",
    "ali213-daily-signin",
    "10001-daily-login",
    "sglynp-daily-login",
    "acgrip-daily-signin",
    "bookmarkmars-daily-login",
    "ssdforum-daily-signin",
    "ptshare-daily-signin",
    "gangzhitang-daily-signin",
    "52pojie-daily-signin",
    "itsk-daily-signin",
}


def rendered_rule_pattern(pattern, **variables):
    environment = SandboxedEnvironment()

    def date_time(date=True, time=True, time_difference=0):
        del time_difference
        if date and time:
            return "2026-10-22 18:00:00"
        if date:
            return "2026-10-22"
        if time:
            return "18:00:00"
        return ""

    environment.globals["date_time"] = date_time
    environment.filters["date_time"] = date_time
    rendered = environment.from_string(pattern).render(**variables)
    delimited = re.fullmatch(r"/(.*)/([gimsu]*)", rendered, re.S)
    if not delimited:
        return re.compile(rendered)

    flags = 0
    for modifier, flag in (
        ("i", re.I),
        ("m", re.M),
        ("s", re.S),
        ("u", re.U),
    ):
        if modifier in delimited.group(2):
            flags |= flag
    return re.compile(delimited.group(1), flags)


def local_templates():
    return {
        path.stem: (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(LOCAL.rglob("*.har"))
    }


def published_templates():
    return {
        path.stem: (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted((ROOT / "templates").rglob("*.har"))
    }


def test_official_public_templates_are_published_from_local():
    templates = local_templates()
    retired = json.loads((LOCAL / "retired.json").read_text(encoding="utf-8"))

    assert OFFICIAL_PUBLIC_SLUGS <= set(templates)
    assert "lwgod" in templates
    assert {"Linux_SB", "吾爱破解", "IT天空"} <= set(retired)
    assert "lwgod" not in retired
    assert {"52pojie-daily-signin", "itsk-daily-signin"} <= set(templates)
    assert not {"linux-sb-daily-signin", "lwgod-daily-login"} & set(templates)


def test_every_published_template_is_cookie_only_and_local_templates_are_included():
    published = published_templates()

    assert set(local_templates()) <= set(published)
    for slug, (path, document) in published.items():
        assert normalize.cookie_only_violation(document) is None, (slug, path)


def test_local_templates_never_reintroduce_browser_execution():
    for path, document in local_templates().values():
        encoded = json.dumps(document, ensure_ascii=False).lower()

        assert "browser://" not in encoded, path
        assert "browser_worker" not in encoded, path
        assert "browser-worker" not in encoded, path


def test_every_local_template_has_an_operator_guidance_header():
    for slug, (path, document) in local_templates().items():
        comments = [
            str(step.get("comment") or "").strip()
            for step in document
            if isinstance(step, dict)
        ]
        assert any(comments), (slug, path)


def test_every_local_template_has_detailed_operator_guidance():
    required_sections = (
        "【认证方式】",
        "【本模板做什么】",
        "【成功判定】",
        "【失效处理】",
    )

    for slug, (path, document) in local_templates().items():
        first_comment = str(document[0].get("comment") or "").strip()

        assert len(first_comment) >= 240, (slug, len(first_comment), path)
        assert all(section in first_comment for section in required_sections), (
            slug,
            path,
        )
        assert "Cookie" in first_comment and "User-Agent" in first_comment, (
            slug,
            path,
        )


def test_local_http_requests_pair_cookie_and_user_agent():
    for slug, (path, document) in local_templates().items():
        for step in document:
            request = step.get("request") or {}
            if not str(request.get("url") or "").startswith(("http://", "https://")):
                continue
            headers = [
                (
                    str(header.get("name") or "").casefold(),
                    str(header.get("value") or ""),
                )
                for header in request.get("headers") or []
                if isinstance(header, dict)
            ]
            cookie_headers = [value for name, value in headers if name == "cookie"]
            user_agent_headers = [
                value for name, value in headers if name == "user-agent"
            ]
            assert cookie_headers == ["{{cookie}}"], (slug, path)
            assert user_agent_headers == ["{{user_agent}}"], (slug, path)


def test_fnnas_uses_the_edge_tls_profile_that_owns_its_cookie_pair():
    path = LOCAL / "forum" / "fnnas-forum-daily-signin.har"
    document = json.loads(path.read_text(encoding="utf-8"))
    external = [
        step["request"]
        for step in document
        if str(step.get("request", {}).get("url") or "").startswith(
            ("http://", "https://")
        )
    ]

    assert external
    for request in external:
        headers = {
            str(header.get("name") or "").casefold(): str(
                header.get("value") or ""
            )
            for header in request.get("headers") or []
        }
        assert headers.get("x-qiandao-impersonate") == "edge", path


def test_transport_fingerprint_sensitive_templates_use_the_edge_tls_profile():
    for slug in (
        "52pojie-daily-signin",
        "pcbeta-daily-login",
        "ali213-daily-signin",
    ):
        path, document = local_templates()[slug]
        external = [
            step["request"]
            for step in document
            if str(step.get("request", {}).get("url") or "").startswith(
                ("http://", "https://")
            )
        ]

        assert external, path
        for request in external:
            headers = {
                str(header.get("name") or "").casefold(): str(
                    header.get("value") or ""
                )
                for header in request.get("headers") or []
            }
            assert headers.get("x-qiandao-impersonate") == "edge", path


def test_52pojie_checks_the_task_center_before_apply_or_draw():
    path, document = local_templates()["52pojie-daily-signin"]
    first = document[0]
    logged_in = (
        '<a href="space-uid-42.html" id="m">fixture-user</a>'
        '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
    )
    task_center = logged_in + '<a href="home.php?mod=task">任务</a>'
    available = (
        task_center
        + '<a href="home.php?mod=task&amp;do=apply&amp;id=2&amp;formhash=fixture">'
        "申请任务</a>"
    )
    idle = task_center + "<div>周期性任务完成后可以再次申请</div>"

    assert first["request"]["url"] == (
        "https://www.52pojie.cn/home.php?mod=spacecp&ac=task"
    ), path

    success = first["rule"]["success_asserts"][0]["re"]
    assert re.search(success, available, re.S), path
    assert re.search(success, idle, re.S), path
    assert re.search(success, logged_in, re.S) is None, path
    assert re.search(success, "<html>wzws-waf challenge</html>", re.S) is None, path

    extraction = next(
        item
        for item in first["rule"]["extract_variables"]
        if item["name"] == "needs_apply"
    )
    available_match = re.search(extraction["re"], available)
    assert available_match is not None, path
    assert available_match.group(1) == "apply", path
    assert re.search(extraction["re"], idle) is None, path

    urls = [step.get("request", {}).get("url") for step in document]
    assert urls[1] == "{% if needs_apply %}", path
    assert urls[2].startswith("https://www.52pojie.cn/home.php?mod=task&do=apply&id=2"), path
    assert urls[3].startswith("https://www.52pojie.cn/home.php?mod=task&do=draw&id=2"), path
    assert urls[4] == "https://www.52pojie.cn/home.php?mod=spacecp&ac=task", path
    assert urls[5] == "{% endif %}", path


def test_52pojie_completed_state_does_not_repeat_apply_and_post_check_fails_closed():
    path, document = local_templates()["52pojie-daily-signin"]
    logged_in_idle = (
        '<a href="space-uid-42.html" id="m">fixture-user</a>'
        '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
        '<a href="home.php?mod=task">任务</a>'
        "<div>周期性任务完成后可以再次申请</div>"
    )
    still_available = logged_in_idle.replace(
        "<div>周期性任务完成后可以再次申请</div>",
        '<a href="home.php?mod=task&amp;do=apply&amp;id=2">申请任务</a>',
    )

    post_apply = document[4]["rule"]
    success = post_apply["success_asserts"][0]["re"]
    assert re.search(success, logged_in_idle, re.S), path
    assert re.search(success, still_available, re.S) is None, path

    failed = " ".join(item["re"] for item in post_apply["failed_asserts"])
    assert re.search(failed, "<html>WZWS-RAY challenge</html>", re.S), path

    for index in (2, 3):
        status = document[index]["rule"]["success_asserts"][0]
        assert status["from"] == "status", path
        assert re.search(status["re"], "200"), path
        assert re.search(status["re"], "302"), path
        assert re.search(status["re"], "500") is None, path


def test_retired_browser_sites_have_fixed_host_cookie_replacements():
    for slug in ("52pojie-daily-signin", "itsk-daily-signin"):
        path, document = local_templates()[slug]
        external_urls = [
            str(step["request"].get("url") or "")
            for step in document
            if str(step.get("request", {}).get("url") or "").startswith(
                ("http://", "https://")
            )
        ]
        assert external_urls, (slug, path)
        for url in external_urls:
            netloc = urlsplit(url).netloc
            assert "{{" not in netloc and "{%" not in netloc, (slug, path, url)
        failed_patterns = " ".join(
            str(assertion.get("re") or "")
            for step in document
            for assertion in step.get("rule", {}).get("failed_asserts", [])
        )
        assert "challenge" in failed_patterns.casefold(), (slug, path)


def test_retired_browser_site_replacements_extract_one_stable_result():
    fixtures = {
        "52pojie-daily-signin": (
            '<span id="hcredit_2">42</span>',
            "42",
        ),
        "itsk-daily-signin": (
            '{"code":200,"message":"签到成功","data":{}}',
            "签到成功",
        ),
    }
    for slug, (html, expected) in fixtures.items():
        path, document = local_templates()[slug]
        extraction = next(
            item
            for step in document
            for item in step.get("rule", {}).get("extract_variables", [])
            if item.get("name") == "log_value"
        )
        pattern = re.compile(extraction["re"])
        match = pattern.search(html)
        assert pattern.groups == 1, (slug, path, extraction["re"])
        assert match is not None, (slug, path)
        assert match.group(1) == expected, (slug, path)


def test_itsk_webapi_probe_uses_one_signature_clock():
    path, document = local_templates()["itsk-daily-signin"]
    assert document[0]["request"]["url"] == "api://util/timestamp"
    extraction = document[0]["rule"]["extract_variables"]
    assert any(item.get("name") == "itsk_micro_ts" for item in extraction)

    action = document[1]["request"]
    assert action["url"] == "https://api.itsk.com/webapi/sign_activity"
    headers = {
        item["name"]: item["value"]
        for item in action["headers"]
        if isinstance(item, dict)
    }
    assert "itsk_micro_ts" in headers["X-Request-Timestamp"]
    assert "to_uuid(itsk_micro_ts)" in headers["X-Request-Nonce"]
    assert "itsk_micro_ts[0:10]" in headers["X-Request-Signature"]
    assert "|sha1" in headers["X-Request-Signature"]
    assert "itsk_access_token" in headers["Authorization"]
    assert any(
        "登录超时" in item["re"] and "重新登录" in item["re"]
        for item in document[1]["rule"]["failed_asserts"]
        if item.get("from") == "content"
    )
    assert path.name == "itsk-daily-signin.har"


def test_discuz_sign_link_extraction_accepts_html_escaped_ampersand():
    for slug in ("fnnas-forum-daily-signin", "gangzhitang-daily-signin"):
        path, document = local_templates()[slug]
        extraction = next(
            item
            for step in document
            for item in step["rule"]["extract_variables"]
            if item["name"] == "sign"
        )
        html = (
            '<a href="https://example.test/plugin.php?'
            'id=zqlj_sign&amp;sign=fixture-token">点击打卡</a>'
        )
        match = re.search(extraction["re"], html)
        assert match is not None, (slug, path)
        assert match.group(1) == "fixture-token"


def test_fnnas_authenticated_footer_login_link_is_not_a_login_failure():
    path, document = local_templates()["fnnas-forum-daily-signin"]
    first_step = document[0]
    html = (
        '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
        '<a href="member.php?mod=logging&amp;action=login">登录</a>'
        '<a href="plugin.php?id=zqlj_sign&amp;sign=fixture-token">'
        "点击打卡</a>"
    )

    success = first_step["rule"]["success_asserts"][0]["re"]
    assert re.search(success, html, re.S | re.I), path
    for assertion in first_step["rule"]["failed_asserts"]:
        assert re.search(assertion["re"], html) is None, (path, assertion)


def test_fnnas_requires_an_explicit_signin_result_and_rejects_alert_info_login():
    path, document = local_templates()["fnnas-forum-daily-signin"]
    submit_step = document[2]
    success_patterns = [
        assertion["re"] for assertion in submit_step["rule"]["success_asserts"]
    ]
    alert_failure_patterns = [
        assertion["re"]
        for assertion in submit_step["rule"]["failed_asserts"]
        if "messagetext" in assertion["re"]
    ]
    success_html = (
        '<div id="messagetext" class="alert_info">'
        "<p>打卡成功，获得飞牛币。</p></div>"
    )
    login_html = (
        '<div id="messagetext" class="alert_info">'
        "<p>请登录后继续操作</p></div>"
    )

    assert any(re.search(pattern, success_html) for pattern in success_patterns), path
    assert not any(re.search(pattern, login_html) for pattern in success_patterns), path
    assert alert_failure_patterns, path
    assert any(
        re.search(pattern, login_html) for pattern in alert_failure_patterns
    ), path


def test_fnnas_extracts_only_the_visible_signin_message():
    _path, document = local_templates()["fnnas-forum-daily-signin"]
    submit_step = document[2]
    extraction = next(
        item
        for item in submit_step["rule"]["extract_variables"]
        if item["name"] == "status_message"
    )
    html = (
        '<div id="messagetext" class="alert_info">'
        '<p>恭喜您，打卡成功！<script type="text/javascript">'
        "window.location.reload();</script></p></div>"
    )

    match = re.search(extraction["re"], html, re.S | re.I)
    assert match is not None
    assert match.group(1) == "恭喜您，打卡成功！"


def test_authenticated_discuz_pages_do_not_trip_generic_challenge_words():
    fixtures = {
        "hdsky-daily-signin": (
            '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
            '<a href="member.php?mod=logging&amp;action=login">登录</a>'
            '<script>const deferredCaptcha = "captcha"; '
            'const retiredChallenge = "Cloudflare challenge 验证码 滑块";</script>'
        ),
        "fnnas-forum-daily-signin": (
            '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
            '<a href="member.php?mod=logging&amp;action=login">登录</a>'
            '<a href="plugin.php?id=zqlj_sign&amp;sign=fixture-token">'
            "点击打卡</a>"
            '<script>const deferredCaptcha = "captcha"; '
            'const retiredChallenge = "安全验证 滑块 异常请求";</script>'
        ),
        "52pojie-daily-signin": (
            '<a href="space-uid-42.html" id="m">fixture-user</a>'
            '<a href="member.php?mod=logging&amp;action=login">登录</a>'
            '<script>const deferredCaptcha = "captcha"; '
            'const retiredChallenge = "WZWS challenge 验证码 Cloudflare";</script>'
        ),
        "hdduck-daily-signin": (
            '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
            '<input type="hidden" name="formhash" value="fixture123">'
            "<h1>您今天已经签到过了或者签到时间还未开始</h1>"
            '<script src="//static.cloudflareinsights.com/beacon.min.js"></script>'
        ),
    }
    for slug, html in fixtures.items():
        path, document = local_templates()[slug]
        for assertion in document[0]["rule"]["failed_asserts"]:
            assert re.search(assertion["re"], html, re.S) is None, (
                slug,
                path,
                assertion,
            )


def test_hdduck_last_signin_time_uses_a_date_only_pattern():
    path, document = local_templates()["hdduck-daily-signin"]
    html = (
        '<a href="member.php?mod=logging&amp;action=logout">退出</a>'
        "<script>discuz_uid = '42';</script>"
        "<h1>您今天已经签到过了或者签到时间还未开始</h1>"
        '上次签到时间：<font color="#888">2026-10-22 09:11</font>'
    )
    final_success = document[-1]["rule"]["success_asserts"][0]

    success_pattern = rendered_rule_pattern(
        final_success["re"],
        account_uid="42",
    )

    assert success_pattern.search(html) is not None, path
    assert success_pattern.search(html.replace("2026-10-22", "2026-10-21")) is None, path


def test_discuz_formhash_extraction_uses_a_dynamic_page_link():
    _path, document = local_templates()["ali213-daily-signin"]
    extraction = next(
        item
        for item in document[0]["rule"]["extract_variables"]
        if item["name"] == "formhash"
    )
    html = (
        '<a href="member.php?mod=logging&amp;action=logout'
        '&amp;formhash=fixture123">退出</a>'
        '<input type="hidden" name="formhash">'
    )

    match = rendered_rule_pattern(extraction["re"]).search(html)

    assert match is not None
    assert match.group(1) == "fixture123"


def test_ali213_checks_the_fixed_thread_reply_instead_of_retired_task_id():
    path, document = local_templates()["ali213-daily-signin"]
    external_urls = [
        step["request"]["url"]
        for step in document
        if str(step.get("request", {}).get("url") or "").startswith(
            ("http://", "https://")
        )
    ]

    assert len(document) == 6, path
    assert "home.php?mod=task" not in " ".join(external_urls), path
    assert document[3]["request"]["method"] == "POST", path
    assert document[3]["request"]["url"].startswith(
        "https://game.ali213.net/forum.php?mod=post&action=reply&"
    ), path
    assert "formhash={{formhash|urlencode}}" in document[3]["request"]["data"], path

    # The author view paginates, so both reads must ask for newest-first. Otherwise
    # today's reply lands on page 2 and the guard and the final check only ever see
    # older posts, which is what made the task post a duplicate reply every run.
    author_reads = [
        step["request"]["url"]
        for step in document
        if "authorid=" in str(step.get("request", {}).get("url") or "")
    ]
    assert len(author_reads) == 2, path
    assert all("ordertype=1" in url for url in author_reads), path

    # The guard is a fresh list on every run: an empty list means "no reply today".
    # A single boolean match would keep the previous run's value and post again.
    reply = next(
        item
        for item in document[1]["rule"]["extract_variables"]
        if item["name"] == "today_reply"
    )
    reply_pattern = rendered_rule_pattern(reply["re"], account_uid="42")
    old_reply = (
        '<a href="space-uid-42.html">fixture-user</a>'
        '<em id="authorposton9001">发表于 2026-10-21 08:00</em>'
        '<form id="fastpostform"></form>'
    )
    replied_today = old_reply.replace("2026-10-21", "2026-10-22")

    assert reply_pattern.findall(old_reply) == [], path
    assert len(reply_pattern.findall(replied_today)) == 1, path
    assert "not today_reply" in document[2]["request"]["url"], path

    final_success = document[-1]["rule"]["success_asserts"][0]["re"]
    final_pattern = rendered_rule_pattern(final_success, account_uid="42")
    old_reply_page = (
        '<a href="space-uid-42.html">fixture-user</a>'
        '<em id="authorposton9001">发表于 2026-10-21 08:00</em>'
    )
    today_reply_page = old_reply_page.replace("2026-10-21", "2026-10-22")

    assert final_pattern.search(old_reply_page) is None, path
    assert final_pattern.search(today_reply_page) is not None, path


def test_conditional_signin_markers_do_not_require_an_incidental_yes():
    fixtures = {
        "hdsky-daily-signin": (
            '<button id="qiandao">开始签到</button>',
            "qiandao",
        ),
        "hdduck-daily-signin": (
            '<button id="qiandao">开始签到</button>',
            "qiandao",
        ),
        "fnnas-forum-daily-signin": (
            '<a href="plugin.php?id=zqlj_sign&amp;sign=fixture-token">'
            "点击打卡</a>",
            "zqlj_sign",
        ),
    }
    for slug, (html, expected) in fixtures.items():
        path, document = local_templates()[slug]
        extraction = next(
            item
            for item in document[0]["rule"]["extract_variables"]
            if item["name"] == "needs_submit"
        )
        match = rendered_rule_pattern(extraction["re"]).search(html)

        assert match is not None, (slug, path)
        assert match.group(1) == expected, (slug, path)


def test_discuz_login_and_structural_challenge_pages_still_fail_closed():
    fixtures = {
        "hdsky-daily-signin": (
            '<form id="lsform"><input name="username"></form>',
            "<title>Just a moment...</title><div id=\"challenge-form\"></div>",
        ),
        "fnnas-forum-daily-signin": (
            '<form id="lsform"><input name="username"></form>',
            "<title>Attention Required! | Cloudflare</title>",
        ),
        "52pojie-daily-signin": (
            '<form id="lsform"><input name="username"></form>',
            "<title>安全验证</title><div id=\"challenge-form\"></div>",
        ),
        "hdduck-daily-signin": (
            '<form id="lsform"><input name="username"></form>',
            "<title>Just a moment...</title><div id=\"challenge-form\"></div>",
        ),
        "ali213-daily-signin": (
            '<form id="lsform"><input name="username"></form>',
            "<title>Just a moment...</title><div id=\"challenge-form\"></div>",
        ),
    }
    for slug, (login_page, challenge_page) in fixtures.items():
        _path, document = local_templates()[slug]
        patterns = [
            assertion["re"]
            for assertion in document[0]["rule"]["failed_asserts"]
        ]
        assert any(re.search(pattern, login_page, re.S) for pattern in patterns), slug
        assert any(
            re.search(pattern, challenge_page, re.S) for pattern in patterns
        ), slug


def test_smzdm_acquires_a_token_before_signing_in():
    path, document = local_templates()["smzdm-daily-signin"]
    token_step, checkin_step = document[:2]

    assert token_step["request"]["url"] == "https://user-api.smzdm.com/robot/token"
    assert checkin_step["request"]["url"] == "https://user-api.smzdm.com/checkin"
    assert any(
        item.get("name") == "robot_token"
        and item.get("from") == "content"
        and "\"token\"" in item.get("re", "")
        for item in token_step["rule"]["extract_variables"]
    ), path
    assert "robot_token" in checkin_step["request"]["data"], path
    assert "&sk=" in checkin_step["request"]["data"], path
    assert "&token=" in checkin_step["request"]["data"], path


def test_smzdm_renders_the_researched_token_and_checkin_signatures():
    path, document = local_templates()["smzdm-daily-signin"]
    environment = SandboxedEnvironment()
    environment.globals["timestamp"] = lambda _type="int": 1777777777
    environment.globals["urlencode"] = lambda value: quote_plus(
        str(value), safe=""
    )
    environment.filters["md5"] = lambda value: hashlib.md5(
        str(value).encode("utf-8")
    ).hexdigest()
    variables = {"robot_token": "fixture-token+slash/value"}

    token_data = environment.from_string(
        document[0]["request"]["data"]
    ).render(**variables)
    checkin_data = environment.from_string(
        document[1]["request"]["data"]
    ).render(**variables)
    token_query = parse_qs(token_data)
    checkin_query = parse_qs(checkin_data)

    expected_token_sign = hashlib.md5(
        b"f=android&time=1777777777000&v=10.4.1&weixin=1"
        b"&key=apr1$AwP!wRRT$gJ/q.X24poeBInlUJC"
    ).hexdigest().upper()
    sk = (
        "ierkM0OZZbsuBKLoAgQ6OJneLMXBQXmzX+LXkNTuKch8Ui2jGlahuFyWIzBiDq/L"
    )
    expected_checkin_sign = hashlib.md5(
        (
            "f=android&sk="
            + sk
            + "&time=1777777777000&token=fixture-token+slash/value"
            + "&v=10.4.1&weixin=1"
            + "&key=apr1$AwP!wRRT$gJ/q.X24poeBInlUJC"
        ).encode("utf-8")
    ).hexdigest().upper()

    assert token_query["sign"] == [expected_token_sign], path
    assert checkin_query["sign"] == [expected_checkin_sign], path
    assert checkin_query["token"] == ["fixture-token+slash/value"], path
    assert checkin_query["sk"] == [sk], path


def test_smzdm_error_assertions_ignore_zero_but_reject_nonzero_codes():
    _path, document = local_templates()["smzdm-daily-signin"]
    patterns = [
        assertion["re"]
        for step in document[:2]
        for assertion in step["rule"]["failed_asserts"]
        if "error_code" in assertion["re"]
    ]

    assert patterns
    for payload in ('{"error_code":0}', '{"error_code":"0"}'):
        assert not any(re.search(pattern, payload) for pattern in patterns), payload
    for payload in ('{"error_code":11111}', '{"error_code":"11111"}'):
        assert any(re.search(pattern, payload) for pattern in patterns), payload


def test_smzdm_unicode_log_step_uses_the_handler_content_parameter():
    _path, document = local_templates()["smzdm-daily-signin"]
    log_step = document[2]

    assert log_step["request"]["url"].endswith("/unicode")
    assert log_step["request"]["data"].startswith("content=")
    assert "msg=" not in log_step["request"]["data"].split("&", 1)[0]


def test_10001_date_comparison_encodes_the_datetime_query_parameter():
    path, document = local_templates()["10001-daily-login"]
    environment = SandboxedEnvironment()
    environment.filters["date_time"] = lambda date=True, time=True, diff=0: (
        "2026-11-06 14:52:48"
    )
    environment.filters["urlencode"] = lambda value: quote_plus(str(value), safe="")

    # The login steps sit in front of the reward flow, so locate the comparison step by its
    # own route instead of pinning a position that any added step would shift.
    comparison = next(
        step
        for step in document
        if "api://util/string/replace" in str(step["request"].get("url") or "")
        and "t=today_ok" in str(step["request"].get("url") or "")
    )
    rendered = environment.from_string(comparison["request"]["url"]).render(
        reward_date="2026-11-06"
    )
    query = urlsplit(rendered).query

    assert " " not in query, path
    assert parse_qs(query)["p"] == ["2026-11-06 14:52:48"], path
    assert parse_qs(query)["s"] == ["2026-11-06"], path


def test_local_metadata_names_every_official_template():
    metadata = json.loads((LOCAL / "meta.json").read_text(encoding="utf-8"))

    assert OFFICIAL_PUBLIC_SLUGS <= set(metadata)
    assert "lwgod" in metadata
    assert all(metadata[slug].get("name") for slug in OFFICIAL_PUBLIC_SLUGS)


def test_koolcenter_matches_the_current_discourse_session_contract():
    path, document = local_templates()["koolcenter-daily-login"]
    session_steps = [
        step
        for step in document
        if step["request"]["url"].endswith("/session/current.json")
    ]

    assert len(session_steps) == 2, path
    for step in session_steps:
        success = step["rule"]["success_asserts"][0]["re"]
        assert re.search(
            success, '{"id":42,"username":"fixture-user","trust_level":1}'
        ), path
        assert re.search(
            success, '{"current_user":{"username":"wrong-shape"}}'
        ) is None, path

        status_failures = [
            assertion
            for assertion in step["rule"]["failed_asserts"]
            if assertion["from"] == "status"
        ]
        assert status_failures == [{"re": "^404$", "from": "status"}], path


def test_koolcenter_logs_the_verified_username():
    path, document = local_templates()["koolcenter-daily-login"]
    session_step = document[-2]
    log_step = document[-1]
    extraction = next(
        item
        for item in session_step["rule"]["extract_variables"]
        if item["name"] == "username"
    )
    match = rendered_rule_pattern(extraction["re"]).search(
        '{"id":42,"username":"fixture-user","trust_level":1}'
    )

    assert match is not None, path
    assert match.group(1) == "fixture-user", path
    assert log_step["request"]["url"] == "api://util/unicode", path
    assert any(
        item["name"] == "__log__" for item in log_step["rule"]["extract_variables"]
    ), path


def test_every_local_template_exposes_a_log_value():
    for slug, (path, document) in local_templates().items():
        names = {
            item.get("name")
            for step in document
            for item in (step.get("rule") or {}).get("extract_variables", [])
        }

        assert "__log__" in names, (slug, path)


def test_local_templates_do_not_keep_unused_extracted_variables():
    for slug, (path, document) in local_templates().items():
        names = {
            item["name"]
            for step in document
            for item in (step.get("rule") or {}).get("extract_variables", [])
            if item.get("name") and item["name"] != "__log__"
        }
        stripped = json.loads(json.dumps(document))
        for step in stripped:
            rule = step.get("rule")
            if isinstance(rule, dict) and "extract_variables" in rule:
                rule["extract_variables"] = []
        text = json.dumps(stripped, ensure_ascii=False)
        unused = sorted(
            name
            for name in names
            if re.search(
                r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])",
                text,
            )
            is None
        )

        assert not unused, (slug, path, unused)


def test_local_templates_do_not_send_transport_or_static_client_hint_headers():
    forbidden = {
        "host",
        "connection",
        "content-length",
        "sec-ch-ua",
        "sec-ch-ua-mobile",
        "sec-ch-ua-platform",
    }
    for slug, (path, document) in local_templates().items():
        for index, step in enumerate(document):
            for header in (step.get("request") or {}).get("headers") or []:
                name = str(header.get("name") or "").casefold()

                assert name not in forbidden, (slug, path, index, name)


def test_local_templates_only_send_absolute_origin_values():
    for slug, (path, document) in local_templates().items():
        for step in document:
            for header in (step.get("request") or {}).get("headers") or []:
                if str(header.get("name") or "").casefold() != "origin":
                    continue
                value = str(header.get("value") or "")
                parsed = urlsplit(value)

                assert parsed.scheme in {"http", "https"} and parsed.netloc, (
                    slug,
                    path,
                    value,
                )


def test_local_templates_use_the_canonical_impersonation_header():
    for slug, (path, document) in local_templates().items():
        for step in document:
            for header in (step.get("request") or {}).get("headers") or []:
                name = str(header.get("name") or "").casefold()

                assert name != "x-qd-impersonate", (slug, path)
                if name == "x-qiandao-impersonate":
                    assert str(header.get("value") or "") in {"chrome", "edge"}, (
                        slug,
                        path,
                    )


def test_chiphell_credit_extraction_matches_current_discuz_markup():
    path, document = local_templates()["chiphell-daily-login"]
    html = (
        '<ul class="creditl mtm bbda cl">'
        '<li class="xi1 cl"> <em> 邪恶指数: </em>1351  &nbsp; </li> '
        "<li><em> 门户文章: </em>0 </li> "
        '<li class="cl"><em>积分: </em>1399 <span class="xg1">'
        "( 总积分= (门户文章 + 1) × (发帖数 / 5 + 邪恶指数) )</span></li>"
        "</ul>"
    )
    extraction = {
        item["name"]: item for item in document[1]["rule"]["extract_variables"]
    }
    points = rendered_rule_pattern(extraction["points"]["re"]).search(html)
    evil_points = rendered_rule_pattern(extraction["evil_points"]["re"]).search(html)

    assert points is not None and points.group(1) == "1399", path
    assert evil_points is not None and evil_points.group(1) == "1351", path


def test_bilibili_origin_values_match_a_real_page_host():
    path, document = local_templates()["bilibili-daily-suite"]
    for step in document:
        url = str(step["request"].get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        request_host = urlsplit(url).hostname
        for header in step["request"].get("headers") or []:
            if str(header.get("name") or "").casefold() != "origin":
                continue
            value = str(header.get("value") or "")
            origin_host = urlsplit(value).hostname

            assert origin_host in {request_host, "www.bilibili.com"}, (
                path,
                value,
                url,
            )


def test_ithome_requires_real_success_and_logs_the_api_message():
    path, document = local_templates()["ithome"]
    success_patterns = [
        rendered_rule_pattern(item["re"])
        for item in document[0]["rule"]["success_asserts"]
    ]
    failed_patterns = [
        rendered_rule_pattern(item["re"])
        for item in document[0]["rule"]["failed_asserts"]
        if item["from"] == "content"
    ]

    def accepted(body):
        return any(p.search(body) for p in success_patterns) and not any(
            p.search(body) for p in failed_patterns
        )

    assert accepted('{"ok":1,"msg":"签到成功","coin":5}'), path
    assert accepted('{"ok":0,"msg":"今日已签到","coin":0}'), path
    assert not accepted('{"ok":0,"msg":"请登录","coin":0}'), path
    assert not accepted('{"ok":0,"msg":"系统繁忙"}'), path
    assert not accepted('{"ok":1,"msg":"请登录"}'), path

    extraction = next(
        item
        for item in document[0]["rule"]["extract_variables"]
        if item["name"] == "sign_msg"
    )
    match = rendered_rule_pattern(extraction["re"]).search(
        '{"ok":1,"msg":"签到成功"}'
    )
    assert match is not None and match.group(1) == "签到成功", path

    log_step = document[-1]
    assert log_step["request"]["url"] == "api://util/unicode", path
    assert any(
        item["name"] == "__log__" for item in log_step["rule"]["extract_variables"]
    ), path


def test_10001_guidance_requires_a_non_empty_cookie_pair():
    path, document = local_templates()["10001-daily-login"]
    comment = document[0]["comment"]

    assert "Cookie 变量可以留空" not in comment, path
    assert "不能留空" in comment and "必须成对" in comment, path


def test_bookmarkmars_rejects_login_and_challenge_pages():
    path, document = local_templates()["bookmarkmars-daily-login"]
    rule = document[0]["rule"]
    success = rendered_rule_pattern(rule["success_asserts"][0]["re"])
    failed = [
        rendered_rule_pattern(item["re"])
        for item in rule["failed_asserts"]
        if item["from"] == "content"
    ]
    html = (
        '<a href="/web/logout">退出</a>'
        '<div id="about-info">'
        '<div class="row basic-info"><div>用户名：tester</div></div>'
        "</div>"
    )

    assert success.search(html), path
    assert not any(pattern.search(html) for pattern in failed), path
    normal_page_with_cloudflare_assets = (
        '<a href="/web/logout">退出</a>'
        '<div id="about-info">'
        '<div class="row basic-info"><div>用户名：tester</div></div>'
        '<script src="/cdn-cgi/scripts/rocket-loader.min.js"></script>'
        '<a href="/cdn-cgi/l/email-protection">邮箱保护</a>'
        "</div>"
    )
    assert success.search(normal_page_with_cloudflare_assets), path
    assert not any(
        pattern.search(normal_page_with_cloudflare_assets) for pattern in failed
    ), path
    for page in (
        '<a href="/web/login">登录</a>',
        "<title>Just a moment...</title>",
        "请登录后继续",
    ):
        assert any(pattern.search(page) for pattern in failed), (path, page)


def test_local_templates_do_not_use_bare_cdn_cgi_challenge_marker():
    for slug, (path, document) in local_templates().items():
        for step in document:
            for assertion in (step.get("rule") or {}).get("failed_asserts", []):
                pattern = str(assertion.get("re") or "")
                assert (
                    re.search(r"(?<![/\w])cdn-cgi(?![/\w])", pattern) is None
                ), (slug, path, pattern)


def test_published_templates_do_not_use_bare_cdn_cgi_challenge_marker():
    for slug, (path, document) in published_templates().items():
        for step in document:
            for assertion in (step.get("rule") or {}).get("failed_asserts", []):
                pattern = str(assertion.get("re") or "")
                assert (
                    re.search(r"(?<![/\w])cdn-cgi(?![/\w])", pattern) is None
                ), (slug, path, pattern)


def test_ptshare_keeps_the_unencrypted_transport_warning():
    path, document = local_templates()["ptshare-daily-signin"]

    assert "未加密" in document[0]["comment"], path


def test_published_local_templates_match_local_sources_byte_for_byte():
    published = published_templates()
    for slug, (local_path, _document) in local_templates().items():
        assert slug in published, slug
        published_path, _published_document = published[slug]

        assert published_path.read_bytes() == local_path.read_bytes(), (
            slug,
            local_path,
            published_path,
        )
