"""Who may do what: login tokens, the current login, and the three groups of actions (public, session, api).

Three logins: the owner (table `account`), the developer (`developer_access`) and the staff (`employee_access`). The pages
each one may open are in employees.py."""
import hashlib
import hmac
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

import employees
from security import read_token, sign_token
from core import ACCOUNT, AUTH_SECRET, DEVELOPER, LEGACY_ADMIN_PASSWORD, RESET_PASSWORD, db, two_step_on


SCOPED_TOKEN_SECONDS = 3600

TRUST_DAYS = 30  # a trusted device skips the code this long
UNTRUSTED_SECONDS = 86400  # on any other device the login ends after a day
UNLOCK_SECONDS = 15 * 60  # the sensitive settings stay open this long after a code


def needs_setup() -> bool:
    return not ACCOUNT.get("password_hash")


def auth_problem() -> Optional[str]:
    if not AUTH_SECRET:
        return "Login is not set up on the server: set AUTH_SECRET (32+ random characters)."
    if needs_setup() and not (LEGACY_ADMIN_PASSWORD or RESET_PASSWORD):
        return "Login is not set up on the server: set ADMIN_PASSWORD (8+ characters) for the first login."
    return None


def signing_key() -> bytes:
    basis = ACCOUNT.get("password_hash") or ("legacy:" + LEGACY_ADMIN_PASSWORD)
    material = f"charm-studio:v2:{basis}:{ACCOUNT.get('token_version', 1)}"
    return hmac.new(AUTH_SECRET.encode(), material.encode(), hashlib.sha256).digest()


def make_token(scope: str = "full", now: Optional[float] = None, *, employee=None, developer: bool = False,
               until: Optional[float] = None) -> Dict[str, Any]:
    """until: the login ends then at the latest (a device that isn't trusted, or whose 30 days are nearly over)."""
    now = time.time() if now is None else now
    who = employee["username"] if employee is not None else "developer" if developer else "owner"
    days = int(ACCOUNT.get("session_days") or 30)
    life = (min(days, TRUST_DAYS) if two_step_on(who) else days) * 86400 if scope == "full" else SCOPED_TOKEN_SECONDS
    exp = int(min(now + life, until) if until else now + life)
    claims = {"sub": "owner", "scope": scope, "iat": int(now), "exp": exp}
    if employee is not None:
        claims.update(sub="employee", username=employee["username"], version=employee["version"])
    elif developer:
        claims.update(sub="developer", version=DEVELOPER["version"])
    token = sign_token(signing_key(), claims)
    return {"token": token, "scope": scope, "expires_at": datetime.fromtimestamp(exp, timezone.utc).isoformat()}


employee_permissions = ContextVar("employee_permissions", default=None)
current_user = ContextVar("current_user", default="owner")  # "owner", "developer" or the employee's username


def user_display() -> str:
    """The name shown on team posts."""
    who = current_user.get()
    if who == "owner":
        return (ACCOUNT.get("name") or "Owner").strip()[:60]
    if who == "developer":
        return (DEVELOPER.get("name") or "Developer").strip()[:60]
    return who.split("@")[0][:60]


def permitted(key):
    permissions = employee_permissions.get()
    return permissions is None or key in permissions


