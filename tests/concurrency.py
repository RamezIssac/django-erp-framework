"""Helpers for tests that run two saves at the same moment, each in its own thread and transaction."""

import threading
import time
from contextlib import contextmanager

from django.db import connections
from django.db.models.signals import post_save


@contextmanager
def slow_commits(model):
    """Hold each new ``model`` row's transaction open for a moment after its insert."""

    def pause(created, **kwargs):
        """Sleep after the insert, before the commit."""
        if created:
            time.sleep(0.5)

    post_save.connect(pause, sender=model)
    try:
        yield
    finally:
        post_save.disconnect(pause, sender=model)


def run_at_once(*jobs):
    """Run each job in its own thread and database connection, started together; return their results."""
    barrier = threading.Barrier(len(jobs))
    results = [None] * len(jobs)

    def run(index, job):
        """Wait for the others, run the job, close this thread's connection."""
        try:
            barrier.wait()
            results[index] = job()
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(index, job)) for index, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results
