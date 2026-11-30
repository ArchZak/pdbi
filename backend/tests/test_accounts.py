import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from unittest.mock import patch
from uuid import uuid4

from moto import mock_aws

from accounts import Accounts, KeyConflict, Limited, create_local_table


@mock_aws
class AccountQuotas(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ACCOUNT_TABLE="accounts", AWS_DEFAULT_REGION="us-east-1")
        env.start()
        self.addCleanup(env.stop)
        create_local_table()

    def test_four_simultaneous_clicks_and_sliding_expiration(self):
        alice = {"issuer":"test", "subject":"alice"}
        clients = [Accounts(alice) for _ in range(4)]
        keys = [str(uuid4()) for _ in clients]
        query = {"organism":9606, "motif":"ACD"}
        gate = Barrier(4)
        # Moto uses in-process snapshots. Serialize its transaction execution as
        # DynamoDB does, while forcing all callers to race on the same revision.
        writes = Lock()
        def submit(i):
            client = clients[i]
            transact = client.db.transact_write_items
            first = True
            def commit(**kwargs):
                nonlocal first
                if first:
                    first = False
                    gate.wait(timeout=5)
                with writes:
                    return transact(**kwargs)
            with patch.object(client.db, "transact_write_items", commit):
                try:
                    client.reserve("queries", keys[i], query)
                    return True
                except Limited as exc:
                    self.assertEqual(exc.seconds, 60)
                    return False
        with patch("accounts.time.time_ns", return_value=100_000_000_000), ThreadPoolExecutor(4) as pool:
            ok = list(pool.map(submit, range(4)))
            self.assertEqual(sum(ok), 3)
            client = clients[0]
            prior = keys[ok.index(True)]
            client.reserve("queries", prior, query)
            with self.assertRaises(KeyConflict):
                client.reserve("queries", prior, dict(query, motif="XYZ"))
            self.assertEqual(len(client.history(None)[0]), 3)
            client.hide(prior)
            client.reserve("queries", prior, query)
            self.assertEqual(len(client.history(None)[0]), 2)
            bob = Accounts(dict(alice, subject="bob"))
            for key in keys[:3]:
                bob.reserve("queries", key, query)
            self.assertEqual(len(bob.history(None)[0]), 3)
        with patch("accounts.time.time_ns", return_value=159_999_000_000):
            with self.assertRaises(Limited) as limited:
                client.reserve("queries", keys[ok.index(False)], query)
            self.assertEqual(limited.exception.seconds, 1)
        with patch("accounts.time.time_ns", return_value=160_000_000_000):
            client.reserve("queries", keys[ok.index(False)], query)

    def test_history_paging_and_separate_allowances(self):
        a = Accounts({"issuer":"test","subject":"alice"})
        with patch.dict(os.environ, LIMIT_QUERIES="20", LIMIT_READS="1", LIMIT_WRITES="1"):
            a.reserve("reads")
            with self.assertRaises(Limited):
                a.reserve("reads")
            a.reserve("writes")
            a.reserve("polls")
            for i in range(17):
                with patch("accounts.time.time_ns", return_value=(i+1)*1_000_000):
                    a.reserve("queries", str(uuid4()), {"organism":i+1})
        first, cursor = a.history(None)
        last, cursor = a.history(cursor)
        self.assertIsNone(cursor)
        self.assertEqual([i["query"]["organism"] for i in first + last], list(range(17,0,-1)))
