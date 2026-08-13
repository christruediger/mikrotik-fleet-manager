import uuid

from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp_code: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    must_change_password: bool = False


class RefreshRequest(BaseModel):
    refresh_token: str


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: str

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_platform_admin: bool
    totp_enabled: bool
    must_change_password: bool
    memberships: list[MembershipOut] = []

    model_config = {"from_attributes": True}


class Enable2FAResponse(BaseModel):
    secret: str
    provisioning_uri: str


class Confirm2FARequest(BaseModel):
    totp_code: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class CompleteSetupRequest(BaseModel):
    new_password: str
    full_name: str | None = None
