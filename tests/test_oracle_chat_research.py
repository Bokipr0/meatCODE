# Last updated: 2026-10-29 · Codex · explicit chat consent, immutable turns, ordering and erasure.
from pathlib import Path
import sys,os,uuid,unittest
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'server')]
import user_research as research


def payload():
 return {'session_id':str(uuid.uuid4()),'consent':True,'consent_version':research.CONSENT_VERSION,'full_chat_consent':True,'turn_id':str(uuid.uuid4()),'conversation_id':str(uuid.uuid4()),'turn_index':1,'question':'<private question>','answer':'','status':'submitted','revision':0,'source_ids':[],'truncated':False}


class ValidationTests(unittest.TestCase):
 def test_new_explicit_chat_consent_is_mandatory(self):
  for change in ({'full_chat_consent':False},{'full_chat_consent':1},{'consent_version':'2026-10-29'},{'consent':False}):
   p=payload();p.update(change)
   with self.assertRaises(research.InputError):research.validate_chat(p)
 def test_text_identity_and_citations_are_bounded(self):
  for change in ({'question':''},{'question':'x'*12001},{'answer':'x'*64001},{'revision':True},{'source_ids':[True]},{'source_ids':list(range(1,102))},{'question':'bad\x00text'},{'prompt':'extra'},{'truncated':1}):
   p=payload();p.update(change)
   with self.assertRaises(research.InputError):research.validate_chat(p)
  p=payload();p['answer']='a'*64000;research.validate_chat(p)


@unittest.skipUnless(os.environ.get('USER_RESEARCH_TEST_DB_URL'),'Rollback-only database checks are opt-in.')
class DatabaseTests(unittest.TestCase):
 def setUp(self):
  import psycopg2
  self.conn=psycopg2.connect(os.environ['USER_RESEARCH_TEST_DB_URL'],connect_timeout=5);self.cur=self.conn.cursor();self.cur.execute("SET LOCAL statement_timeout='5s'; SET LOCAL lock_timeout='3s'")
  self.p=payload();self.sid,self.turn=research.validate_chat(self.p)
 def tearDown(self):self.conn.rollback();self.conn.close()
 def test_denver_cadence_and_rating_belong_to_one_session(self):
  def send(sid,status,answer):
   turn=dict(self.turn,turn_id=str(uuid.uuid4()),conversation_id=str(uuid.uuid4()),turn_index=1,
             tester_label='Fixture',status=status,answer=answer)
   return turn,research._write_chat(self.cur,'prod',sid,turn)
  def rate(sid,turn,value='helpful'):
   return research._save_answer_rating(self.cur,'prod',sid,turn['turn_id'],value,25)
  first,ack=send(self.sid,'complete','First')
  self.assertNotIn('rate_answer',ack)
  for state in ('clarification','failed','interrupted','submitted'):
   self.assertNotIn('rate_answer',send(self.sid,state,'Other')[1])
  self.assertNotIn('rate_answer',send(self.sid,'complete',' \n')[1])
  second,ack=send(self.sid,'complete','Second')
  self.assertEqual(ack['rate_answer'],2)
  self.assertNotIn('rate_answer',research._write_chat(self.cur,'prod',self.sid,second))
  other=str(uuid.uuid4())
  self.assertNotIn('rate_answer',send(other,'complete','Fresh session')[1])
  for sid,turn in [(other,second),(self.sid,first)]:
   with self.assertRaises(research.InputError):rate(sid,turn)
  self.assertTrue(rate(self.sid,second)['ok']);self.assertTrue(rate(self.sid,second)['ok'])
  with self.assertRaises(research.InputError):rate(self.sid,second,'neutral')
  self.cur.execute('SELECT rating,context FROM user_research.feedback WHERE event_id=%s',(second['turn_id'],))
  rating,ctx=self.cur.fetchone();self.assertEqual((rating,ctx['turn_id'],ctx['conversation_id'],ctx['answer_number']),('helpful',second['turn_id'],second['conversation_id'],2))
  self.assertNotIn('rate_answer',send(self.sid,'complete','Third')[1])
  self.assertEqual(send(self.sid,'complete','Fourth')[1]['rate_answer'],4)
  research._withdraw(self.cur,'prod',self.sid)
  with self.assertRaises(research.InputError):rate(self.sid,second)
 def test_terminal_response_cannot_be_overwritten_by_delayed_checkpoints(self):
  research._write_chat(self.cur,'prod',self.sid,self.turn)
  final=dict(self.turn,status='complete',revision=2,answer='actual answer',source_ids=[1,2]);research._write_chat(self.cur,'prod',self.sid,final)
  research._write_chat(self.cur,'prod',self.sid,dict(self.turn,revision=1,answer='partial'))
  self.cur.execute('SELECT status,answer,revision FROM user_research.oracle_turns WHERE turn_id=%s AND environment=%s',(self.turn['turn_id'],'prod'))
  self.assertEqual(self.cur.fetchone(),('complete','actual answer',2))
 def test_conversation_ownership_identity_and_withdrawal(self):
  research._write_chat(self.cur,'prod',self.sid,self.turn)
  with self.assertRaises(research.InputError):research._write_chat(self.cur,'prod',self.sid,dict(self.turn,question='different'))
  with self.assertRaises(research.InputError):research._write_chat(self.cur,'prod',str(uuid.uuid4()),dict(self.turn,turn_id=str(uuid.uuid4()),turn_index=2))
  research._withdraw(self.cur,'prod',self.sid)
  self.cur.execute('SELECT count(*) FROM user_research.oracle_turns WHERE session_id=%s AND environment=%s',(self.sid,'prod'));self.assertEqual(self.cur.fetchone()[0],0)
  with self.assertRaises(research.WithdrawnError):research._write_chat(self.cur,'prod',self.sid,self.turn)

if __name__=='__main__':unittest.main()
