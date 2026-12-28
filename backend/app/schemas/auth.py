from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field


SupportedDiet = Literal["all", "veg", "nonveg", "jain", "eggetarian"]
SupportedCity = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    city: str = Field(default="Bengaluru", max_length=64)
    address_line: str = Field(default="Indiranagar 100ft Road", max_length=255)
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: SupportedDiet = "all"
    allergens: List[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=50, le=50000)
    spice_tolerance: int = Field(default=3, ge=0, le=5)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: SupportedDiet = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", max_length=64)
    budget: int = Field(default=500, ge=50, le=50000)


class EvalTokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    is_eval_user: bool
    is_admin: bool
    address_line: str
    city: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: SupportedDiet
    allergens: List[str]
    default_budget: int
    spice_tolerance: int
    memory_enabled: bool


class AuthResponse(BaseModel):
    token: str
    profile: ProfileResponse


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    address_line: Optional[str] = Field(default=None, min_length=1, max_length=255)
    city: Optional[str] = Field(default=None, max_length=64)
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: Optional[SupportedDiet] = None
    allergens: Optional[List[str]] = None
    default_budget: Optional[int] = Field(default=None, ge=50, le=50000)
    spice_tolerance: Optional[int] = Field(default=None, ge=0, le=5)
    memory_enabled: Optional[bool] = None
