from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.schemas import PatchModel

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class UserCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Jamal Uddin",
                "email": "jamal@example.com",
                "password": "StrongPass123",
                "role": "staff",
            }
        }
    )

    name: Name
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "staff"] = "staff"
    samity_id: int | None = Field(
        None, gt=0, description="Only for the platform superadmin; an admin always adds to their own samity"
    )


class UserUpdate(PatchModel):
    name: Name | None = None
    role: Literal["admin", "staff"] | None = None
    is_active: bool | None = None
