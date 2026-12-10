from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Pages de 20 éléments ; le client peut en demander jusqu'à 100 avec ?page_size=."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
