import threading
from types import SimpleNamespace

from app.learning_worker import LearningWorker


def test_lanes_overlap_with_independent_generators_and_owners():
    worker = LearningWorker(
        None,
        SimpleNamespace(learning_concurrency=3),
        None,
        object(),
        generator_factory=object,
    )
    barrier = threading.Barrier(3)
    finished = threading.Event()
    calls = []
    lock = threading.Lock()

    def process(owner, *, generator):
        with lock:
            calls.append((owner, generator))
        barrier.wait(timeout=3)
        worker._stop.set()
        finished.set()
        return True

    worker.process_once = process
    worker.start()
    try:
        assert finished.wait(timeout=4)
    finally:
        worker.close()
    assert len(calls) == 3
    assert len({owner for owner, _ in calls}) == 3
    assert len({id(generator) for _, generator in calls}) == 3


def test_injected_generator_without_factory_remains_serial():
    generator = object()
    worker = LearningWorker(
        None, SimpleNamespace(learning_concurrency=3), None, generator
    )
    seen = []

    def process(owner, *, generator):
        seen.append(generator)
        worker._stop.set()
        return True

    worker.process_once = process
    worker.start()
    worker.close()
    assert seen == [generator]


def test_heartbeat_renews_only_current_owner(api):
    from app.learning_store import claim
    from app.models import LearningJob
    from tests.conftest import login
    from tests.test_learning_api import DOCUMENT, KNOWLEDGE, seed, wire

    client, db, settings = api
    login(client)
    seed(db)
    wire(client, generator=object())
    result = client.post(
        f"/api/v1/admin/knowledge/{KNOWLEDGE}/learning-jobs",
        json={"documentId": DOCUMENT},
    )
    assert result.status_code == 202
    with db.session_factory() as session:
        job = claim(session, "owner-a", lease_seconds=30)
        session.commit()
        job_id, original = job.id, job.lease_until

    class OneTick:
        calls = 0

        def wait(self, interval):
            self.calls += 1
            return self.calls > 1

    worker = LearningWorker(db, settings, None, object())
    worker._heartbeat(job_id, "wrong-owner", OneTick())
    with db.session_factory() as session:
        assert session.get(LearningJob, job_id).lease_until == original
    worker._heartbeat(job_id, "owner-a", OneTick())
    with db.session_factory() as session:
        assert session.get(LearningJob, job_id).lease_until > original
