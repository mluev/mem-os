from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.invite_in_role import InviteInRole
from ..types import UNSET, Unset

T = TypeVar("T", bound="InviteIn")


@_attrs_define
class InviteIn:
    """
    Attributes:
        label (str | Unset):  Default: ''.
        role (InviteInRole | Unset):  Default: InviteInRole.MEMBER.
    """

    label: str | Unset = ""
    role: InviteInRole | Unset = InviteInRole.MEMBER

    def to_dict(self) -> dict[str, Any]:
        label = self.label

        role: str | Unset = UNSET
        if not isinstance(self.role, Unset):
            role = self.role.value

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if label is not UNSET:
            field_dict["label"] = label
        if role is not UNSET:
            field_dict["role"] = role

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        label = d.pop("label", UNSET)

        _role = d.pop("role", UNSET)
        role: InviteInRole | Unset
        if isinstance(_role, Unset):
            role = UNSET
        else:
            role = InviteInRole(_role)

        invite_in = cls(
            label=label,
            role=role,
        )

        return invite_in
