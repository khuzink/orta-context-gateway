# Context Gateway — frontend implementation, initial review branch

Baseline backend: `54b74bfa2d24ccb00f88008a6f1aa4f96eb4bd5d`. No changes to application routes, database, backend tests, environment or CSP. This is the education track (A), not the production ORTA implementation.

References:
- [Frontend UI Catalog v1.0](https://github.com/khuzink/-orta-knowledge/blob/main/20_product/CONTEXT_GATEWAY_UI_CATALOG.md)
- [Figma v1.2 / screen index](https://www.figma.com/design/LUoGFgXQKCMCYHyLlKPJCu?node-id=29-124)
- [API_CONTRACT.md](API_CONTRACT.md) and [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md)

## Implemented initial scope

- A01 login, error, loading, session expiry; owner shell profile/logout/back, responsive Day/Night following OS setting.
- A02/A03 claim lists, filter/search, read/create/edit/archive, active and linked permissions.
- A04–A06 access center and derived name+role grouping; not registered contacts.
- A07/A08 one builder with context prefill, revision and explicit confirmation; local draft, create claim, conflict recovery.
- A09 display returned token once, explicit clipboard operation, distinct closing/logout confirmation, no secret persistence.
- A10/A11 consent detail, composition/preview/history and explicit revoke.
- A12 audit events/filter/pagination; A13 independently authenticated read-only projection with refresh, denial and closure.
- Local Lucide 0.456.0 SVGs with license and upstream SHA, system Inter if installed, otherwise system-ui. Binary fonts are deliberately excluded: the frozen backend security test reads every static file as UTF-8; CSP and tests are unchanged. CSS token values follow existing Figma Day/Night; visible input and secondary-button borders use stronger token for contrast. No external runtime libraries or build.
- No demo switches or real seed credentials in HTML. Passwords and tokens never enter URLs, web storage, application logs or runtime caches. Input is represented via DOM/text nodes, not dynamic HTML. UI uses an in-memory session/epoch plus pagehide clearing and checks late responses; backend remains authoritative.

## Review gates

Use existing backend setup from README; owner at `/`, recipient at `/recipient.html`.
Use generated synthetic seed credentials only. System theme toggles Day/Night; system timezone is used when displaying dates and entering local expiration.
Standalone browser smoke: `python scripts/frontend_smoke.py` (requires Playwright and Chromium, `CHROMIUM_PATH` optional). It mocks the described API over the same-origin routes and enforces the baseline CSP. New separate CI workflow runs the smoke, while original backend CI remains intact. Mock success is not live backend integration.

Initial implementation, **not accepted or merged**. Browser screenshot and keyboard/accessibility review, exact desktop/mobile layout refinements, all non-happy-state variants (including delayed answers, logout before copying, expired/invalid token, session expiry, clipboard errors), real PostgreSQL end-to-end T1–T8 and regression results still require review. Existing Figma source layouts remain authoritative. Report results only when the relevant run completes.
