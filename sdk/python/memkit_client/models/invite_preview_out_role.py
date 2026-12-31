from enum import Enum


class InvitePreviewOutRole(str, Enum):
    MEMBER = "member"
    VIEWER = "viewer"

    def __str__(self) -> str:
        return str(self.value)
