# Last updated: 2026-12-12 · Claude (Opus 5.5) · dev list F1/F2 on the server: tester codes instead of names, per-turn duration / variant / tester_code, ratings stored with their turn_id. Replaces test_session_name.py.
from contextlib import contextmanager
from pathlib import Path
import datetime, sys, unittest, uuid
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'server'))
import user_research as research
import research_dashboard as dashboard


class SessionCursor:
    """Just enough of user_research.sessions to exercise _session: (user_ref, clarity_ref, tester_code) per session."""
    def __init__(self): self.rows={}; self.result=None; self.calls=[]; self.rowcount=0
    def execute(self, query, args=()):
        self.calls.append((query,args))
        if 'SELECT 1 FROM' in query: self.result=None
        elif 'INSERT INTO user_research.sessions' in query: self.rows.setdefault(tuple(args[:2]),(None,None,None))
        elif 'SELECT user_ref,clarity_ref,tester_code' in query: self.result=self.rows[tuple(args)]
        elif 'UPDATE user_research.sessions SET user_ref=' in query:
            key=tuple(args[-2:]);self.rows[key]=tuple(old if old is not None else new for old,new in zip(self.rows[key],args[:3]))
        else: self.result=None
    def fetchone(self): return self.result


BROWSER={}
def journey(sid, **extra):
    # one browser reference per session, as a real tab sends
    return dict(session_id=sid,consent=True,consent_version=research.DEMO_VERSION,user_ref=BROWSER.setdefault(sid,str(uuid.uuid4())),**extra)


class TesterCodeTests(unittest.TestCase):
    def setUp(self):
        self.cur=SessionCursor()
        @contextmanager
        def transaction(_): yield self.cur
        patcher=patch.object(research,'transaction',transaction);patcher.start();self.addCleanup(patcher.stop)

    def test_a_name_from_an_older_page_is_acknowledged_but_never_stored(self):
        sid=str(uuid.uuid4())
        self.assertEqual(research.name_session('fake','prod',journey(sid,tester_label=' Alex ')),{'ok':True,'stored':False})
        self.assertNotIn('Alex',str(self.cur.calls))
        with self.assertRaises(research.InputError):research.name_session('fake','prod',journey(sid,tester_label='  '))

    def test_the_code_is_bound_to_the_session_and_cannot_be_replaced(self):
        sid,other=str(uuid.uuid4()),str(uuid.uuid4())
        research.name_session('fake','prod',journey(sid,tester_label='x',tester_code='Noga-01'))
        self.assertEqual(self.cur.rows[(sid,'prod')][2],'noga-01')
        research.name_session('fake','prod',journey(sid,tester_label='x',tester_code='noga-01'))   # retry: same code
        with self.assertRaises(research.InputError):research.name_session('fake','prod',journey(sid,tester_label='x',tester_code='yael-02'))
        research.name_session('fake','prod',journey(other,tester_label='x',tester_code='yael-02'))  # another session: its own code
        self.assertEqual((self.cur.rows[(sid,'prod')][2],self.cur.rows[(other,'prod')][2]),('noga-01','yael-02'))

    def test_a_turn_stores_answer_time_variant_and_the_sessions_code(self):
        sid=str(uuid.uuid4())
        base=journey(sid,tester_code='noga-01',full_chat_consent=True,turn_id=str(uuid.uuid4()),conversation_id=str(uuid.uuid4()),
                     turn_index=1,question='Q',answer='A',status='complete',revision=1,source_ids=[7],truncated=False)
        _,turn=research.validate_chat(dict(base,duration_ms=1234))
        self.assertEqual((turn['duration_ms'],turn['variant']),(1234,'B-abstracts'))
        research._write_chat(self.cur,'prod',sid,turn)
        sql,args=next(c for c in self.cur.calls if 'INSERT INTO user_research.oracle_turns' in c[0])
        self.assertIn('duration_ms,variant,tester_code',sql)
        self.assertIn('SELECT tester_code FROM user_research.sessions',sql)        # the code comes from the session row
        self.assertEqual(args[-4:],(1234,'B-abstracts',sid,'prod'))
        for bad in ({'duration_ms':-1},{'duration_ms':3600001},{'duration_ms':'5'},{'variant':'D-other'}):
            with self.assertRaises(research.InputError):research.validate_chat(dict(base,**bad))
        self.assertEqual(research.validate_chat(dict(base,variant='C-graph'))[1]['variant'],'C-graph')

    def test_a_rating_needs_a_code_and_stores_its_turn_id(self):
        sid,turn_id=str(uuid.uuid4()),str(uuid.uuid4())
        class RatingCursor(SessionCursor):
            def execute(self, query, args=()):
                self.calls.append((query,args))
                self.result=(uuid.uuid4(),3,2) if 'FROM user_research.oracle_turns t JOIN' in query else None
        cur=RatingCursor();cur.rowcount=1
        research._save_answer_rating(cur,'prod',sid,turn_id,'helpful',None)
        check=next(q for q,_ in cur.calls if 'FROM user_research.oracle_turns t JOIN' in q)
        self.assertIn('s.tester_code IS NOT NULL',check);self.assertNotIn('tester_label',check)
        sql,args=next(c for c in cur.calls if 'INSERT INTO user_research.feedback' in c[0])
        self.assertTrue(sql.split('VALUES')[0].rstrip().endswith('turn_id)'));self.assertEqual(args[-1],turn_id)

    def test_dashboard_shows_the_code_and_keeps_sessions_apart(self):
        first,second,browser=[str(uuid.uuid4()) for _ in range(3)]
        now=datetime.datetime.now(datetime.timezone.utc)
        class Cursor:
            def execute(self,*args):self.sql=args[0]
            def fetchall(self):
                return [(str(uuid.uuid4()),kind,now,browser,'noga-01','Input',1200,None,None,'submitted',sid,{})
                        for sid in (first,second) for kind in ('oracle.input','feedback.input')]
        cursor=Cursor();rows=dashboard.journey(cursor,'prod')['rows']
        self.assertIn('COALESCE(s.tester_code,s.tester_label)',cursor.sql)
        self.assertEqual(rows[0]['tester_label'],'noga-01')
        self.assertEqual(rows[0]['session_label'],rows[1]['session_label'])
        self.assertNotEqual(rows[0]['session_label'],rows[2]['session_label'])
        self.assertNotIn(first,str(rows))   # the session id is a deletion capability and stays private


if __name__=='__main__':unittest.main()
