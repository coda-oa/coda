from collections.abc import Iterable, Sequence
from typing import Any, ClassVar, Generic, TypeVar, cast

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Model, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET
from django.views.generic import TemplateView

from coda.apps.domainqueryset import DomainQuerySet
from coda.apps.row_cards import RowCard
from coda.apps.search import SearchFieldAliases, build_search_filter
from coda.apps.version import (
    check_update as check_version_update,
)
from coda.apps.version import (
    get_branch,
    get_commit_sha,
    get_repo,
    get_version_tag,
)

EntityType = TypeVar("EntityType")


@require_GET
def check_update(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        raise PermissionDenied  # 403, not a login redirect: htmx fragment target
    branch = get_branch()
    commit_sha = get_commit_sha()
    tag = get_version_tag()
    repo = get_repo()
    update_available = check_version_update(branch, commit_sha)
    if tag:
        github_url = f"https://github.com/{repo}/releases/tag/{tag}"
    else:
        github_url = f"https://github.com/{repo}/tree/{branch}"
    return render(
        request,
        "partials/update_banner.html",
        {
            "update_available": update_available,
            "branch": branch,
            "github_url": github_url,
        },
    )


class EntityListView(Generic[EntityType], TemplateView):
    template_name = "entity_list_page.html"
    paginate_by = 10
    entity_name: str
    entity_create_url: str = ""
    use_generic_entity_filter: bool = False
    entity_filter_extra_template: str = ""
    entity_filter_helper_template: str = ""
    no_results_message: str = ""
    no_results_clear_url: str = ""

    def get_entities(self, request: HttpRequest) -> Sequence[EntityType]:
        raise NotImplementedError

    def build_row(self, entity: EntityType) -> RowCard:
        raise NotImplementedError

    def build_rows(self, entities: Iterable[EntityType]) -> list[RowCard]:
        return [self.build_row(entity) for entity in entities]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        paginator = Paginator(self.get_entities(self.request), per_page=self.paginate_by)
        page = paginator.get_page(self.request.GET.get("page"))

        entities = page.object_list
        return {
            "entity_name": self.entity_name,
            "entity_create_url": self.entity_create_url,
            "use_generic_entity_filter": self.use_generic_entity_filter,
            "entity_filter_extra_template": self.entity_filter_extra_template,
            "entity_filter_helper_template": self.entity_filter_helper_template,
            "no_results_message": self.no_results_message,
            "no_results_clear_url": self.no_results_clear_url,
            "query": self.request.GET.get("query", ""),
            "entities": entities,
            "rows": self.build_rows(entities),
            "page_obj": page,
            "search_placeholder": self.search_placeholder,
        }

    @property
    def search_placeholder(self) -> str:
        return f"Search {self.entity_name.lower()}..."


ModelType = TypeVar("ModelType", bound=Model)


class SimpleSearchEntityListView(EntityListView[EntityType], Generic[ModelType, EntityType]):
    model: type[ModelType]
    search_fields: ClassVar[list[str]] = ["name"]
    search_field_aliases: ClassVar[SearchFieldAliases | None] = None
    search_distinct: ClassVar[bool] = False
    ordering: ClassVar[list[str]] = []

    def get_base_queryset(self, request: HttpRequest) -> QuerySet[ModelType]:
        """The queryset searched and listed before any per-view filtering."""
        return self.model.objects.all()  # type: ignore[attr-defined,no-any-return]

    def filter_queryset(
        self, queryset: QuerySet[ModelType], request: HttpRequest
    ) -> QuerySet[ModelType]:
        """View-specific filtering (checkbox switches, annotations, prefetching)."""
        return queryset

    def map_entity(self, entity: ModelType) -> EntityType:
        return cast(EntityType, entity)

    def get_entities(self, request: HttpRequest) -> Sequence[EntityType]:
        search_term = request.GET.get("query", "").strip()
        queryset = self.get_base_queryset(request)

        if search_term:
            queryset = queryset.filter(
                build_search_filter(
                    search_term,
                    *self.search_fields,
                    field_aliases=self.search_field_aliases,
                )
            )
            if self.search_distinct:
                queryset = queryset.distinct()

        queryset = self.filter_queryset(queryset, request)

        order_by = self.ordering or self.search_fields
        return DomainQuerySet[ModelType, Any](queryset.order_by(*order_by), self.map_entity)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        return super().get_context_data(**kwargs) | {
            "search_prefixes": ", ".join(self.search_field_aliases or {}),
        }
