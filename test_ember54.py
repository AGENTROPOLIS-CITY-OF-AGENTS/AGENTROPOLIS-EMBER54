import unittest, sqlite3, tempfile, os
from ember54 import Ledger

class Tests(unittest.TestCase):
    def setUp(self): self.l=Ledger(cap=300_000); self.l.register('worker')
    def reserve(self): self.l.reserve('t','worker','extract',200_000)
    def test_denial(self):
        with self.assertRaises(PermissionError): self.l.reserve('t','unknown','extract',10)
    def test_wrong_capability(self):
        with self.assertRaises(PermissionError): self.l.reserve('t','worker','pay',10)
    def test_budget(self):
        self.reserve()
        with self.assertRaises(ValueError): self.l.reserve('t2','worker','extract',100_001)
    def test_duplicate(self):
        self.reserve()
        with self.assertRaises(sqlite3.IntegrityError): self.l.reserve('t','worker','extract',10)
    def test_verified_reward(self):
        self.reserve(); self.l.finalize('t',100,100,{'a':1},{'a':1},50_000)
        self.assertEqual(self.l.totals(),dict(reserved=0,cost=60_000,reward=50_000,available=190_000))
    def test_failed_still_costs(self):
        self.reserve(); self.l.finalize('t',100,100,0,1,50_000)
        self.assertEqual(self.l.totals()['cost'],60_000); self.assertEqual(self.l.totals()['reward'],0)
    def test_replay(self):
        self.reserve(); self.l.finalize('t',1,1,1,1,1)
        with self.assertRaises(ValueError): self.l.finalize('t',1,1,1,1,1)
    def test_negative(self):
        with self.assertRaises(ValueError): self.l.reserve('t','worker','extract',-1)
    def test_overrun(self):
        self.reserve()
        with self.assertRaises(ValueError): self.l.finalize('t',10000,10000,1,1,1)
        self.assertEqual(self.l.totals()['reserved'],200_000)
    def test_tamper(self):
        self.reserve(); self.assertTrue(self.l.verify_chain()); self.l.db.execute("UPDATE receipts SET event='changed' WHERE seq=1"); self.assertFalse(self.l.verify_chain())
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,'ledger.db'); a=Ledger(p,300_000); a.register('w'); a.reserve('t','w','extract',200_000); a.db.close(); b=Ledger(p,300_000)
            self.assertEqual(b.totals()['available'],100_000); self.assertTrue(b.verify_chain()); b.db.close()
if __name__=='__main__': unittest.main()
