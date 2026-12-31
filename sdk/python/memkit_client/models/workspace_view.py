from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.workspace_view_kind import WorkspaceViewKind
from ..models.workspace_view_role import WorkspaceViewRole

T = TypeVar("T", bound="WorkspaceView")


@_attrs_define
class WorkspaceView:
    """
    Attributes:
        id (str):
        kind (WorkspaceViewKind):
        name (str):
        role (WorkspaceViewRole):
        slug (str):
    """

    id: str
    kind: WorkspaceViewKind
    name: str
    role: WorkspaceViewRole
    slug: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        kind = self.kind.value

        name = self.name

        role = self.role.value

        slug = self.slug

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "kind": kind,
                "name": name,
                "role": role,
                "slug": slug,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        kind = WorkspaceViewKind(d.pop("kind"))

        name = d.pop("name")

        role = WorkspaceViewRole(d.pop("role"))

        slug = d.pop("slug")

        workspace_view = cls(
            id=id,
            kind=kind,
            name=name,
            role=role,
            slug=slug,
        )

        workspace_view.additional_properties = d
        return workspace_view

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
