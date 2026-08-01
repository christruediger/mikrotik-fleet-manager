import uuid

from pydantic import BaseModel


class OrganizationCreate(BaseModel):
    name: str
    slug: str


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    is_active: bool

    model_config = {"from_attributes": True}


class InviteUserRequest(BaseModel):
    email: str
    role: str  # org_admin|netadmin|viewer
    full_name: str = ""


class InviteUserResponse(BaseModel):
    ok: bool = True
    temporary_password: str | None = None
    already_existing_user: bool = False


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    totp_enabled: bool

    model_config = {"from_attributes": True}


class UpdateMemberRoleRequest(BaseModel):
    role: str  # org_admin|netadmin|viewer


class ResetMemberPasswordResponse(BaseModel):
    ok: bool = True
    temporary_password: str
