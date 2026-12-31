from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

T = TypeVar("T", bound="SignOutIn")


@_attrs_define
class SignOutIn:
    """
    Attributes:
        devices (bool | Unset):  Default: False.
    """

    devices: bool | Unset = False

    def to_dict(self) -> dict[str, Any]:
        devices = self.devices

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if devices is not UNSET:
            field_dict["devices"] = devices

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        devices = d.pop("devices", UNSET)

        sign_out_in = cls(
            devices=devices,
        )

        return sign_out_in
