import json
import sqlite3
import unittest
from types import SimpleNamespace

from radar.article_delivery import unsent
from radar.background import BackgroundCollection


class PartialDeliveryStatusTests(unittest.TestCase):
    def test_background_completion_marks_source_incomplete_issue_partial(self):
        emitted=[]
        worker=object.__new__(BackgroundCollection)
        worker._emit=lambda stage,**values: emitted.append((stage,values))

        worker._digest_completed('ai-engineering','job-1',{
            'report_id':7,
            'article':{'coverage':{'preliminary':True,'editorial_incomplete':False}},
        })

        self.assertTrue(emitted[0][1]['outcomes'][0]['partial'])

    def test_recovered_outbox_marks_source_incomplete_issue_partial(self):
        con=sqlite3.connect(':memory:')
        con.execute('CREATE TABLE digest_delivery_outbox (job TEXT, report INTEGER, chat TEXT, status TEXT)')
        con.execute('CREATE TABLE digest_articles (report INTEGER, radar TEXT, article TEXT)')
        article={'coverage':{'preliminary':True,'editorial_incomplete':False}}
        con.execute('INSERT INTO digest_delivery_outbox VALUES (?,?,?,?)',('job-1',7,'42','unsent'))
        con.execute('INSERT INTO digest_articles VALUES (?,?,?)',(7,'ai-engineering',json.dumps(article)))

        try:
            outcomes=unsent(SimpleNamespace(con=con),'42')
            self.assertEqual(len(outcomes),1)
            self.assertTrue(outcomes[0]['partial'])
        finally:
            con.close()


if __name__ == '__main__':
    unittest.main()
