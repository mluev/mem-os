from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.organization_member_view_role import OrganizationMemberViewRole

T = TypeVar("T", bound="OrganizationMemberView")


@_attrs_define
class OrganizationMemberView:
    """
    Attributes:
        disabled (bool):
        display_name (str):
        handle (str):
        joined_at (None | str):
        role (OrganizationMemberViewRole):
        user_id (str):
    """

    disabled: bool
    display_name: str
    handle: str
    joined_at: None | str
    role: OrganizationMemberViewRole
    user_id: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        disabled = self.disabled

        display_name = self.display_name

        handle = self.handle

        joined_at: None | str
        joined_at = self.joined_at

        role = self.role.value

        user_id = self.user_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "disabled": disabled,
                "display_name": display_name,
                "handle": handle,
                "joined_at": joined_at,
                "role": role,
                "user_id": user_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        disabled = d.pop("disabled")

        display_name = d.pop("display_name")

        handle = d.pop("handle")

        def _parse_joined_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        joined_at = _parse_joined_at(d.pop("joined_at"))

        role = OrganizationMemberViewRole(d.pop("role"))

        user_id = d.pop("user_id")

        organization_member_view = cls(
            disabled=disabled,
            display_name=display_name,
            handle=handle,
            joined_at=joined_at,
            role=role,
            user_id=user_id,
        )

        organization_member_view.additional_properties = d
        return organization_member_view

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.to_dict()
