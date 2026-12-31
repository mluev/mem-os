from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="BrowserSessionView")


@_attrs_define
class BrowserSessionView:
    """
    Attributes:
        address (None | str):
        created_at (str):
        current (bool):
        id (str):
        last_seen_at (str):
        user_agent (None | str):
    """

    address: None | str
    created_at: str
    current: bool
    id: str
    last_seen_at: str
    user_agent: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        address: None | str
        address = self.address

        created_at = self.created_at

        current = self.current

        id = self.id

        last_seen_at = self.last_seen_at

        user_agent: None | str
        user_agent = self.user_agent

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "address": address,
                "created_at": created_at,
                "current": current,
                "id": id,
                "last_seen_at": last_seen_at,
                "user_agent": user_agent,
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

        current = d.pop("current")

        id = d.pop("id")

        last_seen_at = d.pop("last_seen_at")

        def _parse_user_agent(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        user_agent = _parse_user_agent(d.pop("user_agent"))

        browser_session_view = cls(
            address=address,
            created_at=created_at,
            current=current,
            id=id,
            last_seen_at=last_seen_at,
            user_agent=user_agent,
        )

        browser_session_view.additional_properties = d
        return browser_session_view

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
