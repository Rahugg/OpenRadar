"""Offline publication-length contract tests; fixed provider token budget."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from radar import editions
from radar.core import Item
from radar.inference import _call_provider
from radar.newspaper import EditorialFailure
from scripts import accept_digest_recovery as base
from scripts import accept_digest_recovery_v3 as historical


SOURCE=(
    'The authors propose a decoder for retrieving records from an indexed document collection. '
    'It first maps each query to a compact representation and uses that representation to select a candidate set. '
    'A separate scoring stage compares the candidates with the query and orders them by relevance. '
    'The method stores the candidate identifiers alongside their scores so the final answer can retain a link to the retrieved documents. '
    'The reported evaluation measures retrieval quality and latency on the same fixed collection. '
    'Accuracy was 90% versus 80% for the baseline, only under controlled conditions. '
    'The method does not improve model accuracy outside that evaluation. '
    'This is a retrieval experiment on a fixed collection of documents.')
PARAGRAPH=(
    'Авторы предложили декодер для поиска записей в индексированной коллекции документов. '
    'Сначала запрос преобразуется в компактное представление, которое используется для отбора кандидатов. '
    'Отдельный этап оценки сопоставляет кандидатов с запросом и упорядочивает их по релевантности. '
    'Идентификаторы кандидатов сохраняются вместе с оценками, поэтому итоговый ответ может содержать ссылки на найденные документы. '
    'В эксперименте измеряли качество поиска и задержку на одной фиксированной коллекции. '
    'Только в контролируемых условиях точность составила 90% против 80% у базовой модели. '
    'За пределами этой оценки метод не повышает точность модели. '
    'Результат относится к эксперименту с поиском в фиксированной коллекции документов.')


class PublicationTextBudgetTests(unittest.TestCase):
    def engine(self,text,metrics=None,source=SOURCE):
        con=self.enterContext(closing(sqlite3.connect(':memory:')))
        frozen=editions.freeze(con,'fixture',radar='fixture',period='primary',language='ru',
            items=[Item('fixture','https://example.org/decoder','Synthetic decoder',description=source)],now=lambda:1000)
        calls=[]
        def run(prompt,schema,timeout):
            request=json.loads(prompt.split('\n',1)[1]);calls.append(request['phase'])
            self.assertLessEqual(timeout,60)
            texts=text if isinstance(text,list) else [text]
            paragraphs=[{'text':paragraph,'kind':'sourced_fact','evidence_ids':list(request['evidence'])}
                        for paragraph in texts]
            raw=json.dumps({'category':'research','paragraphs':paragraphs, 'claims':paragraphs,
                'limitations':[], 'unknowns':[]},ensure_ascii=False)
            self.assertLess(len(raw),8192)
            return {'raw':raw,'metrics':{} if metrics is None else metrics}
        result=editions.analyze(con,'fixture',model='synthetic',language='ru',period='primary',
                                run=run,now=lambda:1000)
        after=editions.lookup(con,'fixture')
        for key in ('items','corpus_hash','started_at','deadline'):self.assertEqual(after[key],frozen[key])
        return con,calls,result

    def test_complete_source_grounded_long_paragraph_is_checked_and_cached(self):
        self.assertGreaterEqual(len(PARAGRAPH),600);self.assertLessEqual(len(PARAGRAPH),1000)
        con,calls,result=self.engine(PARAGRAPH,{'done_reason':'stop'})
        self.assertTrue(result['complete'],result['omissions'])
        self.assertEqual(calls,['story','overview'])
        self.assertEqual(result['sections'][0]['paragraphs'],[PARAGRAPH])
        self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status='checked'").fetchone()[0],2)
        cached=json.loads(con.execute('SELECT payload FROM edition_story_cache').fetchone()[0])
        self.assertEqual(cached['paragraphs'][0]['text'],PARAGRAPH)

    def test_schema_and_prompt_do_not_force_a_small_character_boundary(self):
        evidence={'E1':{'text':SOURCE,'url':'https://example.org/decoder','published_at':None}}
        schema=editions._schema(evidence)
        paragraph=schema['properties']['paragraphs']
        self.assertEqual(paragraph['maxItems'],3)
        self.assertNotIn('maxLength',paragraph['items']['properties']['text'])
        self.assertEqual(paragraph['items']['required'],['text','kind','evidence_ids'])
        prompt=editions._prompt(evidence,language='ru',period='primary',phase='story',correction=None)
        guidance=prompt.split('\n',1)[0]
        self.assertNotIn('400',guidance);self.assertNotIn('1200',guidance)
        self.assertIn('critical quantities',guidance)
        self.assertIn('generic background',guidance)

    def test_dossier_too_large_for_overview_is_kept_whole_with_explicit_omission(self):
        source_two=(
            'The index groups documents by stable identifiers and stores a separate table for text fragments. '
            'The loader records the document version and fragment offset as each entry is added. '
            'Updates create a new version instead of rewriting prior text, preserving the mapping from each retrieved record to its source. '
            'A query result carries the document identifier, version and fragment offset. '
            'The display layer uses these fields to show the matching passage as part of the original document. '
            'Indexing and ranking remain separate stages, allowing ranking experiments to reuse the same stored collection.')
        paragraph_two=(
            'Индекс объединяет документы по устойчивым идентификаторам и хранит отдельную таблицу текстовых фрагментов. '
            'При добавлении записи загрузчик сохраняет версию документа и смещение фрагмента. '
            'Обновления создают новую версию вместо перезаписи прежнего текста, сохраняя связь найденной записи с источником. '
            'Результат запроса содержит идентификатор документа, его версию и смещение фрагмента. '
            'По этим полям интерфейс показывает найденный отрывок как часть исходного документа. '
            'Индексация и ранжирование остаются отдельными этапами, поэтому эксперименты с ранжированием используют ту же сохранённую коллекцию.')
        source_three=(
            'The evaluation separates collection preparation from query execution. '
            'The collection is built before queries run, and the same query set is used for all ranked candidates. '
            'The authors store query identifiers together with returned document identifiers to compare candidate orderings. '
            'The experiment records retrieval latency separately from index construction time. '
            'Keeping these measurements separate makes the reported latency specific to query execution. '
            'The saved evaluation records also retain the source document versions, making each comparison traceable to a fixed input.')
        paragraph_three=(
            'В оценке подготовка коллекции отделена от выполнения запросов. '
            'Коллекция создаётся заранее, а для всех ранжируемых кандидатов используется один набор запросов. '
            'Авторы сохраняют идентификаторы запросов вместе с идентификаторами найденных документов, чтобы сравнивать порядок кандидатов. '
            'Задержка поиска учитывается отдельно от времени построения индекса. '
            'Такое разделение означает, что опубликованная задержка относится именно к выполнению запросов. '
            'В записях оценки сохраняются и версии исходных документов, поэтому каждое сравнение связано с фиксированными входными данными.')
        texts=[PARAGRAPH,paragraph_two,paragraph_three]
        source=' '.join((SOURCE,source_two,source_three))
        self.assertLessEqual(len(source),2100)
        self.assertTrue(all(len(text)<=1200 for text in texts))
        self.assertGreater(len('\n\n'.join(texts)),editions.OVERVIEW_CHARS)
        con,calls,result=self.engine(texts,{'done_reason':'stop'},source)
        self.assertEqual(calls,['story'])
        self.assertEqual(result['sections'][0]['paragraphs'],texts)
        self.assertEqual(result['overview_scope'],'unavailable')
        self.assertEqual(result['overview_included'],0)
        self.assertEqual(result['omissions'],[{'url':'','title':'Обзор выпуска','reason':'overview_capacity',
                                             'status':'omitted','partial':False,'ranges':[]}])
        self.assertFalse(result['complete'])
        self.assertEqual(result['attempts_total'],1)
        self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],1)

    def test_clipped_four_hundred_character_endings_still_reject(self):
        for ending in ('обучаются на дат','перед предписанным','замороженной поли'):
            clipped=(PARAGRAPH*2)[:400-len(ending)]+ending
            self.assertEqual(len(clipped),400)
            for metrics in ({'done_reason':'stop'},{}):
                with self.subTest(ending=ending,metrics=metrics):
                    con,calls,result=self.engine(clipped,metrics)
                    self.assertEqual(calls,['story','story']);self.assertEqual(result['attempts_total'],2)
                    self.assertFalse(result['complete']);self.assertEqual(result['sections'],[])
                    self.assertEqual(result['omissions'][0]['reason'],'model_output_invalid')
                    self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],0)

    def test_over_twelve_hundred_and_length_stop_remain_rejected(self):
        for text,metrics,reason in ((PARAGRAPH+' '+PARAGRAPH,{},'model_output_invalid'),
                                   (PARAGRAPH,{'done_reason':'length'},'model_output_limit')):
            with self.subTest(reason=reason):
                con,calls,result=self.engine(text,metrics)
                self.assertEqual(calls,['story','story']);self.assertEqual(result['attempts_total'],2)
                self.assertEqual(result['sections'],[])
                self.assertEqual(result['omissions'][0]['reason'],reason)
                self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],0)

    def test_raw_context_tokens_and_attempt_limits_remain_fixed(self):
        with self.assertRaises(ValueError):editions._validate(' '*8193,{},'ru','story')
        payloads=[]
        def transport(url,method,payload,headers):
            payloads.append(payload)
            return 200,{'response':'synthetic','done_reason':'stop','prompt_eval_count':10}
        self.assertEqual(_call_provider('local','qwen3.5:4b','Synthetic prompt.',transport=transport), 'synthetic')
        self.assertEqual(payloads[0]['options']['num_predict'],900)
        self.assertEqual(payloads[0]['options']['num_ctx'],4096)
        self.assertEqual((editions.CALL_SECONDS,editions.PASS_CALLS,editions.TOTAL_CALLS),(60,4,60))

    def test_current_profile_rejects_historical_v3_without_writing_artifacts(self):
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.object(editions,'PROFILE',historical.PROFILE):
            ledger=historical.GrantLedger(directory/'acceptance.json',lambda:1000)
            ledger.start_period('primary')
            ledger.data['calls']=[{'index':i,'period':'primary','raw':'synthetic rejected raw'} for i in range(1,5)]
            ledger.data.update(grant_status='rejected',review_status='rejected');ledger.persist()
        before={path.name:path.read_bytes() for path in directory.iterdir()}
        with patch.object(historical,'LIVE_DIRECTORY',directory), \
                patch.object(historical,'bind_predecessor') as predecessor,patch.object(base,'_open_server') as server:
            with self.assertRaisesRegex(ValueError,'profile 10'):
                historical.main(['--run-local','--grant',historical.GRANT_ID,'--directory',str(directory)],now=lambda:1001)
        self.assertEqual({path.name:path.read_bytes() for path in directory.iterdir()},before)
        predecessor.assert_not_called();server.assert_not_called()

    def test_old_profile_checked_history_and_cache_stay_ineligible_and_unchanged(self):
        with closing(sqlite3.connect(':memory:')) as con:
            item=Item('fixture','https://example.org/decoder','Synthetic decoder',
                      description='The authors proposed a decoder for document retrieval.')
            calls=[]
            def run(prompt,schema,timeout):
                request=json.loads(prompt.split('\n',1)[1]);calls.append(request['phase'])
                paragraph={
                    'text':'Авторы предложили декодер для поиска документов.','kind':'sourced_fact',
                    'evidence_ids':list(request['evidence'])}
                return json.dumps({'category':'research','paragraphs':[paragraph], 'claims':[paragraph],
                                   'limitations':[], 'unknowns':[]},ensure_ascii=False)
            with patch.object(editions,'PROFILE','durable-edition-10-publication-contract'):
                editions.freeze(con,'old',radar='fixture',period='primary',language='ru',items=[item],now=lambda:1000)
                editions.analyze(con,'old',model='synthetic',language='ru',period='primary',run=run,now=lambda:1000)
            before=list(con.iterdump())
            with self.assertRaisesRegex(EditorialFailure,'edition_model_profile_mismatch'):
                editions.analyze(con,'old',model='synthetic',language='ru',period='primary',run=None,now=lambda:1000)
            self.assertEqual(list(con.iterdump()),before)
            calls.clear()
            editions.freeze(con,'new',radar='fixture',period='primary',language='ru',items=[item],now=lambda:1000)
            result=editions.analyze(con,'new',model='synthetic',language='ru',period='primary',run=run,now=lambda:1000)
            self.assertEqual(result['story_cache_hits'],0)
            self.assertEqual(calls,['story','overview'])
