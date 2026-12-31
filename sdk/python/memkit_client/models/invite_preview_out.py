from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.invite_preview_out_role import InvitePreviewOutRole

T = TypeVar("T", bound="InvitePreviewOut")


@_attrs_define
class InvitePreviewOut:
    """
    Attributes:
        expires_at (str):
        invited_by (str):
        organization (str):
        role (InvitePreviewOutRole):
    """

    expires_at: str
    invited_by: str
    organization: str
    role: InvitePreviewOutRole

    def to_dict(self) -> dict[str, Any]:
        expires_at = self.expires_at

        invited_by = self.invited_by

        organization = self.organization

        role = self.role.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "expires_at": expires_at,
                "invited_by": invited_by,
                "organization": organization,
                "role": role,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        expires_at = d.pop("expires_at")

        invited_by = d.pop("invited_by")

        organization = d.pop("organization")

        role = InvitePreviewOutRole(d.pop("role"))

        invite_preview_out = cls(
            expires_at=expires_at,
            invited_by=invited_by,
            organization=organization,
            role=role,
        )

        return invite_preview_out
