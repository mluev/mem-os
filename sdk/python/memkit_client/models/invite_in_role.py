from enum import Enum


class InviteInRole(str, Enum):
    MEMBER = "member"
    VIEWER = "viewer"

    def __str__(self) -> str:
        return str(self.value)
