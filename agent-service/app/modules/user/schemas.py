from typing import Annotated

from pydantic import BaseModel, Field, SecretStr, StringConstraints, field_validator

from app.common.schemas import BaseSchema


class RegisterRequest(BaseModel):
    username: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_一-鿿-]+$"
    )]
    email: Annotated[str, StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=160, pattern=r"^[^\s@]+@[^\s@.]+(\.[^\s@.]+)+$"
    )]
    password: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def not_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("密码不能全为空格")
        return value


class LoginRequest(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] = Field(
        description="用户名或邮箱"
    )
    password: SecretStr = Field(min_length=1, max_length=128)


class UserSummary(BaseSchema):
    id: int
    username: str
    email: str
    display_name: str | None = Field(serialization_alias="displayName")


class AuthSession(BaseModel):
    user: UserSummary
