import unittest
import governance
import debate

class GovernanceTests(unittest.TestCase):
    def request(self, agent, priority=50, stage='challenge'):
        return dict(agent=agent, priority=priority, stage=stage, key=agent)

    def test_token_proximity_and_rotation(self):
        state = {}
        ring = ['a', 'b', 'c']
        for agent in ring:
            self.assertEqual(governance.choose(state, [self.request(a) for a in ring], ring, [])['agent'], agent)

    def test_quota_does_not_block_required_reply(self):
        turns = [dict(agent_id='a', stage='challenge')]*3
        self.assertEqual(governance.choose({}, [self.request('a'), self.request('b')], ['a','b'], turns)['agent'], 'b')
        self.assertEqual(governance.choose({}, [self.request('a', 90, 'response')], ['a','b'], turns)['agent'], 'a')

    def test_waiting_request_ages(self):
        state = {}
        for _ in range(3):
            self.assertEqual(governance.choose(state, [self.request('a', 70), self.request('b', 35)], ['a','b'], [])['agent'], 'a')
        self.assertEqual(governance.choose(state, [self.request('a', 70), self.request('b', 35)], ['a','b'], [])['agent'], 'b')

    def test_stick_exclusion(self):
        state = {}
        governance.acquire(state, 'a')
        with self.assertRaises(RuntimeError):
            governance.acquire(state, 'b')
        governance.release(state, 'a')
        governance.acquire(state, 'b')
        governance.release(state, 'b')

if __name__ == '__main__':
    unittest.main()
