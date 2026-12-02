"""Test idempotency keys with SDK and native gRPC metadata."""

import asyncio
from uuid import UUID

import pytest
from grpc.aio import ClientCallDetails
from grpc.aio import Metadata as GRPCMetadata
from nebius.aio.idempotency import HEADER, IdempotencyKeyInterceptor, ensure_key_in_metadata
from nebius.base.metadata import Metadata


@pytest.mark.parametrize("metadata_type", [Metadata, GRPCMetadata])
@pytest.mark.parametrize("values", [[], [""], ["existing"], ["first", "second"]])
def test_ensure_idempotency_key(metadata_type: type[Metadata] | type[GRPCMetadata], values: list[str]) -> None:
    entries = [(HEADER, value) for value in values]
    metadata = Metadata(entries) if metadata_type is Metadata else GRPCMetadata(*entries)

    ensure_key_in_metadata(metadata)
    result = [value for key, value in metadata if key == HEADER]
    if values and values != [""]:
        assert result == values
    else:
        assert len(result) == 1
        assert UUID(result[0]).version == 4

    ensure_key_in_metadata(metadata)
    assert [value for key, value in metadata if key == HEADER] == result


def test_interceptor_adds_missing_metadata() -> None:
    details = ClientCallDetails(b"/test.Service/Call", 1.5, None, None, True)

    async def continuation(call_details: ClientCallDetails, request: bytes) -> bytes:
        metadata = call_details.metadata
        assert metadata is not None
        assert UUID(metadata[HEADER]).version == 4
        assert call_details._replace(metadata=None) == details
        return request

    result = asyncio.run(IdempotencyKeyInterceptor().intercept_unary_unary(continuation, details, b"request"))
    assert result == b"request"
