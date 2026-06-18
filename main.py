"""
Development-only Google OAuth 2.0 demo (Authorization Code Flow).

Flow:
  /                 -> login page with "Login with Google" button
  /auth/login       -> builds consent URL from config.json scopes, redirects to Google
  /auth/callback    -> exchanges code for tokens, stores them in Firestore,
                       shows a debug view of the tokens, then on to /success
  /success          -> success page with a GIF

WARNING: This is for LOCAL DEVELOPMENT / TESTING ONLY.
It displays raw tokens in the browser and stores them unencrypted in Firestore.
Never do either of those things in production.
"""

import json
import os
import secrets
import urllib.parse

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

load_dotenv()

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
CONFIG_PATH = os.environ.get("CONFIG_PATH", "config.json")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    _config = json.load(f)

SCOPES: list[str] = _config["scopes"]
SUCCESS_GIF_URL: str = _config.get(
    "success_gif_url",
    "https://media.giphy.com/media/3oEjI6SIIHBdRxXI40/giphy.gif",
)

CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
REDIRECT_URI = os.environ.get("REDIRECT_URI", "http://localhost:8000/auth/callback")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

if not CLIENT_ID or not CLIENT_SECRET:
    raise RuntimeError(
        "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set "
        "(see .env.example)."
    )

# --------------------------------------------------------------------------- #
# Firebase / Firestore (optional in dev — app still runs if not configured)
# --------------------------------------------------------------------------- #
db = None
try:
    import firebase_admin
    from firebase_admin import credentials, firestore

    cred_path = os.environ.get("FIREBASE_CREDENTIALS", "serviceAccountKey.json")
    if os.path.exists(cred_path):
        if not firebase_admin._apps:  # avoid double-init on reload
            firebase_admin.initialize_app(credentials.Certificate(cred_path))
        db = firestore.client()
        print(f"[firebase] Firestore connected using {cred_path}")
    else:
        print(
            f"[firebase] No credentials at '{cred_path}'. "
            "Token storage will be skipped (dev mode)."
        )
except Exception as exc:  # noqa: BLE001 - dev convenience
    print(f"[firebase] init failed ({exc}); token storage disabled.")

# --------------------------------------------------------------------------- #
# App + in-memory CSRF state store (fine for single-process dev only)
# --------------------------------------------------------------------------- #
app = FastAPI(title="Google OAuth Dev Demo")
_pending_states: set[str] = set()


def _html_page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      max-width: 720px; margin: 4rem auto; padding: 0 1.25rem; line-height: 1.5;
    }}
    h1 {{ font-size: 1.5rem; }}
    .btn {{
      display: inline-flex; align-items: center; gap: .5rem;
      background: #1a73e8; color: #fff; text-decoration: none;
      padding: .7rem 1.1rem; border-radius: 8px; font-weight: 600;
    }}
    .btn:hover {{ background: #1659c0; }}
    pre {{
      background: #11161c; color: #d6deeb; padding: 1rem; border-radius: 8px;
      overflow-x: auto; font-size: .85rem;
    }}
    .warn {{
      background: #fff4e5; border: 1px solid #f0c36d; color: #6b4e00;
      padding: .75rem 1rem; border-radius: 8px; font-size: .9rem;
    }}
    .muted {{ color: #888; font-size: .85rem; }}
    img {{ max-width: 100%; border-radius: 12px; }}
  </style>
</head>
<body>{body}</body>
</html>"""


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
def index() -> str:
    scope_list = "".join(f"<li><code>{s}</code></li>" for s in SCOPES)
    body = f"""
      <h1>Google OAuth 2.0 — Dev Demo</h1>
      <p>Authorization Code Flow. Scopes loaded from <code>config.json</code>:</p>
      <ul>{scope_list}</ul>
      <p><a class="btn" href="/auth/login">Login with Google</a></p>
      <p class="muted">Redirect URI: <code>{REDIRECT_URI}</code></p>
    """
    return _html_page("OAuth Dev Demo", body)


@app.get("/auth/login")
def auth_login() -> RedirectResponse:
    """Build the Google consent URL and redirect the user to it."""
    state = secrets.token_urlsafe(24)
    _pending_states.add(state)

    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "access_type": "offline",   # ask for a refresh token
        "prompt": "consent",        # force consent so refresh_token is returned
        "include_granted_scopes": "true",
    }
    url = f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"
    return RedirectResponse(url)


@app.get("/auth/callback", response_class=HTMLResponse)
async def auth_callback(request: Request) -> HTMLResponse:
    """Handle Google's redirect: validate state, exchange code for tokens."""
    error = request.query_params.get("error")
    if error:
        raise HTTPException(status_code=400, detail=f"OAuth error: {error}")

    code = request.query_params.get("code")
    state = request.query_params.get("state")

    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code.")
    if not state or state not in _pending_states:
        raise HTTPException(status_code=400, detail="Invalid or missing state (CSRF).")
    _pending_states.discard(state)

    # Exchange the authorization code for tokens.
    data = {
        "code": code,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(GOOGLE_TOKEN_URL, data=data)

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Token exchange failed: {resp.status_code} {resp.text}",
        )

    tokens = resp.json()
    print("[oauth] tokens received:", json.dumps(tokens, indent=2))  # server log

    # Store in Firestore (dev/testing only).
    stored_msg = "Firestore not configured — storage skipped."
    if db is not None:
        try:
            doc_ref = db.collection("oauth_tokens").document()
            doc_ref.set(
                {
                    "tokens": tokens,
                    "scopes": SCOPES,
                    "created_at": firestore.SERVER_TIMESTAMP,
                }
            )
            stored_msg = f"Stored in Firestore: oauth_tokens/{doc_ref.id}"
        except Exception as exc:  # noqa: BLE001
            stored_msg = f"Firestore write failed: {exc}"

    pretty = json.dumps(tokens, indent=2)
    gif = urllib.parse.quote(SUCCESS_GIF_URL, safe="")
    body = f"""
      <h1>Tokens received ✅</h1>
      <div class="warn">Dev/debug view — never expose raw tokens like this in production.</div>
      <pre>{pretty}</pre>
      <p class="muted">{stored_msg}</p>
      <p><a class="btn" href="/success?gif={gif}">Continue to success page →</a></p>
      <script>setTimeout(() => {{ /* auto-continue after 5s */
        window.location.href = "/success?gif={gif}";
      }}, 5000);</script>
    """
    return HTMLResponse(_html_page("Tokens (debug)", body))


@app.get("/success", response_class=HTMLResponse)
def success(gif: str | None = None) -> HTMLResponse:
    gif_url = gif or SUCCESS_GIF_URL
    body = f"""
      <h1>You're logged in 🎉</h1>
      <img src="{gif_url}" alt="success gif" />
      <p class="muted">GIF URL: <code>{gif_url}</code></p>
      <p><a href="/">Back to start</a></p>
    """
    return HTMLResponse(_html_page("Success", body))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
