from coda.apps.blocklist.models import BlockList
from coda.apps.journals.models import Journal
from coda.apps.publishers.models import Publisher
from coda.checks.checklist import CheckFailed, CheckResult, CheckSuccessful, CheckWarning
from coda.domain.fundingrequest import FundingRequest, TPublication
from coda.domain.publication import Monograph, Publication


class BlockCheck:
    params: dict[str, str | int] = {}
    expensive = False

    @property
    def name(self) -> str:
        return "Blocklist Check"

    @property
    def description(self) -> str:
        return "Check if a publisher or journal is on the blocklist."

    def __call__(self, fundingrequest: FundingRequest[TPublication]) -> CheckResult:
        blocklist = BlockList.objects.get()
        publication = fundingrequest.publication
        if isinstance(publication, Publication):
            journal = Journal.objects.get(pk=publication.journal)
            publisher = journal.publisher

            results: list[CheckFailed | CheckWarning] = []
            blocked_journal = blocklist.get_blocked_journal(journal)
            if blocked_journal:
                if blocked_journal.needs_review():
                    results.append(self.journal_blocked_warning(journal))
                else:
                    results.append(self.journal_blocked_result(journal))

            if blocklist.is_publisher_blocked(publisher):
                results.append(self.publisher_blocked_result(publisher))

            if not results:
                return CheckSuccessful(message="Journal and publisher are not on the blocklist")

            message = ". ".join(result.message for result in results)
            if any(isinstance(result, CheckFailed) for result in results):
                return CheckFailed(message=message)
            return CheckWarning(message=message)

        elif isinstance(publication, Monograph):
            publisher = Publisher.objects.get(pk=publication.publisher)
            if blocklist.is_publisher_blocked(publisher):
                return self.publisher_blocked_result(publisher)

            return CheckSuccessful(message="Monograph publisher is not on the blocklist")

        else:
            raise ValueError("Invalid publication type")

    def journal_blocked_result(self, journal: Journal) -> CheckFailed:
        return CheckFailed(message=f'Journal "{journal.title}" is on the blocklist')

    def journal_blocked_warning(self, journal: Journal) -> CheckWarning:
        return CheckWarning(
            message=f'Journal "{journal.title}" is on the blocklist, but needs a review'
        )

    def publisher_blocked_result(self, publisher: Publisher) -> CheckFailed:
        return CheckFailed(message=f"Publisher {publisher.name} is on the blocklist")
