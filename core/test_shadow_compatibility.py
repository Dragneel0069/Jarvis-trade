"""Keep the scanner version allowlist explicit and verify fail-closed guards."""
import copy, time, unittest
from aurora_shadow import Blocked, fresh_state, new_ledger, poll
from test_shadow import C, MT, fixture

class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.mt=MT(); self.now=time.time()
        self.state,self.row,self.model=fixture(self.mt,self.now)
    def run_poll(self, latest=None):
        return poll(self.mt,C,new_ledger(C),self.state,lambda:self.state if latest is None else latest,self.now)
    def test_previous_scanner_supported(self):
        self.state['version']='3.1.7'
        ledger,rows=self.run_poll()
        self.assertEqual(rows[0]['status'],'SHADOW OPEN')
        self.assertIsNotNone(ledger['position'])
    def test_current_scanner_supported(self):
        self.state['version']='3.1.8'
        ledger,rows=self.run_poll()
        self.assertEqual(rows[0]['status'],'SHADOW OPEN')
    def test_one_click_scanner_supported(self):
        self.state['version']='3.1.9'
        ledger,rows=self.run_poll()
        self.assertEqual(rows[0]['status'],'SHADOW OPEN')
    def test_unverified_versions_rejected(self):
        for version in ('3.1.6','3.1.10','4.0.0',None,318,{},'3.1.8-beta'):
            with self.subTest(version=version):
                self.state['version']=version
                with self.assertRaisesRegex(Blocked,'Unsupported Aurora scanner version'):
                    self.run_poll()
    def test_unsupported_version_on_reread_rejected(self):
        latest=copy.deepcopy(self.state); latest['version']='3.1.10'
        with self.assertRaisesRegex(Blocked,'Unsupported Aurora scanner version'):
            self.run_poll(latest)
    def test_wrong_account_still_rejected(self):
        self.state['connection']['login']+=1
        with self.assertRaisesRegex(Blocked,'Wrong account'):
            self.run_poll()
    def test_non_demo_still_rejected(self):
        self.state['connection']['account_type']='real'
        with self.assertRaises(Blocked): self.run_poll()
    def test_stale_state_still_rejected(self):
        self.state['worker_age']=16
        with self.assertRaisesRegex(Blocked,'not fresh'):
            self.run_poll()
    def test_expired_complete_still_not_eligible(self):
        self.model['stage']='EXPIRED'
        ledger,rows=self.run_poll()
        self.assertEqual(rows,[]); self.assertIsNone(ledger['position'])

if __name__=='__main__': unittest.main(verbosity=2)
