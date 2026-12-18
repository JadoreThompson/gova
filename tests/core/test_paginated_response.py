from core.schema import PaginatedResponse


def test_paginated_response_serializes_pagination_metadata_and_items():
    response = PaginatedResponse[int](
        page=2,
        size=2,
        has_next=True,
        data=[3, 4],
    )

    assert response.model_dump() == {
        "page": 2,
        "size": 2,
        "has_next": True,
        "data": [3, 4],
    }
