"""Browser security headers on every API response.

The API returns JSON, so its Content-Security-Policy forbids everything: if a
response is ever rendered as a page (an error, a mistaken content type), no
script, style or frame can run from it. HTML pages we serve ourselves (the
test checkout) set their own, looser policy, which this middleware keeps.
"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# Swagger UI and ReDoc load their scripts from a CDN; leave them alone.
DOC_PATHS = ("/docs", "/redoc")
HSTS = "max-age=63072000; includeSubDomains"  # two years; only sent over HTTPS deployments


def add_security_headers(app: FastAPI, *, hsts: bool) -> None:
    @app.middleware("http")
    async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if not request.url.path.startswith(DOC_PATHS):
            headers.setdefault("Content-Security-Policy", API_CSP)
        if hsts:
            headers.setdefault("Strict-Transport-Security", HSTS)
        return response
