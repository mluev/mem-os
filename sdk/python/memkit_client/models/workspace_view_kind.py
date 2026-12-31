from enum import Enum


class WorkspaceViewKind(str, Enum):
    ORGANIZATION = "organization"
    PERSONAL = "personal"

    def __str__(self) -> str:
        return str(self.value)
