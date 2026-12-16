"""Standalone UI smoke test using Chromium + Playwright, deterministic mock HTTP API.
Does not exercise the database or replace backend regression/integration tests.
Run: python scripts/frontend_smoke.py (requires Python playwright + Chromium).
"""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from datetime import datetime, timedelta, timezone
import json, os, re
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
CSP="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'"
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
    def do_GET(self):
        if self.path=='/': self.path='/static/index.html'
        elif self.path=='/recipient.html': self.path='/static/recipient.html'
        super().do_GET()
    def end_headers(self):
        self.send_header("Content-Security-Policy",CSP)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        super().end_headers()
    def log_message(self,*_): pass

NOW=datetime.now(timezone.utc).isoformat()
FUTURE=(datetime.now(timezone.utc)+timedelta(days=10)).isoformat()
CLAIM="00000000-0000-4000-8000-000000000001"
CREATED="00000000-0000-4000-8000-000000000002"
CONSENT="00000000-0000-4000-8000-000000000003"
USER={"id":"00000000-0000-4000-8000-000000000004","email":"anna@orta.test","display_name":"Анна"}
TOKEN="synthetic-smoke-consent-not-a-real-token"
JWT="synthetic-smoke-owner-not-a-real-jwt"

def claim(id,text,category="goal"):
    return dict(id=id,owner_id=USER["id"],text=text,category=category,status="active",revision=1,created_at=NOW,updated_at=NOW,archived_at=None,active_consent_count=0,active_consents=[])

