from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

T = TypeVar("T", bound="DeviceTokenIn")


@_attrs_define
class DeviceTokenIn:
    """
    Attributes:
        device_secret (str):
    """

    device_secret: str

    def to_dict(self) -> dict[str, Any]:
        device_secret = self.device_secret

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "device_secret": device_secret,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        device_secret = d.pop("device_secret")

        device_token_in = cls(
            device_secret=device_secret,
        )

        return device_token_in
