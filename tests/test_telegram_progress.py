"""Observe actual Telegram payloads through the production progress renderer."""
import json
import unittest

from radar.telegram_progress import ProgressPanel


class Events:
    def __init__(self):
        self.busy=True
        self.events=[]
    def drain(self):
        events,self.events=self.events,[]
        return events


class ProgressTests(unittest.TestCase):
    def test_one_message_is_edited_and_menu_returns_only_when_done(self):
        events=Events();now=[0];calls=[]
        def tg(url,payload,timeout=25):
            calls.append((url.rsplit('/',1)[-1],payload))
            return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:now[0])
        events.events=[{'stage':'starting'}];panel.refresh()
        self.assertEqual(calls[0][0],'sendMessage')
        self.assertEqual([b['callback_data'] for row in calls[0][1]['reply_markup']['inline_keyboard'] for b in row],['cancel-task'])
        events.events=[{'stage':'collecting','current':2,'total':5}];now[0]=5;panel.refresh()
        self.assertEqual(calls[-1][0],'editMessageText')
        self.assertIn('2/5',calls[-1][1]['text'])
        self.assertEqual(calls[-1][1]['message_id'],77)
        events.busy=False;events.events=[{'stage':'completed','outcomes':[{'status':'completed'}]}]
        panel.refresh()
        self.assertIn('✅',calls[-1][1]['text'])
        self.assertTrue(calls[-1][1]['reply_markup']['inline_keyboard'])
        self.assertEqual(sum(m=='sendMessage' for m,p in calls),1)

    def test_rate_limited_completion_edit_waits_and_does_not_resend_message(self):
        events=Events();now=[0];calls=[]
        def tg(url,payload,timeout=25):
            method=url.rsplit('/',1)[-1];calls.append(method)
            if method=='editMessageText' and len(calls)==2:
                return 429,json.dumps({'ok':False,'error_code':429,'parameters':{'retry_after':20}}).encode()
            return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:now[0])
        events.events=[{'stage':'starting'}];panel.refresh()
        events.busy=False;events.events=[{'stage':'completed','outcomes':[]}]
        panel.refresh()
        for moment in (1,2,10,19):
            now[0]=moment;panel.refresh()
        self.assertEqual(calls,['sendMessage','editMessageText'])
        now[0]=20;panel.refresh()
        self.assertEqual(calls,['sendMessage','editMessageText','editMessageText'])

    def test_ambiguous_initial_send_is_never_replayed(self):
        events=Events();calls=[]
        def tg(url,payload,timeout=25):
            calls.append(url)
            raise TimeoutError('SYNTHETIC_token_canary')
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:100)
        events.events=[{'stage':'starting'}];panel.refresh()
        events.busy=False;events.events=[{'stage':'completed','outcomes':[]}];panel.refresh()
        panel.refresh()
        self.assertEqual(len(calls),1)

    def test_explicit_initial_429_can_send_completion_after_retry_after(self):
        events=Events();now=[0];calls=[]
        def tg(url,payload,timeout=25):
            calls.append((url.rsplit('/',1)[-1],payload))
            if len(calls)==1:
                return 429,json.dumps({'ok':False,'error_code':429,'parameters':{'retry_after':20}}).encode()
            return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:now[0])
        events.events=[{'stage':'starting'}];panel.refresh()
        events.busy=False;events.events=[{'stage':'completed','outcomes':[{'status':'completed'}]}]
        now[0]=19;panel.refresh()
        self.assertEqual(len(calls),1)
        now[0]=20;panel.refresh()
        self.assertEqual(len(calls),2)
        self.assertIn('✅',calls[-1][1]['text'])
        self.assertTrue(calls[-1][1]['reply_markup']['inline_keyboard'])

    def test_waiting_panel_shows_actual_source_time_and_review_buttons(self):
        events=Events();events.busy=False;sent=[]
        def tg(url,payload,timeout=25):
            sent.append(payload)
            return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        events.events=[{'stage':'completed','outcomes':[{'status':'blocked',
            'recovery':'hn: waiting until 02 Dec 17:11 +05. Previous error: connection_failure.',
            'reply_markup':{'inline_keyboard':[[{'text':'Review github-codex','callback_data':'review:fixture'}]]},
            'next_at':1796299903}]}]
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:100)
        panel.refresh()
        self.assertIn('17:11',sent[-1]['text'])
        self.assertIn('hn',sent[-1]['text'])
        self.assertNotIn('Ready:',sent[-1]['text'])
        self.assertIn('Review github-codex',str(sent[-1]['reply_markup']))
        self.assertIn('waiting',panel.status_line().lower())

    def test_analysis_pause_is_shown_as_continuing_work_not_source_wait(self):
        events=Events();events.busy=True;sent=[]
        def tg(url,payload,timeout=25):
            sent.append(payload);return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:100)
        events.events=[{'stage':'blocked','kind':'digest','reason_code':'analysis_pause','next_at':160}]
        panel.refresh()
        self.assertIn('Continuing local analysis',sent[-1]['text'])
        self.assertNotIn('ожидает разрешённой проверки источников',sent[-1]['text'])

    def test_digest_completion_is_not_reported_as_collection_completion(self):
        events=Events();events.busy=False
        def tg(url,payload,timeout=25):
            return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
        panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=tg,clock=lambda:100)
        events.events=[{'stage':'completed','kind':'digest','outcomes':[{'kind':'digest','status':'completed'}]}]
        panel.refresh()
        self.assertEqual(panel.status_line(),'digest: saved; collection=not_run; editorial=not_run; delivery=not_attempted; Telegram is listening')

    def test_digest_completion_reports_independent_states_and_counter_units(self):
        from radar.telegram_progress import _digest_completion_text
        text=_digest_completion_text({'collection_status':'partial','editorial_status':'complete',
            'delivery_status':'unknown','material_count':2,'story_units':7,'source_parts':11,
            'attempts_total':4,'attempt_limit':60},'ru')
        self.assertIn('Сбор: частичный; редакционный анализ: проверен; доставка: не подтверждена',text)
        self.assertIn('материалов 2',text)
        self.assertIn('единиц анализа 7',text)
        self.assertIn('фрагментов источников 11',text)
        self.assertIn('попыток модели 4/60',text)
