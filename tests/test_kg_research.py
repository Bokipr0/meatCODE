# Last updated: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · Graph Oracle research logs: validation, storage, lifecycle events, erasure.
"""kg_research mirrors the classic Oracle chat capture for the Knowledge Graph Oracle. Database checks are opt-in and
rollback-only (USER_RESEARCH_TEST_DB_URL), like tests/test_oracle_chat_research.py; never point them at production."""
from pathlib import Path
import os, sys, uuid, unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'server')]
import user_research as research
import kg_research as kg
import research_http


def payload(**change):
    p = {'session_id': str(uuid.uuid4()), 'consent': True, 'consent_version': research.CONSENT_VERSION, 'full_chat_consent': True,
         'turn_id': str(uuid.uuid4()), 'conversation_id': str(uuid.uuid4()), 'turn_index': 1, 'question': 'burger flavour',
         'answer': '', 'status': 'submitted', 'revision': 0, 'entity_ids': [], 'truncated': False}
    p.update(change)
    return p


COMPLETE = dict(status='complete', revision=1, answer='Combine [cysteine] with [ribose]. Next step: run GC-MS.',
                answer_detail='Working from: roasted note.', entity_ids=['cysteine', 'ribose', 'cysteine'], topic='roasted notes in a burger',
                search_phrase='Maillard roasted notes cysteine ribose', question_type='FORMULATION',
                parameters=[{'name': 'Target note', 'value': 'roasted', 'status': 'given'}], retrieval='lightrag_query',
                supplemented=True, supplement_note='Strecker background', evidence_count=27, map_id=str(uuid.uuid4()),
                map_title='Roasted notes', map_stages={'Precursors': ['cysteine', 'ribose']}, graph_version='abc123', duration_ms=8200)


class ValidationTests(unittest.TestCase):
    def test_consent_and_chat_text_choice_are_mandatory(self):
        for change in ({'full_chat_consent': False}, {'consent': False}, {'consent_version': '2026-10-29'}):
            with self.assertRaises(research.InputError):
                kg.validate_chat(payload(**change))

    def test_complete_turn_keeps_all_graph_fields(self):
        sid, turn = kg.validate_chat(payload(**COMPLETE))
        self.assertEqual(turn['entity_ids'], ['cysteine', 'ribose'])             # de-duplicated, order kept
        for key in ('topic', 'search_phrase', 'question_type', 'retrieval', 'supplemented', 'supplement_note', 'evidence_count',
                    'map_id', 'map_title', 'map_stages', 'graph_version', 'duration_ms', 'answer_detail'):
            self.assertEqual(turn[key], COMPLETE[key])
        self.assertEqual(turn['parameters'], COMPLETE['parameters'])

    def test_bounds_and_unknown_fields_are_rejected(self):
        for change in ({'question': ''}, {'question': 'x' * 12001}, {'answer': 'x' * 64001}, {'answer_detail': 'x' * 16001},
                       {'entity_ids': ['x'] * 0 + [str(i) for i in range(101)]}, {'entity_ids': [1]}, {'topic': 'x' * 301},
                       {'question_type': 'CHAT'}, {'retrieval': 'guess'}, {'ask_action': 'tell'}, {'ask_options': ['a'] * 7 + ['b']},
                       {'map_id': 'not-a-uuid'}, {'map_stages': {'Sauces': ['x']}}, {'map_stages': {'Precursors': ['a', 'b', 'c', 'd']}},
                       {'parameters': [{'name': 'pH', 'status': 'guessed'}]}, {'evidence_count': 1001}, {'duration_ms': -1},
                       {'supplemented': 'yes'}, {'status': 'done'}, {'error_code': 'boom'}, {'question': 'bad\x00text'}, {'prompt': 'extra'}):
            with self.assertRaises(research.InputError, msg=str(change)[:60]):
                kg.validate_chat(payload(**change))

    def test_clarification_turn(self):
        sid, turn = kg.validate_chat(payload(status='clarification', revision=1, answer='Which side?\nOptions: a | b',
                                             ask_action='clarify', ask_options=['Maillard and roasted notes', 'Off-notes']))
        self.assertEqual((turn['ask_action'], turn['ask_options']), ('clarify', ['Maillard and roasted notes', 'Off-notes']))

    def test_feedback_needs_a_rating_or_a_comment_and_text_needs_the_chat_choice(self):
        base = {'session_id': str(uuid.uuid4()), 'event_id': str(uuid.uuid4()), 'consent': True,
                'consent_version': research.CONSENT_VERSION, 'category': 'map'}
        with self.assertRaises(research.InputError):
            kg.validate_feedback(dict(base))
        with self.assertRaises(research.InputError):
            kg.validate_feedback(dict(base, comment='Wrong precursor'))
        with self.assertRaises(research.InputError):
            kg.validate_feedback(dict(base, rating='helpful', category='science'))
        sid, feedback, _ = kg.validate_feedback(dict(base, rating='helpful', map_id=str(uuid.uuid4())))
        self.assertEqual(feedback['rating'], 'helpful')
        sid, feedback, _ = kg.validate_feedback(dict(base, comment=' Wrong precursor ', full_chat_consent=True, entity_ids=['cysteine']))
        self.assertEqual((feedback['comment'], feedback['context']['entity_ids']), ('Wrong precursor', ['cysteine']))

    def test_routes_exist_behind_the_same_production_gate(self):
        self.assertEqual(research_http._POST_ROUTES['/api/research/kg-chat'], 'write_kg_chat')
        self.assertEqual(research_http._POST_ROUTES['/api/research/kg-feedback'], 'write_kg_feedback')
        self.assertTrue(callable(research.write_kg_chat) and callable(research.write_kg_feedback))


