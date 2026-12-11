from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier, Event

import pytest
from django.db import connection, connections, transaction

from billing.models import BillingRecord
from billing.services import bill_session, end_session
from config.api import BusinessError
from consultations.models import ConsultationSession
from consultations.services import start_session
from consultations.state import State
from wallets.models import Wallet, WalletTransaction
from wallets.services import initiate_recharge, resolve_recharge

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def require_postgresql():
    assert connection.vendor == "postgresql"


def database_worker(work):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '5s'")
            cursor.execute("SET statement_timeout = '8s'")
        return work()
    finally:
        connections.close_all()


def concurrently(*operations):
    barrier = Barrier(len(operations), timeout=10)

    def run(operation):
        barrier.wait()
        return operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as executor:
        results = [
            executor.submit(database_worker, lambda op=op: run(op)) for op in operations
        ]
        return [result.result(timeout=15) for result in results]


def test_concurrent_successful_callbacks(owner):
    recharge = initiate_recharge(owner, Decimal("250"))

    def callback():
        return resolve_recharge(recharge.reference, "SUCCESS").status

    assert concurrently(callback, callback) == ["SUCCESS", "SUCCESS"]
    assert Wallet.objects.get(user=owner).balance == 250
    assert WalletTransaction.objects.filter(recharge=recharge).count() == 1


def test_concurrent_billing_charges_each_minute_once(running, owner, clock):
    session = running()
    clock(minutes=3)

    def tick():
        return bill_session(session.pk).newly_billed_minutes

    assert sorted(concurrently(tick, tick)) == [0, 3]
    assert BillingRecord.objects.filter(session=session).count() == 3
    assert WalletTransaction.objects.filter(kind="DEBIT").count() == 3
    assert Wallet.objects.get(user=owner).balance == 100


def test_concurrent_starts_only_one_wins(accepted, fund, owner):
    fund("250")
    first, second = accepted(), accepted()

    def start(session_id):
        try:
            return start_session(session_id, owner).state
        except BusinessError as exc:
            return exc.get_codes()

    assert set(concurrently(lambda: start(first.pk), lambda: start(second.pk))) == {
        "IN_PROGRESS",
        "active_session",
    }
    assert (
        ConsultationSession.objects.filter(owner=owner, state=State.IN_PROGRESS).count()
        == 1
    )


@pytest.mark.parametrize("end_first", [True, False])
def test_manual_end_and_tick_share_session_lock(running, owner, clock, end_first):
    session = running()
    clock(minutes=2, seconds=30)
    started_second = Event()

    def end():
        return end_session(session.pk, owner)

    def tick():
        return bill_session(session.pk)

    first, second = (end, tick) if end_first else (tick, end)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with transaction.atomic():
            ConsultationSession.objects.select_for_update().get(pk=session.pk)

            def run_second():
                started_second.set()
                return second()

            pending = executor.submit(database_worker, run_second)
            assert started_second.wait(timeout=5)
            first_result = first()
        second_result = pending.result(timeout=15)
    tick_result = second_result if end_first else first_result
    assert tick_result.newly_billed_minutes == (0 if end_first else 2)
    session.refresh_from_db()
    assert session.state == State.COMPLETED
    assert session.ended_by == "USER"
    assert session.billed_minutes == 2
    assert BillingRecord.objects.filter(session=session).count() == 2
    assert Wallet.objects.get(user=owner).balance == 150
