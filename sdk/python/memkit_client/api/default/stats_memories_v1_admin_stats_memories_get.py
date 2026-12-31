from http import HTTPStatus
from typing import Any

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.memory_stats_out import MemoryStatsOut
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    days: int | Unset = 30,
    group_by: str | Unset = "kind",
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

    params: dict[str, Any] = {}

    params["days"] = days

    params["group_by"] = group_by

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/admin/stats/memories",
        "params": params,
        "cookies": cookies,
    }

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> HTTPValidationError | MemoryStatsOut | None:
    if response.status_code == 200:
        response_200 = MemoryStatsOut.from_dict(response.json())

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
) -> Response[HTTPValidationError | MemoryStatsOut]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 30,
    group_by: str | Unset = "kind",
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | MemoryStatsOut]:
    """Stats Memories

    Args:
        days (int | Unset):  Default: 30.
        group_by (str | Unset):  Default: 'kind'.
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | MemoryStatsOut]
    """

    kwargs = _get_kwargs(
        days=days,
        group_by=group_by,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 30,
    group_by: str | Unset = "kind",
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | MemoryStatsOut | None:
    """Stats Memories

    Args:
        days (int | Unset):  Default: 30.
        group_by (str | Unset):  Default: 'kind'.
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | MemoryStatsOut
    """

    return sync_detailed(
        client=client,
        days=days,
        group_by=group_by,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 30,
    group_by: str | Unset = "kind",
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | MemoryStatsOut]:
    """Stats Memories

    Args:
        days (int | Unset):  Default: 30.
        group_by (str | Unset):  Default: 'kind'.
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | MemoryStatsOut]
    """

    kwargs = _get_kwargs(
        days=days,
        group_by=group_by,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 30,
    group_by: str | Unset = "kind",
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | MemoryStatsOut | None:
    """Stats Memories

    Args:
        days (int | Unset):  Default: 30.
        group_by (str | Unset):  Default: 'kind'.
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | MemoryStatsOut
    """

    return (
        await asyncio_detailed(
            client=client,
            days=days,
            group_by=group_by,
            x_requested_with=x_requested_with,
            x_memkit_workspace=x_memkit_workspace,
            memkit_session=memkit_session,
        )
    ).parsed
