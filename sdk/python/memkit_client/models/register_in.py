from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

T = TypeVar("T", bound="RegisterIn")


@_attrs_define
class RegisterIn:
    """
    Attributes:
        display_name (str):
        handle (str):
        password (str):
        token (str):
    """

    display_name: str
    handle: str
    password: str
    token: str

    def to_dict(self) -> dict[str, Any]:
        display_name = self.display_name

        handle = self.handle

        password = self.password

        token = self.token

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "display_name": display_name,
                "handle": handle,
                "password": password,
                "token": token,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        display_name = d.pop("display_name")

        handle = d.pop("handle")

        password = d.pop("password")

        token = d.pop("token")

        register_in = cls(
            display_name=display_name,
            handle=handle,
            password=password,
            token=token,
        )

        return register_in
