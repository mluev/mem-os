from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="DeviceRequestOut")


@_attrs_define
class DeviceRequestOut:
    """
    Attributes:
        address (None | str):
        created_at (str):
        expires_at (str):
        name (str):
        user_code (str):
    """

    address: None | str
    created_at: str
    expires_at: str
    name: str
    user_code: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        address: None | str
        address = self.address

        created_at = self.created_at

        expires_at = self.expires_at

        name = self.name

        user_code = self.user_code

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "address": address,
                "created_at": created_at,
                "expires_at": expires_at,
                "name": name,
                "user_code": user_code,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_address(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        address = _parse_address(d.pop("address"))

        created_at = d.pop("created_at")

        expires_at = d.pop("expires_at")

        name = d.pop("name")

        user_code = d.pop("user_code")

        device_request_out = cls(
            address=address,
            created_at=created_at,
            expires_at=expires_at,
            name=name,
            user_code=user_code,
        )

        device_request_out.additional_properties = d
        return device_request_out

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
