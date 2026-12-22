from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..core import auth

global_router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)
    current_password: str = Field("", max_length=200)


def _run(fn, *args):
    try:
        fn(*args)
    except auth.AuthError as e:
        raise HTTPException(e.status, str(e))


def _signed_in(request: Request, response: Response) -> dict:
    token = auth.issue()
    https = auth.required() or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(auth.COOKIE, token, max_age=auth.DAYS * 86400, httponly=True, samesite="lax", secure=https)
    return auth.status(token)


@global_router.get("")
def get_status(request: Request):
    return auth.status(request.cookies.get(auth.COOKIE))


@global_router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    _run(auth.login, body.password)
    return _signed_in(request, response)


@global_router.put("/password")
def set_password(body: PasswordIn, request: Request, response: Response):
    _run(auth.set_password, body.new_password, body.current_password)
    return _signed_in(request, response)


@global_router.post("/disable")
def disable(body: LoginIn, response: Response):
    _run(auth.remove_password, body.password)
    response.delete_cookie(auth.COOKIE)
    return auth.status(None)


@global_router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}
