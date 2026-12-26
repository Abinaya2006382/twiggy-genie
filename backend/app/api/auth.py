import secrets
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from app.models.models import Address, Cart, User, UserProfile
from app.schemas.schemas import (
    AddressCreateRequest,
    AddressResponse,
    EvalTokenRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
)
from app.services.guardrails import get_city_coords, normalize_allergen

router = APIRouter(tags=["auth"])


@router.post("/api/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(req: UserRegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered.")

    user = User(
        email=req.email.lower().strip(),
        hashed_password=get_password_hash(req.password),
        full_name=req.full_name,
        is_eval=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        diet=req.diet,
        allergens=[normalize_allergen(a) for a in req.allergens],
        default_budget=req.default_budget,
        city=req.city,
    )
    db.add(profile)
    db.add(Cart(user_id=user.id))

    lat, lng = get_city_coords(req.city)
    db.add(
        Address(
            user_id=user.id,
            label="Home",
            address_line=f"100 MG Road, {req.city}",
            city=req.city,
            lat=lat,
            lng=lng,
            is_default=True,
        )
    )
    db.commit()
    token = create_access_token(user.id)
    return TokenResponse(token=token)


@router.post("/api/auth/login", response_model=TokenResponse)
def login(req: UserLoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return TokenResponse(token=create_access_token(user.id))


@router.post("/api/eval/token", response_model=TokenResponse)
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh evaluation user with the supplied profile and return a unique bearer token."""
    unique_suffix = secrets.token_hex(8)
    user = User(
        email=f"eval_{unique_suffix}@twiggy.local",
        hashed_password=get_password_hash(secrets.token_urlsafe(16)),
        full_name=f"Eval User {unique_suffix[:6]}",
        is_eval=True,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        diet=req.diet,
        allergens=[normalize_allergen(a) for a in req.allergens],
        default_budget=req.budget,
        city=req.city,
    )
    db.add(profile)
    db.add(Cart(user_id=user.id))

    lat, lng = get_city_coords(req.city)
    db.add(
        Address(
            user_id=user.id,
            label="Eval Address",
            address_line=f"Eval Street, {req.city}",
            city=req.city,
            lat=lat,
            lng=lng,
            is_default=True,
        )
    )
    db.commit()
    return TokenResponse(token=create_access_token(user.id))


@router.get("/api/profile", response_model=ProfileResponse)
def get_profile(user: User = Depends(get_current_user)):
    p = user.profile
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        diet=p.diet if p else "veg",
        allergens=p.allergens if p else [],
        default_budget=p.default_budget if p else 500,
        city=p.city if p else "Bengaluru",
    )


@router.put("/api/profile", response_model=ProfileResponse)
def update_profile(
    req: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = user.profile
    if not p:
        p = UserProfile(user_id=user.id)
        db.add(p)
    if req.diet is not None:
        p.diet = req.diet
    if req.allergens is not None:
        p.allergens = [normalize_allergen(a) for a in req.allergens]
    if req.default_budget is not None:
        p.default_budget = req.default_budget
    if req.city is not None:
        p.city = req.city
    db.commit()
    db.refresh(p)
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        diet=p.diet,
        allergens=p.allergens,
        default_budget=p.default_budget,
        city=p.city,
    )


@router.get("/api/addresses", response_model=List[AddressResponse])
def list_addresses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    addrs = db.query(Address).filter(Address.user_id == user.id).all()
    return [
        AddressResponse(
            id=a.id,
            label=a.label,
            address_line=a.address_line,
            city=a.city,
            lat=a.lat,
            lng=a.lng,
            is_default=a.is_default,
        )
        for a in addrs
    ]


@router.post("/api/addresses", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def add_address(
    req: AddressCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.is_default:
        db.query(Address).filter(Address.user_id == user.id).update({"is_default": False})
    lat, lng = (req.lat, req.lng) if (req.lat is not None and req.lng is not None) else get_city_coords(req.city)
    addr = Address(
        user_id=user.id,
        label=req.label,
        address_line=req.address_line,
        city=req.city,
        lat=lat,
        lng=lng,
        is_default=req.is_default,
    )
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return AddressResponse(
        id=addr.id,
        label=addr.label,
        address_line=addr.address_line,
        city=addr.city,
        lat=addr.lat,
        lng=addr.lng,
        is_default=addr.is_default,
    )