class Fixture:
    def __init__(self):
        self.claims={CLAIM:claim(CLAIM,"Хочу читать <img src=x onerror=alert(1)>")}
        self.consents={}; self.events=[]; self.requests=[]
        self.fail_issue=False; self.conflict_issue=False; self.deny_refresh=False
    def route(self,route):
        req=route.request;url=urlsplit(req.url);p=url.path;method=req.method
        self.requests.append((p,method,req.headers.get("authorization")))
        def reply(data,status=200):
            route.fulfill(status=status,json=data,headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer","Content-Security-Policy":CSP})
        def err(code,status): reply({"error":{"code":code,"message":"error","details":{}}},status)
        def evt(kind):
            self.events.insert(0,dict(id=len(self.events)+1,consent_id=CONSENT,actor_type="owner" if kind in ["granted","revoked"] else "recipient",actor_id=None,event_type=kind,details={},created_at=NOW))
        body=req.post_data_json if method in ["POST","PATCH"] and req.post_data else {}
        if p=="/api/auth/login":
            if body.get("password")!="test-password": return err("invalid_credentials",401)
            return reply({"token":JWT,"token_type":"bearer","user":USER})
        if p=="/api/projection":
            if req.headers.get("authorization")!="Bearer "+TOKEN:return reply({"status":"invalid_token","records":[]},401)
            c=self.consents.get(CONSENT)
            if not c or c["status"]=="revoked" or self.deny_refresh:
                evt("read_denied")
                return reply({"status":"permission_revoked","records":[]},403)
            evt("read_allowed")
            return reply({"schema":"orta.projection.v1","status":"ok","consent":{k:c[k] for k in ["recipient_name","recipient_role","purpose","expires_at"]},"records":[{"claim_id":x["id"],"category":x["category"],"text":x["text"]} for x in c["claims"] if self.claims[x["id"]]["status"]=="active"],"boundaries":["Только тестовые данные."]})
        if req.headers.get("authorization")!="Bearer "+JWT: return err("unauthorized",401)
        if p=="/api/claims" and method=="GET":
            st=parse_qs(url.query).get("status",["active"])[0];return reply([x for x in self.claims.values() if st=="all" or x["status"]==st])
        if p=="/api/claims" and method=="POST":
            self.claims[CREATED]=claim(CREATED,body["text"],body["category"]);return reply(self.claims[CREATED],201)
        if p.startswith("/api/claims/"):
            parts=p.split("/");c=self.claims[parts[3]]
            if len(parts)>4 and parts[4]=="consents":return reply([])
            if len(parts)>4 and parts[4]=="archive":c["status"]="archived";return reply(c)
            if method=="PATCH":c.update(body);c["revision"]+=1
            return reply(c)
        if p=="/api/consents" and method=="GET": return reply(list(self.consents.values()))
        if p=="/api/consents" and method=="POST":
            if self.fail_issue:return err("internal_error",500)
            if self.conflict_issue:
                self.conflict_issue=False;self.claims[CLAIM]["revision"]+=1;self.claims[CLAIM]["text"]="Актуальный текст";return err("claim_revision_mismatch",409)
            c={k:body[k] for k in ["recipient_name","recipient_role","purpose","expires_at"]}
            c.update(id=CONSENT,owner_id=USER["id"],created_at=NOW,status="active",effective_status="active",revoked_at=None,revoke_reason=None,claims=[dict(self.claims[x["id"]]) for x in body["claims"]])
            self.consents[CONSENT]=c;evt("granted");return reply({**c,"consent_token":TOKEN},201)
        if p.startswith("/api/consents/"):
            c=self.consents[CONSENT]
            if p.endswith("/projection-preview"):return reply({"status":"ok","active":True,"deny_reason":None,"claims":[{"claim_id":x["id"],"category":x["category"],"text":x["text"]} for x in c["claims"]]})
            if p.endswith("/audit"):return reply(self.events)
            if p.endswith("/revoke"):
                c.update(status="revoked",effective_status="revoked",revoked_at=NOW,revoke_reason=body.get("reason"));evt("revoked");return reply({"id":CONSENT,"status":"revoked","revoked_at":NOW,"already_revoked":False})
            return reply(c)
        if p=="/api/audit":return reply(self.events)
        if p=="/api/me":return reply(USER)
        return err("not_found",404)

def wait_heading(page,name):expect(page.get_by_role("heading",name=name,exact=True)).to_be_visible()
def click(page,name):page.get_by_role("button",name=name,exact=True).click()
def login(page,base):
    page.goto(base);page.get_by_label("E-mail").fill("anna@orta.test");page.get_by_label("Пароль",exact=True).fill("wrong")
    click(page,"Войти");expect(page.get_by_role("alert")).to_contain_text("Неверный e-mail или пароль")
    page.get_by_label("Пароль",exact=True).fill("test-password");click(page,"Войти");wait_heading(page,"Доступ")

def smoke():
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"),headless=True,args=["--no-sandbox"])
            for width,height,theme in [(390,844,"light"),(1440,900,"dark")]:
                fx=Fixture();ctx=browser.new_context(viewport={"width":width,"height":height},color_scheme=theme)
                ctx.route("**/api/**",fx.route)
                errors=[];page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base);page.screenshot(path=f"/tmp/orta-login-{theme}.png")
                login(page,base)
                click(page,"Мой контекст");wait_heading(page,"Мой контекст")
                expect(page.get_by_text("Хочу читать <img src=x onerror=alert(1)>",exact=True)).to_be_visible()
                assert page.locator("img[src=x]").count()==0
                page.screenshot(path=f"/tmp/orta-claims-{theme}.png")
                click(page,"Создать утверждение");page.get_by_label("Текст утверждения").fill("Тестовое утверждение");click(page,"Сохранить")
                wait_heading(page,"Утверждение");expect(page.get_by_text("Тестовое утверждение",exact=True)).to_be_visible()
                click(page,"Редактировать");page.get_by_label("Текст утверждения").fill("Новая редакция");click(page,"Сохранить")
                expect(page.get_by_text("Новая редакция",exact=True)).to_be_visible()
                click(page,"Архивировать");page.get_by_role("dialog").get_by_role("button",name="Архивировать").click();expect(page.get_by_text("В архиве",exact=True)).to_be_visible()
                click(page,"Доступ");click(page,"Новое разрешение")
                page.get_by_label("Получатель",exact=True).fill("Мария Л.");page.get_by_label("Цель предоставления").fill("Подготовка к сессии")
                page.get_by_label("Доступ до").fill((datetime.now()+timedelta(days=10)).strftime("%Y-%m-%dT%H:%M"))
                page.get_by_role("checkbox").first.check()
                page.screenshot(path=f"/tmp/orta-builder-{theme}.png")
                click(page,"Проверить состав");wait_heading(page,"Проверьте разрешение")
                click(page,"Вернуться к редактированию");expect(page.get_by_label("Получатель",exact=True)).to_have_value("Мария Л.")
                click(page,"Проверить состав");fx.conflict_issue=True;click(page,"Предоставить доступ")
                wait_heading(page,"Предоставить доступ");expect(page.get_by_text("Актуальный текст",exact=True)).to_be_visible()
                click(page,"Проверить состав");fx.fail_issue=True;click(page,"Предоставить доступ")
                expect(page.get_by_role("alert")).to_contain_text("Не удалось подтвердить сохранение данных")
                assert sum(1 for x in fx.requests if x[:2]==("/api/consents","POST"))==2
                click(page,"Проверить список");wait_heading(page,"Доступ");click(page,"Вернуться к форме");wait_heading(page,"Проверьте разрешение")
                fx.fail_issue=False;click(page,"Предоставить доступ");wait_heading(page,"Доступ предоставлен");expect(page.get_by_text(TOKEN,exact=True)).to_be_visible()
                page.screenshot(path=f"/tmp/orta-token-{theme}.png")
                click(page,"Закрыть и открыть разрешение");wait_heading(page,"Закрыть без сохранения токена?")
                click(page,"Вернуться к токену");expect(page.get_by_text(TOKEN,exact=True)).to_be_visible()
                click(page,"Закрыть и открыть разрешение");click(page,"Закрыть без сохранения")
                wait_heading(page,"Подготовка к сессии");expect(page.get_by_text(TOKEN,exact=True)).to_have_count(0)
                click(page,"Предпросмотр");wait_heading(page,"Доступно сейчас · 1");assert len(fx.events)==1
                recipient=ctx.new_page();recipient.on("pageerror",lambda e:errors.append(str(e)))
                recipient.goto(base+"/recipient.html");recipient.get_by_label("Токен доступа").fill("wrong");click(recipient,"Открыть контекст")
                expect(recipient.get_by_role("alert")).to_contain_text("Неверный токен")
                recipient.get_by_label("Токен доступа").fill(TOKEN);click(recipient,"Открыть контекст");wait_heading(recipient,"Подготовка к сессии")
                expect(recipient.get_by_text("Актуальный текст",exact=True)).to_be_visible();recipient.screenshot(path=f"/tmp/orta-recipient-{theme}.png")
                click(recipient,"По категориям");expect(recipient.get_by_text("Актуальный текст",exact=True)).to_be_visible()
                click(page,"Отозвать доступ");page.get_by_label("Причина отзыва (необязательно)").fill("Тест");click(page,"Подтвердить отзыв")
                expect(page.locator(".status.revoked")).to_have_text("Отозвано")
                click(recipient,"Обновить");expect(recipient.get_by_role("alert")).to_contain_text("отозвал доступ")
                expect(recipient.get_by_text("Актуальный текст",exact=True)).to_have_count(0)
                click(page,"К списку разрешений");click(page,"История");wait_heading(page,"История доступа")
                page.get_by_role("button",name=re.compile("Профиль")).click();click(page,"Выйти из аккаунта");wait_heading(page,"Войти в ORTA")
                assert not page.evaluate("localStorage.length || sessionStorage.length")
                assert TOKEN not in page.url and JWT not in page.url
                assert all(x[2]!="Bearer "+JWT for x in fx.requests if x[0]=="/api/projection")
                assert not errors,errors
                print(f"PASS {width}x{height} {theme}: login, CRUD, issue conflict/unknown, token guard, preview, recipient denial, revoke, audit, logout")
                ctx.close()
            browser.close()
    finally: server.shutdown()

if __name__=="__main__": smoke()
