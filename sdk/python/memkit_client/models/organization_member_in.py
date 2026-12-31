from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.organization_member_in_role import OrganizationMemberInRole

T = TypeVar("T", bound="OrganizationMemberIn")


@_attrs_define
class OrganizationMemberIn:
    """
    Attributes:
        role (OrganizationMemberInRole):
    """

    role: OrganizationMemberInRole

    def to_dict(self) -> dict[str, Any]:
        role = self.role.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "role": role,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        role = OrganizationMemberInRole(d.pop("role"))

        organization_member_in = cls(
            role=role,
        )

        return organization_member_in
