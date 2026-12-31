from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.invite_created_out_role import InviteCreatedOutRole

T = TypeVar("T", bound="InviteCreatedOut")


@_attrs_define
class InviteCreatedOut:
    """
    Attributes:
        created_at (str):
        expires_at (str):
        id (str):
        invited_by (str):
        label (str):
        role (InviteCreatedOutRole):
        token (str):
    """

    created_at: str
    expires_at: str
    id: str
    invited_by: str
    label: str
    role: InviteCreatedOutRole
    token: str

    def to_dict(self) -> dict[str, Any]:
        created_at = self.created_at

        expires_at = self.expires_at

        id = self.id

        invited_by = self.invited_by

        label = self.label

        role = self.role.value

        token = self.token

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "created_at": created_at,
                "expires_at": expires_at,
                "id": id,
                "invited_by": invited_by,
                "label": label,
                "role": role,
                "token": token,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        created_at = d.pop("created_at")

        expires_at = d.pop("expires_at")

        id = d.pop("id")

        invited_by = d.pop("invited_by")

        label = d.pop("label")

        role = InviteCreatedOutRole(d.pop("role"))

        token = d.pop("token")

        invite_created_out = cls(
            created_at=created_at,
            expires_at=expires_at,
            id=id,
            invited_by=invited_by,
            label=label,
            role=role,
            token=token,
        )

        return invite_created_out
