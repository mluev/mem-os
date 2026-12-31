from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.entity_out import EntityOut
from ...models.http_validation_error import HTTPValidationError
from ...types import UNSET, Response, Unset


def _get_kwargs(
    memory_id: str,
    *,
    expected_revision: int | None | Unset = UNSET,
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

    json_expected_revision: int | None | Unset
    if isinstance(expected_revision, Unset):
        json_expected_revision = UNSET
    else:
        json_expected_revision = expected_revision
    params["expected_revision"] = json_expected_revision

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "delete",
        "url": "/v1/memories/{memory_id}".format(
            memory_id=quote(str(memory_id), safe=""),
        ),
        "params": params,
        "cookies": cookies,
    }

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
    expected_revision: int | None | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[EntityOut | HTTPValidationError]:
    """Delete Memory

     Archive a memory. Reversible, because a mistaken delete is common.

    The precondition is optional here and required on a patch: archiving is
    reversible, so a lost race costs an undo rather than someone's wording.

    Args:
        memory_id (str):
        expected_revision (int | None | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EntityOut | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        memory_id=memory_id,
        expected_revision=expected_revision,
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
    expected_revision: int | None | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> EntityOut | HTTPValidationError | None:
    """Delete Memory

     Archive a memory. Reversible, because a mistaken delete is common.

    The precondition is optional here and required on a patch: archiving is
    reversible, so a lost race costs an undo rather than someone's wording.

    Args:
        memory_id (str):
        expected_revision (int | None | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EntityOut | HTTPValidationError
    """

    return sync_detailed(
        memory_id=memory_id,
        client=client,
        expected_revision=expected_revision,
        x_requested_with=x_requested_with,
        x_memkit_workspace=x_memkit_workspace,
        memkit_session=memkit_session,
    ).parsed


async def asyncio_detailed(
    memory_id: str,
    *,
    client: AuthenticatedClient,
    expected_revision: int | None | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> Response[EntityOut | HTTPValidationError]:
    """Delete Memory

     Archive a memory. Reversible, because a mistaken delete is common.

    The precondition is optional here and required on a patch: archiving is
    reversible, so a lost race costs an undo rather than someone's wording.

    Args:
        memory_id (str):
        expected_revision (int | None | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EntityOut | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        memory_id=memory_id,
        expected_revision=expected_revision,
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
    expected_revision: int | None | Unset = UNSET,
    x_requested_with: None | str | Unset = UNSET,
    x_memkit_workspace: None | str | Unset = UNSET,
    memkit_session: None | str | Unset = UNSET,
) -> EntityOut | HTTPValidationError | None:
    """Delete Memory

     Archive a memory. Reversible, because a mistaken delete is common.

    The precondition is optional here and required on a patch: archiving is
    reversible, so a lost race costs an undo rather than someone's wording.

    Args:
        memory_id (str):
        expected_revision (int | None | Unset):
        x_requested_with (None | str | Unset):
        x_memkit_workspace (None | str | Unset):
        memkit_session (None | str | Unset):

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
            expected_revision=expected_revision,
            x_requested_with=x_requested_with,
            x_memkit_workspace=x_memkit_workspace,
            memkit_session=memkit_session,
        )
    ).parsed
