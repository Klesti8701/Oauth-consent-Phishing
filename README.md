# Google OAuth 2.0 Dev Demo (FastAPI + Firestore)

A minimal local app that runs the Authorization Code Flow, exchanges the code
for tokens, shows them for debugging, stores them in Firestore, and lands on a
success page with a GIF.

> ⚠️ **Development only.** It displays raw tokens in the browser and stores them
> unencrypted in Firestore. Don't do either in production.

## Files
- `config.json` — OAuth scopes (and the success GIF URL) are read from here.
- `main.py` — the FastAPI app and all routes.
- `.env.example` — copy to `.env` and fill in your credentials.
- `requirements.txt` — dependencies.

## 1. Install
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure Google OAuth
1. Google Cloud Console → **APIs & Services → Credentials**.
2. Create an **OAuth 2.0 Client ID** (type: *Web application*).
3. Add Authorized redirect URI: `http://localhost:8000/auth/callback`
4. Copy the Client ID + Secret into `.env` (copy `.env.example` first).

## 3. (Optional) Firebase
1. Firebase Console → Project settings → **Service accounts** → *Generate new
   private key*. Save it as `serviceAccountKey.json` next to `main.py`.
2. If you skip this, the app still runs — it just logs "storage skipped".

## 4. Edit scopes
Change `config.json` to request whatever scopes you need:
```json
{
  "scopes": [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile"
  ]
}
```

## 5. Run
```bash
python main.py
# or: uvicorn main:app --reload --port 8000
```
Open http://localhost:8000 and click **Login with Google**.

## Route map
| Route             | Purpose                                                        |
|-------------------|----------------------------------------------------------------|
| `/`               | Login page                                                     |
| `/auth/login`     | Builds consent URL from `config.json`, redirects to Google     |
| `/auth/callback`  | Validates `state`, exchanges code → tokens, stores, debug view |
| `/success`        | Success page with GIF                                          |

## Notes
- CSRF `state` is kept in an in-memory set — fine for a single-process dev run,
  not for production or multi-worker deploys.
- `access_type=offline` + `prompt=consent` are set so Google returns a
  `refresh_token`.
