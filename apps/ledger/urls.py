from rest_framework.routers import DefaultRouter

from .views import AccountViewSet, JournalEntryViewSet, LedgerLineViewSet

router = DefaultRouter()
router.register("accounts", AccountViewSet, basename="accounts")
router.register("journal-entries", JournalEntryViewSet, basename="journal-entries")
router.register("ledger-lines", LedgerLineViewSet, basename="ledger-lines")
urlpatterns = router.urls
