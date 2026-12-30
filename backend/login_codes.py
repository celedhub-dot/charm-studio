"""The second step of a login: the code from the phone, backup codes, and devices that are trusted."""
import time
from typing import Any, Dict, List

from fastapi import HTTPException, Request

from security import keyed_hash, new_reset_token, plain_code, sha256_hex, sign_token, totp_match
from core import AUTH_SECRET, DEVELOPER, TWO_STEP, db, secret_box, two_step_on
from logins import TRUST_DAYS, UNTRUSTED_SECONDS, _purpose_key, make_token, unlock_token
from login_guard import _LOGIN_WINDOW_S, _recent, client_ip, record_login, who_label
from login_mail import alert_owner


TICKET_SECONDS = 5 * 60  # between the right password and the code
_CODE_MAX_FAILS = 5  # wrong codes in 15 minutes from one address
_CODE_MAX_ALL = 20  # and for one person from everywhere
_code_tries: Dict[str, List[float]] = {}


async def after_password(request: Request, who: str, employee, method: str = "password", device: str = "") -> Dict[str, Any]:
    """The password was right: let them in, or ask for the code, or have them connect a phone first."""
    is_dev = who == "developer"
    if two_step_on(who):
        until = await db().fetchval("SELECT expires_at FROM trusted_devices WHERE token_hash=$1 AND who=$2 AND expires_at > now()",
                                    sha256_hex(device), who) if device else None
        if until:
            await record_login(request, method, True, who)
            return make_token(employee=employee, developer=is_dev, until=until.timestamp())
        await record_login(request, "password_step", True, who)
        version = employee["version"] if employee is not None else DEVELOPER["version"] if is_dev else None
        return {"step": "code", "ticket": sign_token(_purpose_key("ticket"),
                                                     {"who": who, "version": version, "exp": int(time.time() + TICKET_SECONDS)})}
    await record_login(request, method, True, who)
    if who == "owner" and not (TWO_STEP.get(who) or {}).get("required"):
        return make_token()  # until the owner has connected a phone, their login works as before
    return make_token("enroll", employee=employee, developer=is_dev)


async def person(who: str):
    """The employee's row (None for the owner and the developer) and the version their logins carry."""
    if who == "owner":
        return None, None
    if who == "developer":
        return None, DEVELOPER["version"] if DEVELOPER.get("enabled") else -1
    row = await db().fetchrow("SELECT * FROM employee_access WHERE username=$1 AND enabled", who)
    return row, row["version"] if row else -1


def count_code_try(who: str, ip: str) -> None:
    """Counted before the code is looked at, so many guesses at the same moment can't slip through."""
    if len(_recent(_code_tries, f"{who}|{ip}", _LOGIN_WINDOW_S)) >= _CODE_MAX_FAILS or len(_recent(_code_tries, who, _LOGIN_WINDOW_S)) >= _CODE_MAX_ALL:
        raise HTTPException(429, "Too many wrong codes. Try again in 15 minutes.")
    for key in (f"{who}|{ip}", who):
        _code_tries.setdefault(key, []).append(time.time())


def forget_code_tries(who: str, ip: str) -> None:
    mine = len(_code_tries.pop(f"{who}|{ip}", []))
    _code_tries[who] = _code_tries.get(who, [])[:-mine or None]


def two_step_secret(who: str, field: str = "secret_enc") -> str:
    try:
        return secret_box.decrypt((TWO_STEP.get(who) or {}).get(field) or "")
    except ValueError:
        raise HTTPException(400, "Start again: connect your phone from the beginning." if field == "pending_enc"
                            else "The phone code can't be checked (was AUTH_SECRET changed on the server?).")


async def accept_code(request: Request, who: str, code: str) -> None:
    """Right 6-digit code or backup code, each only once; otherwise an error."""
    ip = client_ip(request)
    count_code_try(who, ip)
    code = plain_code(code)
    if len(code) == 6 and code.isdigit():
        counter = totp_match(two_step_secret(who), code)
        if counter is not None:
            if not await db().fetchval("UPDATE two_step SET last_counter=$2 WHERE who=$1 AND last_counter<$2 RETURNING 1", who, counter):
                forget_code_tries(who, ip)
                raise HTTPException(400, "That code was already used. Wait for the next one (up to 30 seconds).")
            forget_code_tries(who, ip)
            return
    elif len(code) == 10:
        row = await db().fetchrow("UPDATE two_step SET backup_hashes=array_remove(backup_hashes,$2) WHERE who=$1 AND $2=ANY(backup_hashes) "
                                  "RETURNING *", who, keyed_hash(AUTH_SECRET, "backup:" + who, code))
        if row:
            TWO_STEP[who] = dict(row)
            forget_code_tries(who, ip)
            await record_login(request, "backup_code", True, who)
            await alert_owner(request, f"A backup code was used for the {who_label(who)} login ({len(row['backup_hashes'])} left)")
            return
    await record_login(request, "code", False, who)
    raise HTTPException(400, "Wrong code. Type the 6 digits shown in your authenticator app now, or one of your backup codes.")


async def trust_device(who: str) -> str:
    device = new_reset_token()
    await db().execute("DELETE FROM trusted_devices WHERE expires_at < now()")
    await db().execute("INSERT INTO trusted_devices (token_hash, who, expires_at) VALUES ($1,$2,now() + make_interval(days => $3))",
                       sha256_hex(device), who, TRUST_DAYS)
    return device


async def let_in(who: str, employee, trust: bool) -> Dict[str, Any]:
    """After a right code: the login, 15 minutes of open settings and, if they ticked it, this device's key."""
    version = employee["version"] if employee is not None else DEVELOPER["version"] if who == "developer" else None
    out = make_token(employee=employee, developer=who == "developer", until=None if trust else time.time() + UNTRUSTED_SECONDS)
    out.update(unlock_token(who, version))
    if trust:
        out["device"] = await trust_device(who)
    return out
