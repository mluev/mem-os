from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.erase_in import EraseIn
from ...models.http_validation_error import HTTPValidationError
from ...models.job_queued_out import JobQueuedOut
from ...types import UNSET, Response, Unset


def _get_kwargs(
    user_id: str,
    *,
    body: EraseIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}
    if not isinstance(x_requested_with, Unset):
        headers["x-requested-with"] = x_requested_with

    if not isinstance(x_memkit_workspace, Unset):
        headers["x-memkit-workspace"] = x_memkit_workspace

    cookies = {}
    if memkit_session is not UNSET:
        cookies["memkit_session"] = memkit_session

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/v1/users/{user_id}/erase".format(
            user_id=quote(str(user_id), safe=""),
        ),
        "cookies": cookies,
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> HTTPValidationError | JobQueuedOut | None:
    if response.status_code == 202:
        response_202 = JobQueuedOut.from_dict(response.json())

        return response_202

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[HTTPValidationError | JobQueuedOut]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    user_id: str,
    *,
    client: AuthenticatedClient,
    body: EraseIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | JobQueuedOut]:
    """Erase User Data

     Erase one user's private data.

    A user may erase themselves; only an administrator may erase somebody else.
    Memories they authored in shared scopes are the organization's record and
    are not removed -- the job refuses rather than deleting them, and says how
    many. It also refuses to leave an organization's other members without an
    owner.

    Args:
        user_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (EraseIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | JobQueuedOut]
    """

    kwargs = _get_kwargs(
        user_id=user_id,
        body=body,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    user_id: str,
    *,
    client: AuthenticatedClient,
    body: EraseIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | JobQueuedOut | None:
    """Erase User Data

     Erase one user's private data.

    A user may erase themselves; only an administrator may erase somebody else.
    Memories they authored in shared scopes are the organization's record and
    are not removed -- the job refuses rather than deleting them, and says how
    many. It also refuses to leave an organization's other members without an
    owner.

    Args:
        user_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (EraseIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | JobQueuedOut
    """

    return sync_detailed(
        user_id=user_id,
        client=client,
        body=body,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    ).parsed


async def asyncio_detailed(
    user_id: str,
    *,
    client: AuthenticatedClient,
    body: EraseIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | JobQueuedOut]:
    """Erase User Data

     Erase one user's private data.

    A user may erase themselves; only an administrator may erase somebody else.
    Memories they authored in shared scopes are the organization's record and
    are not removed -- the job refuses rather than deleting them, and says how
    many. It also refuses to leave an organization's other members without an
    owner.

    Args:
        user_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (EraseIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | JobQueuedOut]
    """

    kwargs = _get_kwargs(
        user_id=user_id,
        body=body,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    user_id: str,
    *,
    client: AuthenticatedClient,
    body: EraseIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | JobQueuedOut | None:
    """Erase User Data

     Erase one user's private data.

    A user may erase themselves; only an administrator may erase somebody else.
    Memories they authored in shared scopes are the organization's record and
    are not removed -- the job refuses rather than deleting them, and says how
    many. It also refuses to leave an organization's other members without an
    owner.

    Args:
        user_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (EraseIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | JobQueuedOut
    """

    return (
        await asyncio_detailed(
            user_id=user_id,
            client=client,
            body=body,
            x_requested_with=x_requested_with,
            x_memkit_workspace=x_memkit_workspace,
            memkit_session=memkit_session,
        )
    ).parsed
