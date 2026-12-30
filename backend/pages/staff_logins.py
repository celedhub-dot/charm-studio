"""Settings > Employee access and Developer: their logins, passwords, phone codes, and which pages they see."""
import json
import secrets
from typing import Any, Dict, List

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

import employees
from security import hash_password
from core import DEVELOPER, db, now_utc, two_step_on, update_developer
from logins import api, current_user
from login_guard import check_new_password, clean_email, clean_name, forget_phone, record_login, who_label
from login_mail import alert_owner


class DeveloperIn(BaseModel):
    name: str
    email: str
    password: str = ""  # chosen by the owner; empty: a temporary one is made and shown once


class SetPasswordIn(BaseModel):
    password: str
    must_change: bool = False


@api.get("/employee")
async def employee_access():
    row = await db().fetchrow("SELECT username, enabled, permissions, hidden, password_hash <> '' AS initialized "
                              "FROM employee_access WHERE username=$1", employees.USERNAME)
    return {**dict(row), "options": employees.PERMISSIONS, "two_step": two_step_on(employees.USERNAME),
            "hidden": sorted(employees.hidden_pages(row["hidden"], staff=True)), **page_switches(staff=True)}


def page_switches(staff: bool) -> Dict[str, Any]:
    return {"pages": employees.PAGES,
            "settings_pages": {k: v for k, v in employees.SETTINGS_PAGES.items() if not (staff and k in employees.NOT_FOR_STAFF)}}


def switched(saved, staff: bool, key: str, on: bool) -> List[str]:
    """The pages that are off after switching one on or off. key: "show:<page>" """
    page = key[5:]
    if page not in employees.SECTIONS or (staff and page in employees.NOT_FOR_STAFF):
        raise HTTPException(400, "Unknown page")
    hidden = employees.hidden_pages(saved, staff)
    return sorted(hidden - {page} if on else hidden | {page})


class EmployeeChange(BaseModel):
    key: str
    enabled: bool


@api.patch("/employee")
async def change_employee_access(payload: EmployeeChange, request: Request):
    if payload.key == "enabled":
        await db().execute("UPDATE employee_access SET enabled=$1, version=version+1 "
                           "WHERE username=$2 AND enabled<>$1", payload.enabled, employees.USERNAME)
        await record_login(request, "staff_on" if payload.enabled else "staff_off", True, current_user.get())
        await alert_owner(request, f"The Staff login was switched {'on' if payload.enabled else 'off'} by the {who_label(current_user.get())}")
    elif payload.key.startswith("show:"):
        async with db().acquire() as conn, conn.transaction():
            saved = await conn.fetchval("SELECT hidden FROM employee_access WHERE username=$1 FOR UPDATE", employees.USERNAME)
            await conn.execute("UPDATE employee_access SET hidden=$1 WHERE username=$2",
                               switched(saved, True, payload.key, payload.enabled), employees.USERNAME)
    elif payload.key in employees.PERMISSIONS:
        await db().execute("UPDATE employee_access SET permissions=CASE WHEN $1 THEN "
                           "array_append(array_remove(permissions,$2),$2) ELSE array_remove(permissions,$2) END "
                           "WHERE username=$3", payload.enabled, payload.key, employees.USERNAME)
    else:
        raise HTTPException(400, "Unknown permission")
    return await employee_access()


