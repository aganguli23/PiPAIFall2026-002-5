from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from . import auth, db, usage
import secrets

from .config import AI_CHAT, COOKIE_PATH, COOKIE_SECURE, LOGIN_REQUIRED

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Signup(BaseModel):
    email: str
    password: str
    full_name: str
    phone: str | None = None


class Login(BaseModel):
    identifier: str      # email (sellers) or username (admins)
    password: str


def _set_cookie(resp: Response, token: str):
    resp.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", secure=COOKIE_SECURE,
                    path=COOKIE_PATH, max_age=auth.SESSION_DAYS * 86400)


@router.post("/signup")
def signup(body: Signup, resp: Response, request: Request):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[-1].strip()
    if not usage.signup_ok(ip):
        raise HTTPException(429, "Too many new accounts from this network today. Please try again tomorrow.")
    email = body.email.strip().lower()
    if "@" not in email or len(body.password) < 6:
        raise HTTPException(400, "Enter a valid email and a password of at least 6 characters")
    if db.one("SELECT 1 FROM users WHERE email = %s", (email,)):
        raise HTTPException(409, "An account with that email already exists")
    user = db.run("""INSERT INTO users (email, full_name, phone, role, password_hash)
                     VALUES (%s, %s, %s, 'seller', %s) RETURNING id, email, full_name, role""",
                  (email, body.full_name.strip(), body.phone, auth.hash_password(body.password)))
    _set_cookie(resp, auth.new_session(user["id"]))
    return user


@router.post("/login")
def login(body: Login, resp: Response):
    ident = body.identifier.strip().lower()
    user = db.one("SELECT * FROM users WHERE lower(email) = %s OR lower(username) = %s", (ident, ident))
    if not user or not auth.check_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Wrong email/username or password")
    _set_cookie(resp, auth.new_session(user["id"]))
    return {k: user[k] for k in ("id", "username", "email", "full_name", "role")}


@router.post("/logout")
def logout(resp: Response, lotwise_session: str | None = Cookie(default=None)):
    if lotwise_session:
        db.run("DELETE FROM sessions WHERE token = %s", (lotwise_session,))
    resp.delete_cookie(auth.COOKIE, path=COOKIE_PATH)
    return {"ok": True}


@router.get("/me")
def me(resp: Response, lotwise_session: str | None = Cookie(default=None)):
    """The signed-in user. While sign-in is off (LOGIN_REQUIRED=0) a browser with no session gets a guest seller account
    and a cookie, so valuations still belong to someone and "My valuations" works per browser."""
    user = auth.user_for_token(lotwise_session)
    if not user:
        if LOGIN_REQUIRED:
            raise HTTPException(401, "Not signed in")
        g = db.run("""INSERT INTO users (full_name, role, password_hash) VALUES ('Guest', 'seller', %s) RETURNING id""",
                   (auth.hash_password(secrets.token_urlsafe(24)),))
        token = auth.new_session(g["id"])
        _set_cookie(resp, token)
        user = auth.user_for_token(token)
    return {**user, "guest": user["role"] == "seller" and not user.get("email"),
            "features": {"login_required": LOGIN_REQUIRED, "ai_chat": AI_CHAT}}
