from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.constants import UserRole
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Factory, FactorySettings, User
from app.schemas.common import (
    AuthResponse,
    CreateUserRequest,
    FactoryOnboardRequest,
    FactoryOut,
    LoginRequest,
    UserOut,
)
from app.services.completeness import evaluate_factory_completeness

router = APIRouter(prefix="/auth", tags=["Auth & Multi-Tenant Onboarding"])


@router.post("/onboard", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def onboard_factory(payload: FactoryOnboardRequest, db: Session = Depends(get_db)):
    """Independently onboard a new garment factory tenant with default settings and OWNER account."""
    code = payload.factory_code.strip().upper()
    existing = db.execute(select(Factory).where(Factory.code == code)).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Factory code '{code}' is already registered.",
        )

    factory = Factory(
        name=payload.factory_name.strip(),
        code=code,
        country=payload.country,
        timezone=payload.timezone,
    )
    db.add(factory)
    db.flush()

    settings = FactorySettings(factory_id=factory.id)
    db.add(settings)

    owner = User(
        factory_id=factory.id,
        email=payload.owner_email.lower().strip(),
        full_name=payload.owner_name.strip(),
        hashed_password=hash_password(payload.owner_password),
        role=UserRole.OWNER.value,
    )
    db.add(owner)
    db.commit()
    db.refresh(factory)
    db.refresh(owner)

    token = create_access_token(subject=owner.id, factory_id=factory.id, role=owner.role)
    comp = evaluate_factory_completeness(db, factory.id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(owner),
        "factory": FactoryOut.model_validate(factory),
        "data_completeness": comp["data_completeness"],
        "completeness_details": comp,
    }


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    stmt = select(User).where(User.email == email, User.is_active.is_(True))
    if payload.factory_code:
        factory = db.execute(
            select(Factory).where(Factory.code == payload.factory_code.strip().upper())
        ).scalar_one_or_none()
        if not factory:
            raise HTTPException(status_code=401, detail="Invalid factory code or credentials.")
        stmt = stmt.where(User.factory_id == factory.id)

    users = db.execute(stmt).scalars().all()
    matched_user = None
    for u in users:
        if verify_password(payload.password, u.hashed_password):
            matched_user = u
            break

    if not matched_user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    factory = db.execute(
        select(Factory).where(Factory.id == matched_user.factory_id)
    ).scalar_one()

    token = create_access_token(
        subject=matched_user.id, factory_id=factory.id, role=matched_user.role
    )
    comp = evaluate_factory_completeness(db, factory.id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(matched_user),
        "factory": FactoryOut.model_validate(factory),
        "data_completeness": comp["data_completeness"],
        "completeness_details": comp,
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_factory_user(
    payload: CreateUserRequest,
    current_user: User = Depends(require_roles([UserRole.OWNER, UserRole.MANAGER])),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    exists = db.execute(
        select(User).where(User.factory_id == current_user.factory_id, User.email == email)
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="User email already exists in this factory.")

    user = User(
        factory_id=current_user.factory_id,
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role.value,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "user": UserOut.model_validate(user).model_dump(),
        "data_completeness": comp["data_completeness"],
    }


@router.get("/me")
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    factory = db.execute(
        select(Factory).where(Factory.id == current_user.factory_id)
    ).scalar_one()
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "user": UserOut.model_validate(current_user).model_dump(),
        "factory": FactoryOut.model_validate(factory).model_dump(),
        "data_completeness": comp["data_completeness"],
        "completeness_details": comp,
    }
