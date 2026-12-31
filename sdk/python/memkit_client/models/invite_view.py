from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.invite_view_role import InviteViewRole

T = TypeVar("T", bound="InviteView")


@_attrs_define
class InviteView:
    """
    Attributes:
        created_at (None | str):
        expires_at (None | str):
        id (str):
        invited_by (str):
        label (str):
        role (InviteViewRole):
    """

    created_at: None | str
    expires_at: None | str
    id: str
    invited_by: str
    label: str
    role: InviteViewRole
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        created_at: None | str
        created_at = self.created_at

        expires_at: None | str
        expires_at = self.expires_at

        id = self.id

        invited_by = self.invited_by

        label = self.label

        role = self.role.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created_at": created_at,
                "expires_at": expires_at,
                "id": id,
                "invited_by": invited_by,
                "label": label,
                "role": role,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_created_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        created_at = _parse_created_at(d.pop("created_at"))

        def _parse_expires_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        expires_at = _parse_expires_at(d.pop("expires_at"))

        id = d.pop("id")

        invited_by = d.pop("invited_by")

        label = d.pop("label")

        role = InviteViewRole(d.pop("role"))

        invite_view = cls(
            created_at=created_at,
            expires_at=expires_at,
            id=id,
            invited_by=invited_by,
            label=label,
            role=role,
        )

        invite_view.additional_properties = d
        return invite_view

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
