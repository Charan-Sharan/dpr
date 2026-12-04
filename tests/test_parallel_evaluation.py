import unittest, threading
from evaluation.throttle import SharedThrottle
from types import SimpleNamespace
from evaluation.statistics import compare
class ParallelTests(unittest.TestCase):
    def test_gate_admits(self):
        history=[]; gate=SharedThrottle(history,threading.RLock(),SimpleNamespace(value=0),8000,20)
        self.assertEqual(gate(lambda *a,**k: 7,'groq','role','system',{},max_tokens=100),7)
        self.assertEqual(len(history),1)
    def test_gate_rejects_oversize(self):
        gate=SharedThrottle([],threading.RLock(),SimpleNamespace(value=0),100,20)
        with self.assertRaises(ValueError):gate(lambda:None,max_tokens=500)
    def test_provider_pairing(self):
        rows=[dict(case='a',mode='dpr',agents=4,fault=False,RG=3,provider='groq'),dict(case='a',mode='round_robin',agents=4,fault=False,RG=1,provider='openrouter')]
        self.assertEqual(compare(rows,'RG','round_robin'),[])
