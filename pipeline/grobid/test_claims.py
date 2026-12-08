import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import claims


class ClaimTests(unittest.TestCase):
    def setUp(self):
        self.quote = 'Heating cysteine with ribose increased the measured sulfur volatiles.'
        self.blocks = [{'paragraph_id': 'p00001', 'section': 'Results', 'text': self.quote}]
        self.claim = {'paragraph_id': 'p00001', 'statement': self.quote,
                      'subject': 'cysteine with ribose', 'predicate': 'increased',
                      'object': 'sulfur volatiles', 'evidence_quote': self.quote,
                      'claim_type': 'reported_finding', 'conditions': None}

    def test_fabricated_quote_and_locator_are_rejected(self):
        self.assertIsNone(claims.validate(dict(self.claim, evidence_quote='A fabricated scientific finding with no supporting text.'), self.blocks, '10.1234/test'))
        self.assertIsNone(claims.validate(dict(self.claim, paragraph_id='p99999'), self.blocks, '10.1234/test'))

    def test_ungrounded_conditions_are_rejected(self):
        self.assertIsNone(claims.validate(dict(self.claim, conditions='at 180 degrees'), self.blocks, '10.1234/test'))

    def test_source_scoped_identity_and_unreviewed_status(self):
        a = claims.validate(self.claim, self.blocks, '10.1234/a')
        b = claims.validate(self.claim, self.blocks, '10.1234/b')
        self.assertNotEqual(a['claim_id'], b['claim_id'])
        self.assertTrue(a['quote_verified'])
        self.assertFalse(a['scientific_validity_verified'])
        self.assertEqual(a['review_status'], 'candidate')

    def test_excludes_bibliography_and_preserves_tables(self):
        xml = b'<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div><head>Results</head><p>Scientific text.</p><table><row><cell>Value 3</cell></row></table></div></body><back><p>Bibliography text.</p></back></text></TEI>'
        blocks = claims.paragraphs(xml)
        self.assertEqual([b['text'] for b in blocks], ['Scientific text.', 'Value 3'])
        self.assertEqual(blocks[1]['section'], 'Results')

    def test_completed_runs_are_cached_and_keep_source(self):
        xml = ('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><p>' + self.quote + '</p></body></text></TEI>').encode()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'paper.xml'; p.write_bytes(xml)
            with patch.object(claims, 'ask', return_value={'claims': [self.claim]}) as ask:
                a = claims.extract(p, Path(d), '10.1234/a', 'abc', '42')
                b = claims.extract(p, Path(d), '10.1234/a', 'abc', '42')
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(a, b)
            self.assertEqual(a['source_id'], '42')
            self.assertEqual(len(a['claims']), 1)

    def test_uses_existing_anthropic_api_and_structured_result(self):
        answer = {'stop_reason':'tool_use','content':[{'type':'tool_use',
            'name':'extract_scientific_claims','input':{'claims':[self.claim]}}]}
        response = MagicMock()
        response.__enter__.return_value = io.BytesIO(json.dumps(answer).encode())
        with patch.object(claims.ingestion_control,'require_running'), \
             patch.object(claims,'api_key',return_value='test-private-key'), \
             patch.object(claims.urllib.request,'urlopen',return_value=response) as call:
            result = claims.ask(self.blocks,claims.MODEL,claims.BASE)
        request = call.call_args.args[0]
        self.assertEqual(request.full_url,'https://api.anthropic.com/v1/messages')
        self.assertEqual(request.get_header('X-api-key'),'test-private-key')
        payload = json.loads(request.data)
        self.assertEqual(payload['model'],'claude-haiku-5-5')
        self.assertEqual(payload['tool_choice']['name'],'extract_scientific_claims')
        self.assertNotIn('temperature',payload)   # Haiku 5.5 answers 400 to any temperature
        self.assertEqual(result['claims'],[self.claim])
        self.assertNotIn('test-private-key',request.data.decode())

    def test_local_provider_override_is_rejected_without_network(self):
        with patch.object(claims.ingestion_control,'require_running'), \
             patch.object(claims.urllib.request,'urlopen') as call:
            with self.assertRaises(ValueError):
                claims.ask(self.blocks,'qwen3.5:9b','http://localhost:11434')
            call.assert_not_called()

    def test_user_pause_prevents_anthropic_requests(self):
        with patch.object(claims.ingestion_control,'require_running',
                          side_effect=ValueError('Ingestion is paused')), \
             patch.object(claims.urllib.request,'urlopen') as call:
            with self.assertRaisesRegex(ValueError,'paused'):
                claims.ask(self.blocks,claims.MODEL,claims.BASE)
            call.assert_not_called()

    def test_old_local_claims_are_preserved_and_not_reused(self):
        xml = ('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><p>'+self.quote+'</p></body></text></TEI>').encode()
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory);p=out/'paper.xml';p.write_bytes(xml)
            old=out/'abc.claims.json';old.write_text('{"model":"qwen3.5:9b","complete":true}')
            with patch.object(claims,'ask',return_value={'claims':[self.claim]}) as call:
                result=claims.extract(p,out,'10.1234/a','abc','42')
            self.assertEqual(call.call_count,1)
            self.assertEqual(result['provider'],'anthropic')
            self.assertEqual(result['model'],'claude-haiku-5-5')
            self.assertTrue((out/'abc.anthropic.claims.json').exists())
            self.assertEqual(json.loads(old.read_text())['model'],'qwen3.5:9b')


if __name__ == '__main__':
    unittest.main()
