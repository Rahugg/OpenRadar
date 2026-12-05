"""Absolute local client deadline with blocked synthetic transport."""
import threading
import time
import unittest
import http.client
import json
from unittest.mock import patch
from radar.inference import _http_json,_call_provider

class DeadlineTests(unittest.TestCase):
    def test_ascii_range_and_signed_table_column_are_distinct(self):
        from radar.inference import validate_grounded_output
        for values,positive in (('42-12.5 percent',True), ('42 - 12.5 percent',True),
                                ('42 -12.5 percent',False), ('42\t-12.5 percent',False),
                                ('42\n-12.5 percent',False)):
            source='The table lists samples and signed rate: '+values+'.'
            evidence={'E1':{'text':source,'url':'https://example.org/table','published_at':None}}
            def validate(negative):
                text='Измеренная доля составила '+('−' if negative else '')+'12,5 процента.'
                claim={'text':text,'kind':'claim','evidence':[{'evidence_id':'E1','quote':source}]}
                return validate_grounded_output(json.dumps({'executive_summary':text,'claims':[claim]}),
                                                evidence,language='ru')
            with self.subTest(values=values):
                self.assertTrue(validate(not positive))
                with self.assertRaisesRegex(ValueError,'unsupported numerical claim'):
                    validate(positive)

    def test_leading_decimals_separated_signs_and_percent_line_breaks(self):
        from radar.inference import validate_grounded_output
        source='The deltas were -.5 percent and - 12.5\npercent. A third delta was − 4e−3 percentage points.'
        evidence={'E1':{'text':source,'url':'https://example.org/study','published_at':None}}
        def validate(text):
            claim={'text':text,'kind':'claim','evidence':[{'evidence_id':'E1','quote':source}]}
            return validate_grounded_output(json.dumps({'executive_summary':text,'claims':[claim]}),evidence,language='ru')
        self.assertTrue(validate('Изменения составили −0,5 %, −12,5 процента и −4e−3 процентного пункта.'))
        for text in ('Изменение составило 0,5 процента.','Изменение составило 12,5 процента.',
                     'Изменение составило −12,5 единицы.','Изменение составило −4e3 процентного пункта.'):
            with self.subTest(text=text),self.assertRaisesRegex(ValueError,'unsupported numerical claim'):
                validate(text)

    def test_numeric_validation_preserves_quantity_and_percentage_unit(self):
        from radar.inference import validate_grounded_output
        source='The failure rate was 12.5 percent. The team tested 64 items.'
        evidence={'E1':{'text':source,'url':'https://example.org/study','published_at':None}}
        def validate(text):
            body={'executive_summary':text,'claims':[{'text':text,'kind':'claim',
                 'evidence':[{'evidence_id':'E1','quote':source}]}]}
            return validate_grounded_output(json.dumps(body),evidence,language='ru')
        self.assertTrue(validate('Доля ошибок — 12,5 процента. Команда проверила 64 примера.'))
        for text in ('Доля ошибок составила 125 процентов.','Команда проверила 99 примеров.',
                     'Доля ошибок составила 64 процента.', 'Команда проверила 12,5 примера.'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError,'unsupported numerical claim'):
                validate(text)

    def test_number_validation_keeps_signs_and_separates_numbers_after_decimals(self):
        from radar.inference import validate_grounded_output
        source='The delta was -19,269 runs. In the table, 12.5 123 are two separate values. The measured rate was 4e-3%.'
        evidence={'E1':{'text':source,'url':'https://example.org/study','published_at':None}}
        def validate(text):
            body={'executive_summary':text,'claims':[{'text':text,'kind':'claim',
                 'evidence':[{'evidence_id':'E1','quote':source}]}]}
            return validate_grounded_output(json.dumps(body),evidence,language='ru')
        self.assertTrue(validate('Изменение составило −19 269 запусков. В таблице значения 12,5 и 123.'))
        self.assertTrue(validate('В эксперименте получили долю 4e−3 %.'))
        for text in ('Число запусков изменилось на 19 269.','В таблице указано число 12,5123.',
                     'В эксперименте получили долю 4e3 %.'):
            with self.subTest(text=text),self.assertRaisesRegex(ValueError,'unsupported numerical claim'):
                validate(text)

    def test_english_plain_space_does_not_turn_two_table_values_into_one(self):
        from radar.inference import validate_grounded_output
        source='The table lists two counts: 12 123.'
        text='В таблице указано 12 123 наблюдения.'
        evidence={'E1':{'text':source,'url':'https://example.org/study','published_at':None}}
        raw={'executive_summary':text,'claims':[{'text':text,'kind':'claim',
             'evidence':[{'evidence_id':'E1','quote':source}]}]}
        with self.assertRaisesRegex(ValueError,'unsupported numerical claim'):
            validate_grounded_output(json.dumps(raw),evidence,language='ru')
    def test_malformed_local_result_and_truncated_response_have_safe_error(self):
        for failure in ([], http.client.IncompleteRead(b'synthetic secret')):
            with self.subTest(failure=type(failure)):
                def wire(*args):
                    if isinstance(failure, Exception): raise failure
                    return 200, failure
                with self.assertRaisesRegex(ValueError, 'local .*response'):
                    _call_provider('local','qwen3.5:4b','fixture',transport=wire)

    def test_cancel_closes_owned_socket_while_waiting_for_headers_or_body(self):
        from radar.inference import InferenceCancelled
        for phase in ('header','body'):
            with self.subTest(phase=phase):
                closed=threading.Event(); cancelled=threading.Event(); exited=threading.Event()
                class Sock:
                    def shutdown(self, how):closed.set()
                    def close(self):closed.set()
                class Opener:
                    def open(self,*a,**kw):
                        handler = next(h for h in handlers if isinstance(h,_LocalHTTPHandler))
                        handler.control.set_socket(Sock())
                        cancelled.set()
                        if phase == 'header':
                            closed.wait(1);exited.set();raise OSError('synthetic closed')
                        return self
                    def __enter__(self):return self
                    def __exit__(self,*args):pass
                    def read(self,*args):
                        closed.wait(1);exited.set();raise OSError('synthetic closed')
                def make_opener(*args):
                    handlers[:] = args
                    return Opener()
                from radar.inference import _LocalHTTPHandler
                handlers=[]
                with patch('radar.inference.urllib.request.build_opener',side_effect=make_opener):
                    with self.assertRaises(InferenceCancelled):
                        _http_json('http://127.0.0.1:11436/api/generate', wall_timeout=2, cancelled=cancelled.is_set)
                self.assertTrue(exited.wait(.5))
    def test_header_wait_does_not_exceed_absolute_request_deadline(self):
        release=threading.Event();self.addCleanup(release.set)
        class Opener:
            def open(self,*a,**k):release.wait(2);raise OSError('synthetic blocked operation')
        began=time.monotonic()
        with patch('radar.inference.urllib.request.build_opener',return_value=Opener()):
            with self.assertRaises(TimeoutError):_http_json('http://127.0.0.1:11436/api/generate',wall_timeout=.03)
        self.assertLess(time.monotonic()-began,.5)

    def test_generate_reports_only_bounded_metrics_and_keeps_resource_limits(self):
        seen=[];stats=[]
        def wire(url,method,payload,headers):
            seen.append(payload)
            return 200,{'response':'{}','done_reason':'stop','prompt_eval_count':100,'eval_count':20,'secret':'never-copy'}
        _call_provider('local','qwen3.5:4b','fixture',transport=wire,timeout_seconds=1,metrics_callback=stats.append)
        self.assertEqual(seen[0]['options']['num_ctx'],4096)
        self.assertEqual(seen[0]['options']['num_predict'],900)
        self.assertEqual(stats[0]['eval_count'],20)
        self.assertNotIn('secret',stats[0])