@api.post("/employee/temporary-password")
async def issue_employee_password(request: Request):
    temporary = secrets.token_urlsafe(20)
    await db().execute("UPDATE employee_access SET password_hash=$1, must_change=true, version=version+1 "
                       "WHERE username=$2", hash_password(temporary), employees.USERNAME)
    await db().execute("DELETE FROM trusted_devices WHERE who=$1", employees.USERNAME)
    await record_login(request, "staff_password", True, current_user.get())
    await alert_owner(request, f"A new temporary Staff password was made by the {who_label(current_user.get())}")
    return Response(content=json.dumps({"password": temporary}), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@api.post("/employee/password")
async def set_employee_password(payload: SetPasswordIn, request: Request):
    """The owner chooses the staff password. Everyone on the old one is logged out."""
    check_new_password(payload.password, employees.USERNAME)
    await db().execute("UPDATE employee_access SET password_hash=$1, must_change=$2, version=version+1 WHERE username=$3",
                       hash_password(payload.password), payload.must_change, employees.USERNAME)
    await db().execute("DELETE FROM trusted_devices WHERE who=$1", employees.USERNAME)
    await record_login(request, "staff_password", True, current_user.get())
    await alert_owner(request, f"The Staff password was set by the {who_label(current_user.get())}")
    return await employee_access()


@api.post("/employee/reset-code")
async def reset_employee_code(request: Request):
    """Staff lost their phone: they connect a new one at the next login."""
    await forget_phone(employees.USERNAME)
    await record_login(request, "staff_code_reset", True, current_user.get())
    await alert_owner(request, f"The Staff phone code was reset by the {who_label(current_user.get())}")
    return await employee_access()


@api.get("/developer")
async def developer_access():
    if not DEVELOPER:
        return {"exists": False}
    return {"exists": True, "name": DEVELOPER["name"], "email": DEVELOPER["email"], "enabled": DEVELOPER["enabled"],
            "must_change": DEVELOPER["must_change"], "two_step": two_step_on("developer"),
            "hidden": sorted(employees.hidden_pages(DEVELOPER["hidden"], staff=False)), **page_switches(staff=False)}


def _new_password_answer(temporary: str) -> JSONResponse:
    return JSONResponse({"password": temporary}, headers={"Cache-Control": "no-store"})


@api.post("/developer")
async def add_developer(payload: DeveloperIn, request: Request):
    """Add the developer's login. The temporary password is shown once; they choose their own at the first login."""
    if not two_step_on("owner"):
        raise HTTPException(409, "Connect your own phone first (Settings, Account). Then add the developer.")
    if DEVELOPER:
        raise HTTPException(409, "There is already a developer login.")
    name, email = clean_name(payload.name), clean_email(payload.email, for_developer=True)
    if payload.password:
        check_new_password(payload.password, email)
    temporary = "" if payload.password else secrets.token_urlsafe(20)
    row = await db().fetchrow("INSERT INTO developer_access (name, email, password_hash, must_change) VALUES ($1,$2,$3,$4) "
                              "ON CONFLICT DO NOTHING RETURNING *",
                              name, email, hash_password(payload.password or temporary), bool(temporary))
    if not row:
        raise HTTPException(409, "There is already a developer login.")
    DEVELOPER.update(dict(row))
    await record_login(request, "developer_added", True)
    await alert_owner(request, "A Developer login was added")
    return _new_password_answer(temporary)


@api.patch("/developer")
async def change_developer(payload: EmployeeChange, request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    if payload.key.startswith("show:"):  # they stay logged in; the page is simply on or off from now
        row = await db().fetchrow("UPDATE developer_access SET hidden=$1 WHERE id=1 RETURNING *",
                                  switched(DEVELOPER["hidden"], False, payload.key, payload.enabled))
        DEVELOPER.update(dict(row))
        return await developer_access()
    if payload.key != "enabled":
        raise HTTPException(400, "Unknown setting")
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(enabled=payload.enabled)
    await record_login(request, "developer_on" if payload.enabled else "developer_off", True)
    await alert_owner(request, f"The Developer login was switched {'on' if payload.enabled else 'off'}")
    return await developer_access()


@api.post("/developer/temporary-password")
async def issue_developer_password(request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    temporary = secrets.token_urlsafe(20)
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(password_hash=hash_password(temporary), must_change=True)
    await record_login(request, "developer_password", True)
    await alert_owner(request, "A new temporary Developer password was made")
    return _new_password_answer(temporary)


@api.post("/developer/password")
async def set_developer_password(payload: SetPasswordIn, request: Request):
    """The owner chooses the developer's password. The developer is logged out everywhere."""
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    check_new_password(payload.password, DEVELOPER["email"])
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(password_hash=hash_password(payload.password), must_change=payload.must_change, password_changed_at=now_utc())
    await record_login(request, "developer_password", True)
    await alert_owner(request, "The Developer's password was set by the Owner")
    return await developer_access()


@api.post("/developer/reset-code")
async def reset_developer_code(request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    await forget_phone("developer")
    await record_login(request, "developer_code_reset", True)
    await alert_owner(request, "The Developer's phone code was reset")
    return await developer_access()
