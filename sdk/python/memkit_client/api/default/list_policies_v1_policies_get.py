from http import HTTPStatus
from typing import Any

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.items_out import ItemsOut
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    kind: None | str | Unset = UNSET,
    scope: None | str | Unset = UNSET,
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

    json_kind: None | str | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    json_scope: None | str | Unset
    if isinstance(scope, Unset):
        json_scope = UNSET
    else:
        json_scope = scope
    params["scope"] = json_scope

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/policies",
        "params": params,
        "cookies": cookies,
    }

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> HTTPValidationError | ItemsOut | None:
    if response.status_code == 200:
        response_200 = ItemsOut.from_dict(response.json())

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
) -> Response[HTTPValidationError | ItemsOut]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    scope: None | str | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | ItemsOut]:
    """List Policies

    Args:
        kind (None | str | Unset):
        scope (None | str | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | ItemsOut]
    """

    kwargs = _get_kwargs(
        kind=kind,
        scope=scope,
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
    kind: None | str | Unset = UNSET,
    scope: None | str | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | ItemsOut | None:
    """List Policies

    Args:
        kind (None | str | Unset):
        scope (None | str | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | ItemsOut
    """

    return sync_detailed(
        client=client,
        kind=kind,
        scope=scope,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    scope: None | str | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | ItemsOut]:
    """List Policies

    Args:
        kind (None | str | Unset):
        scope (None | str | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | ItemsOut]
    """

    kwargs = _get_kwargs(
        kind=kind,
        scope=scope,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    scope: None | str | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> HTTPValidationError | ItemsOut | None:
    """List Policies

    Args:
        kind (None | str | Unset):
        scope (None | str | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | ItemsOut
    """

    return (
        await asyncio_detailed(
            client=client,
            kind=kind,
            scope=scope,
            x_requested_with=x_requested_with,
            x_memkit_workspace=x_memkit_workspace,
            memkit_session=memkit_session,
        )
    ).parsed