async def require_session(request: Request) -> Dict[str, Any]:
    """Any valid token, whatever its scope."""
    problem = auth_problem()
    if problem:
        raise HTTPException(503, problem)
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    claims = read_token(signing_key(), token.strip()) if scheme.lower() == "bearer" and token else None
    employee_permissions.set(None)
    current_user.set("owner")
    if claims and claims.get("sub") == "employee":
        row = await db().fetchrow("SELECT username, permissions, enabled, version, hidden FROM employee_access WHERE username=$1",
                                  claims.get("username"))
        if row and row["enabled"] and claims.get("version") == row["version"]:
            hidden = employees.hidden_pages(row["hidden"], staff=True)
            employee_permissions.set(frozenset(row["permissions"]) | {f"show:{p}" for p in employees.SECTIONS if p not in hidden})
            claims["hidden"] = hidden
            current_user.set(row["username"])
            return claims
    if claims and claims.get("sub") == "developer" and DEVELOPER.get("enabled") and claims.get("version") == DEVELOPER["version"]:
        current_user.set("developer")
        claims["hidden"] = employees.hidden_pages(DEVELOPER["hidden"], staff=False)
        return claims
    if not claims or claims.get("sub") != "owner":
        raise HTTPException(401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"})
    return claims


async def require_full(request: Request, claims: Dict[str, Any] = Depends(require_session)) -> Dict[str, Any]:
    if claims.get("scope") != "full":
        raise HTTPException(403, "Finish setting up your account first.")
    if claims["sub"] == "employee":
        required = employees.ENDPOINTS.get(request.scope["endpoint"].__name__)
        if required is None or not all(permitted(key) for key in required):
            raise HTTPException(403, "Your employee account does not have access to this action.")
    name = request.scope["endpoint"].__name__
    if name in OWNER_ONLY and claims["sub"] != "owner":
        raise HTTPException(403, "Only the owner can do this.")
    if employees.refused(name, claims.get("hidden") or set()):
        raise HTTPException(403, "The owner switched this page off for your login.")
    if name in LOCKED:
        require_unlock(request, claims)
    return claims


# Only the owner: the developer's login, and how long everyone stays logged in
OWNER_ONLY = {"developer_access", "add_developer", "change_developer", "issue_developer_password", "set_developer_password", "reset_developer_code",
              "update_session_length", "direct_price_costs", "save_direct_price_costs", "import_direct_price_costs"}
# The sensitive settings: they need a code from the last 15 minutes. Shared lists other pages use (the numbers' names,
# products, colours) are not here.
LOCKED = OWNER_ONLY | {
    "employee_access", "change_employee_access", "issue_employee_password", "set_employee_password", "reset_employee_code",  # Employee access
    "update_profile", "logout_other_devices", "recent_logins", "system_status",  # Account, Security
    "add_wa_number", "update_wa_number", "delete_wa_number", "check_wa_number",  # WhatsApp numbers
    "saved_contacts_list", "saved_contacts_add", "saved_contacts_remove", "saved_contacts_import",  # Saved contacts
    "catalogue_summary", "catalogue_import",  # Catalogue
    "get_bot_rule", "save_bot_rule", "publish_order_form", "upload_gift_qr", "delete_gift_qr",  # Bot setting
}


def who_of(claims: Dict[str, Any]) -> str:
    return claims["username"] if claims["sub"] == "employee" else claims["sub"]


def _purpose_key(purpose: str) -> bytes:
    """A ticket or an unlock is signed with its own key, so it can never be used as a login."""
    return hmac.new(signing_key(), purpose.encode(), hashlib.sha256).digest()


def unlock_token(who: str, version: Any = None) -> Dict[str, Any]:
    exp = int(time.time() + UNLOCK_SECONDS)
    return {"unlock": sign_token(_purpose_key("unlock"), {"who": who, "version": version, "exp": exp}), "unlock_seconds": UNLOCK_SECONDS}


def require_unlock(request: Request, claims: Dict[str, Any]) -> None:
    who = who_of(claims)
    if not two_step_on(who):
        return  # the owner before connecting a phone; nobody else gets this far without one
    seen = read_token(_purpose_key("unlock"), request.headers.get("x-unlock", "").strip())
    if not seen or seen.get("who") != who or seen.get("version") != claims.get("version"):
        raise HTTPException(423, "Enter the 6-digit code from your phone to open this.")


# Routers: `public` needs no login, `session` accepts any valid token (account
# setup / forced password change), `api` requires a normal full-access token.
public = APIRouter(prefix="/api")
session = APIRouter(prefix="/api", dependencies=[Depends(require_session)])
api = APIRouter(prefix="/api", dependencies=[Depends(require_full)])
