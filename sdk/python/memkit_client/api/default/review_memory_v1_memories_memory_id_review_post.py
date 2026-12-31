from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.entity_out import EntityOut
from ...models.http_validation_error import HTTPValidationError
from ...models.review_in import ReviewIn
from ...types import UNSET, Response, Unset


def _get_kwargs(
    memory_id: str,
    *,
    body: ReviewIn,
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
        "url": "/v1/memories/{memory_id}/review".format(
            memory_id=quote(str(memory_id), safe=""),
        ),
        "cookies": cookies,
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> EntityOut | HTTPValidationError | None:
    if response.status_code == 200:
        response_200 = EntityOut.from_dict(response.json())

        return response_200

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[EntityOut | HTTPValidationError]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    memory_id: str,
    *,
    client: AuthenticatedClient,
    body: ReviewIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[EntityOut | HTTPValidationError]:
    """Review Memory

     Confirm or delete an unreviewed memory, or undo that decision.

    Args:
        memory_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (ReviewIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EntityOut | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        memory_id=memory_id,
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
    memory_id: str,
    *,
    client: AuthenticatedClient,
    body: ReviewIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> EntityOut | HTTPValidationError | None:
    """Review Memory

     Confirm or delete an unreviewed memory, or undo that decision.

    Args:
        memory_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (ReviewIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EntityOut | HTTPValidationError
    """

    return sync_detailed(
        memory_id=memory_id,
        client=client,
        body=body,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    ).parsed


async def asyncio_detailed(
    memory_id: str,
    *,
    client: AuthenticatedClient,
    body: ReviewIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[EntityOut | HTTPValidationError]:
    """Review Memory

     Confirm or delete an unreviewed memory, or undo that decision.

    Args:
        memory_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (ReviewIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EntityOut | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        memory_id=memory_id,
        body=body,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    memory_id: str,
    *,
    client: AuthenticatedClient,
    body: ReviewIn,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> EntityOut | HTTPValidationError | None:
    """Review Memory

     Confirm or delete an unreviewed memory, or undo that decision.

    Args:
        memory_id (str):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):
        body (ReviewIn):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EntityOut | HTTPValidationError
    """

    return (
        await asyncio_detailed(
            memory_id=memory_id,
            client=client,
            body=body,
            x_requested_with=x_requested_with,
            x_memkit_workspace=x_memkit_workspace,
            memkit_session=memkit_session,
        )
    ).parsed
