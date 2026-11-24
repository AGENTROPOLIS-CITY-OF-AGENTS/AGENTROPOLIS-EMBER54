"""Offline EMBER54 P0. No network, credentials, real payments or model calls."""
import sqlite3, json, hashlib
from contextlib import contextmanager

NANOS_PER_USD = 1_000_000_000
# Illustrative, unverified rate card: $0.10/$0.50 per million tokens.
INPUT_RATE, OUTPUT_RATE = 100, 500  # nano-USD per token
CAP = 9 * NANOS_PER_USD  # leave $1 buffer below $10

def amount(x):
    if type(x) is not int or x < 0: raise ValueError('nonnegative integer required')
    return x

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

class Ledger:
    def __init__(self, path=':memory:', cap=CAP):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS config(cap INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS workers(id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, capability TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, worker TEXT NOT NULL, maximum INTEGER NOT NULL, cost INTEGER NOT NULL DEFAULT 0, reward INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL, output_hash TEXT);
        CREATE TABLE IF NOT EXISTS receipts(seq INTEGER PRIMARY KEY, event TEXT NOT NULL, payload TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
        ''')
        with self.tx():
            row = self.db.execute('SELECT cap FROM config').fetchone()
            if row is None: self.db.execute('INSERT INTO config VALUES (?)',(amount(cap),))
            elif row[0] != cap: raise ValueError('cap differs from persisted configuration')
    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK'); raise
    def receipt(self,event,payload):
        row=self.db.execute('SELECT seq,hash FROM receipts ORDER BY seq DESC LIMIT 1').fetchone()
        seq,prev=(row[0]+1,row[1]) if row else (1,'0'*64)
        h=digest([seq,event,payload,prev])
        self.db.execute('INSERT INTO receipts VALUES (?,?,?,?,?)',(seq,event,json.dumps(payload,sort_keys=True),prev,h))
    def register(self,worker,capability='extract'):
        # Trusted local operator only; not actual ENTITY54 authentication.
        with self.tx():
            self.db.execute('INSERT INTO workers VALUES (?,1,?)',(worker,capability))
            self.receipt('register',{'worker':worker,'capability':capability})
    def totals(self):
        reserved,cost,reward=self.db.execute("SELECT COALESCE(SUM(CASE WHEN state='reserved' THEN maximum ELSE 0 END),0),COALESCE(SUM(cost),0),COALESCE(SUM(reward),0) FROM tasks").fetchone()
        return dict(reserved=reserved,cost=cost,reward=reward,available=self.db.execute('SELECT cap FROM config').fetchone()[0]-reserved-cost-reward)
    def reserve(self,task,worker,capability,maximum):
        maximum=amount(maximum)
        with self.tx():
            if self.db.execute('SELECT enabled,capability FROM workers WHERE id=?',(worker,)).fetchone() != (1,capability): raise PermissionError('unauthorized worker or capability')
            if maximum>self.totals()['available']: raise ValueError('budget exceeded')
            self.db.execute("INSERT INTO tasks(id,worker,maximum,state) VALUES (?,?,?,'reserved')",(task,worker,maximum))
            self.receipt('reserve',dict(task=task,worker=worker,maximum=maximum,capability=capability))
    def finalize(self,task,input_tokens,output_tokens,output,expected,reward):
        # Demo uses exact-match reference verification, not LLM self-attestation.
        cost=amount(input_tokens)*INPUT_RATE+amount(output_tokens)*OUTPUT_RATE
        reward=amount(reward)
        verified=output==expected
        paid=reward if verified else 0
        with self.tx():
            row=self.db.execute('SELECT worker,maximum,state FROM tasks WHERE id=?',(task,)).fetchone()
            if not row or row[2]!='reserved': raise ValueError('unknown or already finalized task')
            if cost+paid>row[1]: raise ValueError('actual exceeds reservation; offline demo cannot reconcile overrun')
            state='verified' if verified else 'failed'
            h=digest(output)
            self.db.execute('UPDATE tasks SET cost=?,reward=?,state=?,output_hash=? WHERE id=?',(cost,paid,state,h,task))
            self.receipt('finalize',dict(task=task,worker=row[0],cost=cost,reward=paid,state=state,output_hash=h,rate_card='illustrative-v1',input_tokens=input_tokens,output_tokens=output_tokens))
        return dict(task=task,state=state,cost=cost,reward=paid)
    def accrued(self):
        return dict(self.db.execute('SELECT worker,SUM(reward) FROM tasks GROUP BY worker').fetchall())
    def verify_chain(self):
        prev='0'*64; expected=1
        for seq,event,payload,p,h in self.db.execute('SELECT seq,event,payload,prev,hash FROM receipts ORDER BY seq'):
            if seq!=expected or p!=prev or h!=digest([seq,event,json.loads(payload),p]): return False
            prev=h; expected+=1
        return True

def demo():
    ledger=Ledger()
    for i in range(3): ledger.register(f'ember-{i}')
    for i in range(12):
        worker=f'ember-{i%3}'; task=f'task-{i}'
        ledger.reserve(task,worker,'extract',300_000)
        # Synthetic invoice fixtures; no model is invoked.
        result={'total_cents':100+i}; reference={'total_cents':100+i if i!=11 else 999}
        ledger.finalize(task,800,200,result,reference,50_000)
    print(json.dumps(dict(mode='OFFLINE_SIMULATION',real_spend_usd=0,totals_nano_usd=ledger.totals(),accrued_nano_usd=ledger.accrued(),receipt_chain_valid=ledger.verify_chain()),indent=2))

if __name__=='__main__': demo()
