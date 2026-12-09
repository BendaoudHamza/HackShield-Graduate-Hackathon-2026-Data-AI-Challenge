"""Routes d'authentification JWT."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models_db import User
from app.security import create_access_token, decode_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


class LoginInput(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    username: str
    role: str
    display_name: str


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Dépendance : utilisateur authentifié (JWT Bearer)."""
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton invalide ou expiré")
    user = db.query(User).filter(User.username == payload["sub"]).first()
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Utilisateur inconnu")
    return user


def require_role(role: str):
    """Dépendance : rôle requis (admin ou adjuster)."""
    def checker(user: User = Depends(current_user)) -> User:
        if user.role != role and user.role != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Rôle '{role}' requis")
        return user
    return checker


@router.post("/login")
def login(body: LoginInput, db: Session = Depends(get_db)) -> dict:
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Identifiants invalides")
    token = create_access_token(user.username, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut(username=user.username, role=user.role,
                        display_name=user.display_name).model_dump(),
    }


@router.get("/me")
def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut(username=user.username, role=user.role,
                   display_name=user.display_name)
