"""Custom pagination inside the standard envelope.

Query params: ?page=1&page_size=20 (page_size capped at 200).
Response data shape: {"count", "next", "previous", "results"}.
"""
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class EnvelopePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200

    def paginate_list(self, queryset, serializer_class, request, view=None):
        """Paginate a queryset with a serializer — for pure APIView classes
        (GenericAPIView's paginate_queryset helper is deliberately not used)."""
        page = self.paginate_queryset(queryset, request, view=view)
        data = serializer_class(page, many=True).data if page is not None else serializer_class(queryset, many=True).data
        return self.get_paginated_response(data)

    def get_paginated_response(self, data):
        return Response(
            {
                "success": True,
                "message": "Fetched successfully.",
                "data": {
                    "count": self.page.paginator.count,
                    "next": self.get_next_link(),
                    "previous": self.get_previous_link(),
                    "results": data,
                },
                "errors": None,
            }
        )