@unittest.skipUnless(os.environ.get('USER_RESEARCH_TEST_DB_URL'), 'Rollback-only database checks are opt-in.')
class DatabaseTests(unittest.TestCase):
    def setUp(self):
        import psycopg2
        self.conn = psycopg2.connect(os.environ['USER_RESEARCH_TEST_DB_URL'], connect_timeout=5)
        self.cur = self.conn.cursor()
        self.p = payload()

    def tearDown(self):
        self.conn.rollback()
        self.conn.close()

    def write(self, **change):
        sid, turn = kg.validate_chat(dict(self.p, **change))
        return kg._write_chat(self.cur, 'prod', sid, turn)

    def one(self, sql, *args):
        self.cur.execute(sql, args)
        return self.cur.fetchone()

    def test_submit_then_complete_stores_every_field_and_two_events(self):
        self.assertEqual(self.write()['accepted'], 1)
        self.assertEqual(self.write(**COMPLETE)['accepted'], 1)
        row = self.one('''SELECT status,answer,answer_detail,entity_ids,topic,search_phrase,question_type,parameters,retrieval,supplemented,
                          supplement_note,evidence_count,map_title,map_stages,graph_version,duration_ms,answer_number,skipped
                          FROM kg_research.oracle_turns WHERE turn_id=%s''', self.p['turn_id'])
        self.assertEqual(row[:7], ('complete', COMPLETE['answer'], COMPLETE['answer_detail'], ['cysteine', 'ribose'],
                                   COMPLETE['topic'], COMPLETE['search_phrase'], 'FORMULATION'))
        self.assertEqual(row[7], COMPLETE['parameters'])
        self.assertEqual(row[8:], ('lightrag_query', True, 'Strecker background', 27, 'Roasted notes',
                                   {'Precursors': ['cysteine', 'ribose']}, 'abc123', 8200, 1, False))
        self.cur.execute('SELECT name,duration_ms,evidence_count FROM kg_research.events WHERE turn_id=%s ORDER BY name', (self.p['turn_id'],))
        self.assertEqual(self.cur.fetchall(), [('kg.completed', 8200, 27), ('kg.submitted', None, None)])

    def test_terminal_answers_are_immutable_and_retries_add_no_events(self):
        self.write(); self.write(**COMPLETE)
        self.assertEqual(self.write(**dict(COMPLETE, revision=2, answer='changed'))['accepted'], 0)
        self.assertEqual(self.one('SELECT answer FROM kg_research.oracle_turns WHERE turn_id=%s', self.p['turn_id'])[0], COMPLETE['answer'])
        self.assertEqual(self.one('SELECT count(*) FROM kg_research.events WHERE turn_id=%s', self.p['turn_id'])[0], 2)

    def test_clarification_and_failure_events(self):
        self.write(); self.write(status='clarification', revision=1, answer='Which side?', ask_action='clarify', ask_options=['a', 'b'])
        other = dict(turn_id=str(uuid.uuid4()), turn_index=2)
        self.write(**other); self.write(**dict(other, status='failed', revision=1, error_code='model_unavailable', duration_ms=900))
        self.cur.execute('SELECT name,error_code FROM kg_research.events WHERE session_id=%s ORDER BY name', (self.p['session_id'],))
        self.assertEqual(self.cur.fetchall(), [('kg.clarified', None), ('kg.failed', 'model_unavailable'), ('kg.submitted', None), ('kg.submitted', None)])

    def test_another_session_cannot_write_into_a_conversation(self):
        self.write()
        with self.assertRaises(research.InputError):
            self.write(session_id=str(uuid.uuid4()), turn_id=str(uuid.uuid4()), turn_index=2)

    def test_feedback_row_and_event(self):
        self.write()
        sid, feedback, identity = kg.validate_feedback({'session_id': self.p['session_id'], 'event_id': str(uuid.uuid4()), 'consent': True,
            'consent_version': research.CONSENT_VERSION, 'category': 'map', 'rating': 'helpful', 'turn_id': self.p['turn_id'],
            'conversation_id': self.p['conversation_id']})
        self.assertEqual(kg._write_feedback(self.cur, 'prod', sid, feedback, identity, research.CONSENT_VERSION)['accepted'], 1)
        self.assertEqual(kg._write_feedback(self.cur, 'prod', sid, feedback, identity, research.CONSENT_VERSION)['duplicate'], 1)
        self.assertEqual(self.one("SELECT rating,category,context->>'turn_id' FROM kg_research.feedback WHERE session_id=%s", sid),
                         ('helpful', 'map', self.p['turn_id']))
        self.assertEqual(self.one("SELECT count(*) FROM kg_research.events WHERE session_id=%s AND name='kg.feedback'", sid)[0], 1)

    def test_withdrawal_erases_graph_logs_and_blocks_late_writes(self):
        self.write(); self.write(**COMPLETE)
        research._withdraw(self.cur, 'prod', self.p['session_id'])
        for table in ('oracle_turns', 'events', 'feedback'):
            self.assertEqual(self.one('SELECT count(*) FROM kg_research.' + table + ' WHERE session_id=%s', self.p['session_id'])[0], 0)
        with self.assertRaises(research.WithdrawnError):
            self.write(turn_id=str(uuid.uuid4()), turn_index=2)

    def test_development_rows_are_refused_by_the_database(self):
        import psycopg2
        sid, turn = kg.validate_chat(self.p)
        with self.assertRaises(psycopg2.Error):
            kg._write_chat(self.cur, 'dev', sid, turn)


if __name__ == '__main__':
    unittest.main()
