import unittest
from evaluation.metrics import scientific,trace
from evaluation.statistics import compare
from evaluation.run import run_case
from unittest.mock import patch
import providers
class EvaluationTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(scientific({}),{})
        self.assertIsNone(trace({})['fairness'])
    def test_scores(self):
        a=dict(review_complete=True,final_claims=[{'verdict':'supported'},{'verdict':'incorrect','impact':3}],introduced_errors=[{'corrected':True},{'corrected':False}],initial_quality=4,final_quality=7,distinct_relevant_approaches=['a','b','a'])
        m=scientific(a);self.assertEqual((m['HR'],m['HI'],m['CY'],m['RG'],m['ED']),(.5,3,.5,3,2))
    def test_single_engine(self):
        with patch.object(providers,'api_key',return_value='fixture'),patch.object(providers,'provider_order',return_value=['groq']),patch.object(providers,'complete',return_value={'message_type':'RESPOND','text':'Fixture only.'}):
            r=run_case({'id':'x','prompt':'Explain the design.'},'single',0,8,2)
        self.assertEqual(r['session']['status'],'completed');self.assertEqual(r['session']['turns'][-1]['stage'],'synthesis')
    def test_paired(self):
        rows=[dict(case='a',mode='dpr',agents=4,fault=False,RG=3),dict(case='a',mode='round_robin',agents=4,fault=False,RG=1)]
        self.assertEqual(compare(rows,'RG','round_robin')[0]['mean_difference'],2)
