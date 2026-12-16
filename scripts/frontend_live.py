"""Live browser acceptance against isolated PostgreSQL 16/FastAPI; no mock responses.

Explicit opt-in; resets only the locally hosted orta_test database.
Run as python -m scripts.frontend_live --test-db after init_env and compose.
"""
from __future__ import annotations

import os
import sys
import subprocess
from pathlib import Path
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
import httpx
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = Path("/tmp/orta-live-qa")


def check_db():
    if sys.argv[1:] != ["--test-db"]:
        raise SystemExit("Explicit --test-db required; this resets the isolated test database.")
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT / ".env.admin")
    for key in ["TEST_ADMIN_DATABASE_URL", "TEST_DATABASE_URL"]:
        u = urlsplit(os.environ[key])
        if u.path != "/orta_test" or u.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise SystemExit("Refusing to reset a non-local or non-test database.")


def heading(page, name):
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()


def click(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def screen(page, name, theme, *, mask=None):
    page.screenshot(path=str(OUT / f"{theme}-{name}.png"), mask=mask or [],
                    animations="disabled")


def reflow(page, width, height):
    for w in (320, 390, 768, 1024, 1440):
        page.set_viewport_size({"width": w, "height": height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"horizontal overflow at {w}px"
    page.set_viewport_size({"width": width, "height": height})


def login(page, base, email, password, incorrect=False):
    page.goto(base)
    page.get_by_label("E-mail").fill(email)
    if incorrect:
        page.get_by_label("Пароль", exact=True).fill("invalid-test-password")
        click(page, "Войти")
        expect(page.get_by_role("alert")).to_contain_text("Неверный e-mail или пароль")
    page.get_by_label("Пароль", exact=True).fill(password)
    click(page, "Войти")
    heading(page, "Доступ")


def open_claim(page, text):
    click(page, "Мой контекст")
    heading(page, "Мой контекст")
    page.get_by_label("Поиск").fill(text)
    page.locator("article").filter(has_text=text).get_by_role("button", name="Открыть", exact=True).click()
    heading(page, "Утверждение")


def live(browser, base, secrets, width, height, theme):
    from tests.conftest import _login
    ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme,
                              timezone_id="UTC")
    recipient_ctx = browser.new_context(viewport={"width": width, "height": height},
                                        color_scheme=theme, timezone_id="UTC")
    errors, urls = [], []
    def observe(page):
        page.on("pageerror", lambda _: errors.append("browser page error"))
        page.on("request", lambda r: urls.append(r.url))
    page = ctx.new_page(); observe(page)
    recipient = recipient_ctx.new_page(); observe(recipient)
    page.set_default_timeout(10000); recipient.set_default_timeout(10000)
    api = httpx.Client(base_url=base, headers=_login(base, "anna@orta.test", secrets["PASS_A"]), timeout=20)
    try:
        page.goto(base); screen(page, "A01", theme); reflow(page, width, height)
        login(page, base, "anna@orta.test", secrets["PASS_A"], incorrect=True)
        screen(page, "A04", theme); reflow(page, width, height)
        click(page, "Разрешения")
        expect(page.get_by_label("Статус разрешения")).to_be_visible()
        screen(page, "A05", theme); reflow(page, width, height)
        page.get_by_label("Статус разрешения").select_option("expired")
        expect(page.locator(".status.expired").first).to_be_visible()
        click(page, "Получатели")
        page.locator(".card").filter(has_text="Мария Л.").first.get_by_role("button", name="Открыть карточку").click()
        heading(page, "Мария Л."); screen(page, "A06", theme)
        expect(page.get_by_text("Личность не подтверждена", exact=True)).to_be_visible()
        click(page, "Мой контекст"); heading(page, "Мой контекст")
        screen(page, "A02", theme); reflow(page, width, height)
        if width >= 768:
            assert page.locator(".claims-list").bounding_box()["x"] < page.locator(".claims-controls").bounding_box()["x"]
        click(page, "Создать утверждение"); heading(page, "Создать утверждение")
        original = "Учебная проверка " + theme
        updated = original + " — редакция 2"
        latest = original + " — редакция 3"
        page.get_by_label("Текст утверждения").fill(original)
        screen(page, "A03-create", theme)
        click(page, "Сохранить"); heading(page, "Утверждение")
        expect(page.get_by_text(original, exact=True)).to_be_visible()
        screen(page, "A03", theme); reflow(page, width, height)
        claim_id = next(c["id"] for c in api.get("/api/claims").json() if c["text"] == original)
        click(page, "Редактировать")
        page.get_by_label("Текст утверждения").fill(updated)
        click(page, "Сохранить")
        expect(page.get_by_text(updated, exact=True)).to_be_visible()
        assert api.get("/api/claims/"+claim_id).json()["revision"] == 2
        print(f"PASS {theme}: A01–A06 login, recipient/status, claim create/edit", flush=True)
        if theme == "light":
            # More than 20 active claims creates the exact limit edge case.
            for i in range(21):
                assert api.post("/api/claims",json={"category":"habit","text":f"Учебный лимит {i:02d}"}).status_code==201
            click(page,"Предоставить доступ"); heading(page,"Предоставить доступ")
            boxes=page.locator(".checkbox-row input")
            for i in range(20):
                if page.locator(".checkbox-row input:checked").count()==20: break
                if not boxes.nth(i).is_checked(): boxes.nth(i).check()
            expect(page.locator(".checkbox-row input:checked")).to_have_count(20)
            expect(page.get_by_role("button",name="Создать утверждение")).to_be_disabled()
            expect(page.get_by_text("Лимит достигнут.",exact=False)).to_be_visible()
            page.locator(".checkbox-row input:checked").first.uncheck()
            expect(page.get_by_role("button",name="Создать утверждение")).to_be_enabled()
            click(page,"Отмена")
            click(page,"Закрыть без сохранения")
            heading(page,"Утверждение")
            print("PASS light: 20-item limit and draft exit",flush=True)

        # Second claim is archived after A08; the server must reject the stale composition.
        extra = api.post("/api/claims", json={"category":"context","text":"Временный контекст "+theme})
        assert extra.status_code == 201
        extra_id = extra.json()["id"]
        click(page, "Предоставить доступ"); heading(page, "Предоставить доступ")
        receiver = "Учебный специалист " + theme
        purpose = "Подготовка к сессии " + theme
        page.get_by_label("Получатель", exact=True).fill(receiver)
        page.get_by_label("Цель предоставления").fill(purpose)
        page.get_by_label("Доступ до").fill((datetime.now()+timedelta(days=7)).strftime("%Y-%m-%dT%H:%M"))
        expect(page.locator(".checkbox-row").filter(has_text=updated).locator("input")).to_be_checked()
        page.locator(".checkbox-row").filter(has_text="Временный контекст "+theme).locator("input").check()
        page.evaluate("scrollTo(0,0)")
        screen(page, "A07", theme); reflow(page,width,height)
        click(page, "Проверить состав"); heading(page, "Проверьте разрешение")
        screen(page, "A08", theme); reflow(page, width, height)
        if width >= 768:
            assert page.locator(".confirm-records").bounding_box()["x"] < page.locator(".confirm-conditions").bounding_box()["x"]
        assert api.patch("/api/claims/"+claim_id,json={"text":latest}).status_code == 200
        click(page, "Предоставить доступ"); heading(page, "Предоставить доступ")
        expect(page.get_by_role("alert")).to_contain_text("Состав изменился")
        expect(page.get_by_text(latest, exact=True)).to_be_visible()
        click(page, "Проверить состав"); heading(page,"Проверьте разрешение")
        assert api.post("/api/claims/"+extra_id+"/archive").status_code == 200
        click(page, "Предоставить доступ"); heading(page,"Предоставить доступ")
        expect(page.get_by_role("alert")).to_contain_text("Состав изменился")
        expect(page.locator(".checkbox-row").filter(has_text="Временный контекст "+theme)).to_have_count(0)
        click(page,"Проверить состав"); heading(page,"Проверьте разрешение")
        click(page,"Предоставить доступ"); heading(page,"Доступ предоставлен")
        token = page.locator(".token").inner_text()
        assert len(token)==43
        screen(page,"A09",theme,mask=[page.locator(".token")])
        consent = next(c for c in api.get("/api/consents?status=all").json() if c["purpose"]==purpose)
        cid = consent["id"]
        assert token not in api.get("/api/consents/"+cid).text
        # Keyboard cancellation and profile-specific logout confirmation.
        click(page,"Закрыть и открыть разрешение")
        heading(page,"Закрыть без сохранения токена?")
        screen(page,"A09-guard",theme,mask=[page.locator(".token")])
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_role("button",name="Закрыть и открыть разрешение")).to_be_focused()
        page.get_by_role("button",name="Профиль Анна").click()
        prof=page.get_by_role("dialog")
        expect(prof).to_be_visible()
        bounds=prof.bounding_box()
        if width < 768:
            assert abs(bounds["y"]+bounds["height"]/2-height/2)<30,"mobile profile not centered"
        else:
            assert bounds["y"]<130 and bounds["x"]>width/2,"desktop profile not anchored"
        screen(page,"PROFILE",theme,mask=[page.locator(".token")])
        click(page,"Выйти из аккаунта")
        heading(page,"Выйти без сохранения токена?")
        click(page,"Отмена")
        expect(page.locator(".token")).to_be_visible()
        if theme == "light":
            ctx.grant_permissions(["clipboard-read","clipboard-write"])
            click(page,"Копировать токен")
            expect(page.get_by_text("Токен скопирован.",exact=True)).to_be_visible()
            assert page.evaluate("async expected => (await navigator.clipboard.readText()) === expected", token)
            await_clear = page.evaluate("async () => {await navigator.clipboard.writeText(''); return true}")
            assert await_clear
            click(page,"Закрыть и открыть разрешение")
        else:
            click(page,"Закрыть и открыть разрешение"); click(page,"Закрыть без сохранения")
        heading(page,purpose); expect(page.locator(".token")).to_have_count(0)
        screen(page,"A10-composition",theme)
        details=page.locator(".permission-summary-card")
        assert details.evaluate("(e)=>e.open") == (width>=768)
        expect(page.get_by_role("navigation",name="Разделы").get_by_role("button",name="История",exact=True)).to_have_count(1)
        expect(page.get_by_role("group",name="Разделы разрешения").get_by_role("button",name="События",exact=True)).to_be_visible()
        details.locator("summary").click()
        assert details.evaluate("(e)=>e.open") != (width>=768)
        details.locator("summary").click()
        assert details.evaluate("(e)=>e.open") == (width>=768)
        click(page,"События"); heading(page,"События разрешения")
        expect(page.get_by_text("Только события этого разрешения.",exact=True)).to_be_visible()
        screen(page,"A10-events",theme)
        click(page,"Предпросмотр"); heading(page,"Доступно сейчас · 1")
        screen(page,"A10-preview",theme); reflow(page,width,height)
        if width >= 768:
            assert page.locator(".permission-content").bounding_box()["x"] < page.locator(".permission-conditions").bounding_box()["x"]
        assert [a["event_type"] for a in api.get("/api/consents/"+cid+"/audit").json()]==["granted"]
        print(f"PASS {theme}: A07–A10 stale revision (409), archive (404), token guard, preview without read",flush=True)

        recipient.goto(base+"/recipient.html")
        screen(recipient,"A13-entry",theme); reflow(recipient,width,height)
        for secret, msg in [("invalid-test-token","Неверный токен"),
                            (secrets["TOK_A_EXPIRED"],"Срок действия доступа истёк"),
                            (secrets["TOK_A_REVOKED"],"Владелец отозвал доступ")]:
            recipient.get_by_label("Токен доступа").fill(secret)
            click(recipient,"Открыть контекст")
            expect(recipient.get_by_role("alert")).to_contain_text(msg)
        screen(recipient,"A13-denied",theme)
        recipient.get_by_label("Токен доступа").fill(secrets["TOK_A_ACTIVE"])
        click(recipient,"Открыть контекст")
        expect(recipient.get_by_role("button",name="Завершить просмотр",exact=True)).to_be_visible()
        expect(recipient.get_by_role("button",name="Назад",exact=True)).to_have_count(0)
        click(recipient,"Завершить просмотр")
        heading(recipient,"Предоставленный контекст")
        expect(recipient.get_by_label("Токен доступа")).to_have_value("")
        expect(recipient.get_by_label("Токен доступа")).to_be_focused()
        expect(recipient.get_by_role("button",name="Завершить просмотр",exact=True)).to_have_count(0)
        recipient.get_by_label("Токен доступа").fill(token)
        click(recipient,"Открыть контекст"); heading(recipient,purpose)
        expect(recipient.get_by_text(latest,exact=True)).to_be_visible()
        screen(recipient,"A13",theme); reflow(recipient,width,height)
        click(recipient,"По категориям")
        expect(recipient.get_by_role("button",name="По категориям")).to_be_focused()
        expect(recipient.get_by_text(latest,exact=True)).to_be_visible()
        # Owner cannot edit while grant active. Archiving removes record from projection.
        open_claim(page,latest)
        expect(page.get_by_role("button",name="Редактировать")).to_be_disabled()
        click(page,"Архивировать")
        page.get_by_role("dialog").get_by_role("button",name="Архивировать",exact=True).click()
        expect(page.locator(".status.archived")).to_be_visible()
        click(recipient,"Обновить")
        expect(recipient.get_by_text("Нет доступных утверждений.",exact=True)).to_be_visible()
        expect(recipient.get_by_text(latest,exact=True)).to_have_count(0)
        click(page,"Доступ"); click(page,"Разрешения")
        page.locator(".card").filter(has_text=purpose).get_by_role("button",name="Открыть разрешение").click()
        heading(page,purpose); click(page,"Отозвать доступ")
        heading(page,"Отозвать доступ"); screen(page,"A11",theme); reflow(page,width,height)
        page.get_by_label("Причина отзыва (необязательно)").fill("Учебная проверка завершена")
        click(page,"Подтвердить отзыв")
        expect(page.locator(".status.revoked")).to_be_visible()
        click(recipient,"Обновить"); expect(recipient.get_by_role("alert")).to_contain_text("отозвал доступ")
        expect(recipient.get_by_text(latest,exact=True)).to_have_count(0)
        page.get_by_role("navigation",name="Разделы").get_by_role("button",name="История",exact=True).click(); heading(page,"История доступа")
        page.get_by_label("Разрешения").select_option(cid)
        heading(page,"История доступа")
        heading(page,"5 событий")
        expect(page.locator(".card").filter(has_text=purpose).get_by_role("heading",name="Доступ отозван",exact=True)).to_be_visible()
        screen(page,"A12",theme); reflow(page,width,height)
        types=[a["event_type"] for a in api.get("/api/consents/"+cid+"/audit").json()]
        assert types==["read_denied","revoked","read_allowed","read_allowed","granted"], types
        print(f"PASS {theme}: A11–A13 projection, empty projection, revoke/deny, five audit events",flush=True)

        # Lost token: explicit revoke, prefilled draft, and a distinct new grant.
        old_purpose = "Перевыпуск учебного доступа " + theme
        old_name = "Учебный ментор " + theme
        keep = api.post("/api/claims",json={"category":"goal","text":"Сохранить в составе "+theme})
        drop = api.post("/api/claims",json={"category":"context","text":"Исключить архив "+theme})
        assert keep.status_code==201 and drop.status_code==201
        keep,drop=keep.json(),drop.json()
        until=(datetime.now(timezone.utc)+timedelta(days=5)).replace(second=0,microsecond=0)
        old_response=api.post("/api/consents",json={"recipient_name":old_name,"recipient_role":"mentor",
            "purpose":old_purpose,"expires_at":until.isoformat(),"claims":[
            {"id":x["id"],"revision":x["revision"]} for x in [keep,drop]]})
        assert old_response.status_code==201
        old=old_response.json();old_token=old["consent_token"];old_id=old["id"]
        assert api.post("/api/claims/"+drop["id"]+"/archive").status_code==200
        click(page,"Доступ");click(page,"Разрешения")
        page.locator(".permission-card").filter(has_text=old_purpose).get_by_role("button",name="Открыть разрешение").click()
        heading(page,old_purpose)
        click(page,"Перевыпустить доступ");heading(page,"Перевыпустить доступ")
        screen(page,"A11-reissue",theme);reflow(page,width,height)
        click(page,"Отмена");heading(page,old_purpose)
        assert api.get("/api/consents/"+old_id).json()["effective_status"]=="active"
        click(page,"Перевыпустить доступ");heading(page,"Перевыпустить доступ")
        click(page,"Отозвать и подготовить новое");heading(page,"Предоставить доступ")
        assert api.get("/api/consents/"+old_id).json()["effective_status"]=="revoked"
        assert len([c for c in api.get("/api/consents?status=all").json() if c["purpose"]==old_purpose])==1
        recipient.get_by_label("Токен доступа").fill(old_token);click(recipient,"Открыть контекст")
        expect(recipient.get_by_role("alert")).to_contain_text("отозвал доступ")
        expect(page.get_by_label("Получатель",exact=True)).to_have_value(old_name)
        expect(page.get_by_label("Роль",exact=True)).to_have_value("mentor")
        expect(page.get_by_label("Цель предоставления")).to_have_value(old_purpose)
        expect(page.get_by_label("Доступ до")).to_have_value(until.strftime("%Y-%m-%dT%H:%M"))
        expect(page.locator(".checkbox-row input:checked")).to_have_count(1)
        expect(page.locator(".checkbox-row").filter(has_text=keep["text"]).locator("input")).to_be_checked()
        expect(page.locator(".checkbox-row").filter(has_text=drop["text"])).to_have_count(0)
        expect(page.get_by_role("alert")).to_contain_text("Недоступные утверждения исключены")
        screen(page,"A07-reissue",theme);reflow(page,width,height)
        # Resume from the historical card if the draft is abandoned.
        click(page,"Отмена");heading(page,old_purpose)
        expect(page.locator(".status.revoked").first).to_be_visible()
        click(page,"Создать на основе разрешения");heading(page,"Предоставить доступ")
        expect(page.locator(".checkbox-row input:checked")).to_have_count(1)
        click(page,"Проверить состав");heading(page,"Проверьте разрешение")
        click(page,"Предоставить доступ");heading(page,"Доступ предоставлен")
        new_token=page.locator(".token").inner_text()
        assert len(new_token)==43 and new_token!=old_token
        versions=[c for c in api.get("/api/consents?status=all").json() if c["purpose"]==old_purpose]
        assert len(versions)==2
        new=next(c for c in versions if c["id"]!=old_id)
        assert new["effective_status"]=="active"
        assert datetime.fromisoformat(new["expires_at"])==until
        assert [c["id"] for c in api.get("/api/consents/"+new["id"]).json()["claims"]]==[keep["id"]]
        assert [a["event_type"] for a in api.get("/api/consents/"+old_id+"/audit").json()]==["read_denied","revoked","granted"]
        assert [a["event_type"] for a in api.get("/api/consents/"+new["id"]+"/audit").json()]==["granted"]
        click(page,"Закрыть и открыть разрешение");click(page,"Закрыть без сохранения")
        heading(page,old_purpose)
        recipient.get_by_label("Токен доступа").fill(new_token);click(recipient,"Открыть контекст")
        heading(recipient,old_purpose)
        expect(recipient.get_by_text(keep["text"],exact=True)).to_be_visible()
        expect(recipient.get_by_text(drop["text"],exact=True)).to_have_count(0)
        # Completing a read must never revoke the grant: re-enter the exact same
        # token, without the owner issuing anything again.
        requests_before_close=len([u for u in urls if "/api/" in u])
        click(recipient,"Завершить просмотр")
        heading(recipient,"Предоставленный контекст")
        expect(recipient.get_by_label("Токен доступа")).to_have_value("")
        expect(recipient.get_by_text(keep["text"],exact=True)).to_have_count(0)
        assert len([u for u in urls if "/api/" in u])==requests_before_close
        assert api.get("/api/consents/"+new["id"]).json()["effective_status"]=="active"
        recipient.get_by_label("Токен доступа").fill(new_token)
        click(recipient,"Открыть контекст")
        heading(recipient,old_purpose)
        expect(recipient.get_by_text(keep["text"],exact=True)).to_be_visible()
        assert [a["event_type"] for a in api.get("/api/consents/"+new["id"]+"/audit").json()]==["read_allowed","read_allowed","granted"]
        print(f"PASS {theme}: same token works after completing viewing; no revoke request",flush=True)
        print(f"PASS {theme}: lost token reissue, cancel, copy, exclude archive, old token denied, new grant and audit",flush=True)

        # Isolation and in-memory session lifetime.
        page.get_by_role("button",name="Профиль Анна").click()
        click(page,"Выйти из аккаунта"); heading(page,"Войти в ORTA")
        login(page,base,"boris@orta.test",secrets["PASS_B"])
        click(page,"Мой контекст"); heading(page,"Мой контекст")
        page.get_by_label("Поиск").fill(latest)
        expect(page.get_by_text("Утверждений не найдено.",exact=True)).to_be_visible()
        b = httpx.Client(base_url=base,headers=_login(base,"boris@orta.test",secrets["PASS_B"]))
        try:
            assert b.get("/api/claims/"+claim_id).status_code==404
            assert b.get("/api/consents/"+cid).status_code==404
            assert b.get("/api/audit",params={"consent_id":cid}).json()==[]
        finally: b.close()
        page.reload(); heading(page,"Войти в ORTA")
        recipient.reload(); heading(recipient,"Предоставленный контекст")
        for p in [page,recipient]:
            assert not p.evaluate("localStorage.length || sessionStorage.length || document.cookie.length")
        assert all(u.startswith(base+"/") and all(secret not in u for secret in (token,old_token,new_token)) for u in urls)
        assert not errors
        print(f"PASS {theme}: owner isolation, reload/secret clearance, local-only requests, responsive 320–1440",flush=True)
    finally:
        api.close(); ctx.close(); recipient_ctx.close()


def main():
    check_db()
    from tests.conftest import AppProc, read_secrets
    from tests.constants import SECRETS_FILE
    OUT.mkdir(parents=True,exist_ok=True)
    admin=os.environ["TEST_ADMIN_DATABASE_URL"]
    subprocess.run([sys.executable,"-m","scripts.migrate"],
                   env={**os.environ,"ADMIN_DATABASE_URL":admin},cwd=ROOT,check=True)
    # The existing seed utility prints generated disposable credentials. Suppress
    # its stdout here, without altering the baseline utility or backend tests.
    subprocess.run([sys.executable,"-m","app.seed","--reset","--secrets-file",str(SECRETS_FILE)],
                   env={**os.environ,"APP_ENV":"test","ADMIN_DATABASE_URL":admin},
                   cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
    app=AppProc(os.environ["TEST_DATABASE_URL"],fault_injection=False)
    app.start()
    try:
        secrets=read_secrets()
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
            for width,height,theme in [(390,844,"light"),(1440,900,"dark")]:
                live(browser,app.base_url,secrets,width,height,theme)
            browser.close()
    finally:
        app.stop()


if __name__=="__main__":
    main()
