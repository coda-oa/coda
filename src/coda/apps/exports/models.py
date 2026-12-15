from typing import ClassVar

from django.db import models
from django.utils.text import slugify


class FundingRequestCSVExport(models.Model):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    filters = models.JSONField(help_text="Filter criteria used to generate this export")
    record_count = models.IntegerField(help_text="Number of rows in export at creation time")
    csv_content = models.TextField(
        blank=True,
        default="",
        help_text="Generated CSV snapshot; empty string means the artifact is unavailable",
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name = "Funding Request CSV Export"
        verbose_name_plural = "Funding Request CSV Exports"

    @property
    def download_filename(self) -> str:
        """Filename for the downloadable CSV artifact."""
        return f"{slugify(self.name) or 'export'}-{self.id}.csv"

    @property
    def period_text(self) -> str:
        """Return the export period line for either stored vocabulary.

        New rows store ``start_date``/``end_date``. Legacy rows store
        ``period_start``/``period_end``. This property only reads keys. It does
        not validate the row against ``ExportFiltersDto``.
        """
        filters = self.filters or {}
        start = filters["start_date"] if "start_date" in filters else filters.get("period_start")
        end = filters["end_date"] if "end_date" in filters else filters.get("period_end")
        if start and end:
            return f"{start} to {end}"
        return start or end or ""

    def __str__(self) -> str:
        return f"{self.name} ({self.created_at.strftime('%Y-%m-%d')})"
