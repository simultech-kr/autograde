"""Reviewed boards for institutional source evidence. Never infer a board from an input path."""
from dataclasses import dataclass
from types import ModuleType

from scripts.portal_update import (
    access_release, account_release, board_release, field_release, fit_release, ide_release, refresh_release,
    session_release, start_release,
)


@dataclass(frozen=True)
class Board:
    number: int
    release: ModuleType
    review_sha256: str
    # SHA-256 of the sorted (case ID, evidence digest, targets, update) rows.
    scope: str

    @property
    def version(self):
        return self.release.VERSION

    @property
    def review(self):
        return "Autograde-Review-" + self.version


BOARDS = {
    53: Board(53, access_release,
              "8e88df6be88b74eab7978f33bb6553d88d46c2c6a6c36e3b42e63f3bbcd2329c",
              "e2539ffdcfd42b369fa252857bb51ad2fae0d4405a1f9a0bc93bc247861eeace"),
    54: Board(54, fit_release,
              "a11937b9b50400ae8c839ea47562baab0c106d25739db5e507c2fb26ada17a32",
              "3c2b45dbe73bfc67335a5c561b931d4e2feb294b4e1329a2d09de1f38696bcd2"),
    55: Board(55, account_release,
              "4d28e90def770fff21bc1e9685d8ee27260170ff2bbd5e1561c2334c49cbb3c4",
              "6ea7d5ef7cf5e73ef61a13987c96bb9245f70246084316f2fcbe62cdde079bf1"),
    56: Board(56, start_release,
              "e6428f0004a388e6a753c6abe8a240537193d30cdd17851ace27f13438b8467e",
              "1022933f85c4d824fa4a6c4b3e797ca48a58fd5e25cbbce65bad94eb5a697ad8"),
    57: Board(57, session_release,
              "4ead69852f8303257637809321d883c1cdc5612bb876a65e1bf6139f53d77600",
              "ba59958b9b0ab1b97133507a09796f87b084cce71f7239ed6551d0cfc2a05fd0"),
    58: Board(58, board_release,
              "7e60a8ae001a8074ae3dc1f9ad17ffe1ca89d4be70c5e0f9447d2d4fbdbca98b",
              "76c61c956fef776886f911570cc3930626ffcbb54973337bb4e36d29b2e73cd5"),
    59: Board(59, refresh_release,
              "e23d512ee58d7dfcbc7f264033ca26cd4fc09d8fccd0c334974ec31ce1f7dc6c",
              "ae6f79feaf944e8b0898b174873f53694c83548ce83b0956172f643c4319b27e"),
    60: Board(60, field_release,
              "8fe1e33d5ad22db74415bee50777d74984fff869cbcfd37412bfba73c5eb79ab",
              "d4ed0ae48426340f5023561cd5d922210a6949a0671efaa555e4139b5b6d59ca"),
    61: Board(61, ide_release,
              "9ad13108ed7b9c5f90d8a6aaed7ba3a36e58be6384410dc02c6ea4c06e181722",
              "10087b97a7db2c49735e790490ed038e946389ead86876368f88b8376324be65"),
}


def for_number(number):
    if type(number) is not int or number not in BOARDS or BOARDS[number].version != f"R10.49.{number}":
        raise ValueError("지원하는 출처 검토 자료는 " + ", ".join(b.version for b in BOARDS.values()) + "입니다.")
    return BOARDS[number]
