"""Local auth stub.

There is no real identity provider here. The caller is expected to present
three pieces of information via headers, standing in for whatever a real
gateway/JWT would carry:

  X-Workspace-Id: the workspace the caller is acting in
  X-User-Id:      the acting user's external id
  X-Actions:      comma-separated list of permitted actions, e.g.
                   "approval:read,approval:create,approval:decide,approval:cancel"

The path always contains a workspace_id too. A request is rejected with 403
if the header workspace does not match the path workspace -- this is the
mechanism that keeps one workspace's data from leaking into another.

See README.md for the full rationale and curl examples.
"""
from dataclasses import dataclass

from fastapi import Header, HTTPException, Path


ALL_ACTIONS = {"approval:read", "approval:create", "approval:decide", "approval:cancel"}


@dataclass(frozen=True)
class Principal:
    user_id: str
    workspace_id: str
    actions: frozenset[str]

    def has_action(self, action: str) -> bool:
        return action in self.actions


def get_principal(
    workspace_id: str = Path(...),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-Id"),
    x_actions: str | None = Header(default=None, alias="X-Actions"),
) -> Principal:
    if not x_user_id or not x_workspace_id:
        raise HTTPException(
            status_code=401,
            detail="Missing auth headers: X-User-Id and X-Workspace-Id are required",
        )

    if x_workspace_id != workspace_id:
        # Do not reveal whether the target workspace exists; just refuse.
        raise HTTPException(status_code=403, detail="Caller workspace does not match requested workspace")

    actions = frozenset(a.strip() for a in (x_actions or "").split(",") if a.strip())

    return Principal(user_id=x_user_id, workspace_id=x_workspace_id, actions=actions)


def require_action(principal: Principal, action: str) -> None:
    if not principal.has_action(action):
        raise HTTPException(status_code=403, detail=f"Missing required action: {action}")
