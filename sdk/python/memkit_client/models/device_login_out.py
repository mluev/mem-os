from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="DeviceLoginOut")


@_attrs_define
class DeviceLoginOut:
    """
    Attributes:
        approve_path (str):
        device_secret (str):
        expires_at (str):
        poll_seconds (int):
        user_code (str):
    """

    approve_path: str
    device_secret: str
    expires_at: str
    poll_seconds: int
    user_code: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        approve_path = self.approve_path

        device_secret = self.device_secret

        expires_at = self.expires_at

        poll_seconds = self.poll_seconds

        user_code = self.user_code

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "approve_path": approve_path,
                "device_secret": device_secret,
                "expires_at": expires_at,
                "poll_seconds": poll_seconds,
                "user_code": user_code,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        approve_path = d.pop("approve_path")

        device_secret = d.pop("device_secret")

        expires_at = d.pop("expires_at")

        poll_seconds = d.pop("poll_seconds")

        user_code = d.pop("user_code")

        device_login_out = cls(
            approve_path=approve_path,
            device_secret=device_secret,
            expires_at=expires_at,
            poll_seconds=poll_seconds,
            user_code=user_code,
        )

        device_login_out.additional_properties = d
        return device_login_out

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
