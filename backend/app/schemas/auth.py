from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
NewPassword = Annotated[SecretStr, Field(min_length=15, max_length=128)]
Password = Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Identity(Input):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.lower()


class Register(Identity):
    full_name: Name
    password: NewPassword


class Login(Identity):
    password: Password


class ChangePassword(Input):
    current_password: Password
    new_password: NewPassword


class UpdateProfile(Input):
    full_name: Name


class Profile(BaseModel):
    id: UUID
    full_name: str
    email: str
    status: str
    email_verified: bool
    roles: list[str]
    permissions: list[str]


class AccessToken(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
