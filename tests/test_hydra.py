"""Tests for hydra.py. Standard library only:

    python3 -m unittest discover -s tests -v
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import hydra  # noqa: E402

SCRIPT = os.path.join(ROOT, 'hydra.py')
SKILL = os.path.join(ROOT, 'SKILL.md')


def pos(key, text='a good outcome', score=5, **kw):
    return dict(key=key, polarity='positive', text=text, score=score, **kw)


def neg(key, text='a bad outcome', score=5, **kw):
    return dict(key=key, polarity='negative', text=text, score=score, **kw)


def serious(key, score=8, **kw):
    """A negative that is bad enough to need an action and a signal, and has them."""
    fields = dict(action_kind='prevent', action='verify the addresses first', signal='more than 5 in 100 bounce')
    fields.update(kw)
    return neg(key, score=score, **fields)


def body(nodes, **kw):
    out = dict(idea='Send the launch email to the whole list today', nodes=nodes)
    out.update(kw)
    return out


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hydra-test-')
        self.db = hydra.open_db(os.path.join(self.tmp, 'hydra.db'))

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def refused(self, fn, *args):
        with self.assertRaises(hydra.Refused) as caught:
            fn(self.db, *args)
        return caught.exception

    def save(self, nodes, **kw):
        return hydra.save_run(self.db, body(nodes, **kw))

    def count(self, table):
        return self.db.execute('SELECT count(*) FROM %s' % table).fetchone()[0]

    def note(self, **kw):
        fields = dict(title='Old addresses bounce', body='A list older than three months bounces. Verify it before sending.')
        fields.update(kw)
        return hydra.create_note(self.db, fields)['note']

    def got(self, note_id):
        return hydra.get_note(self.db, note_id)['note']

    def cite(self, note_id, probability='high'):
        """A run with one serious negative that the note prompted: (run id, node id)."""
        out = self.save([serious('n', part='The list', probability=probability, note_id=note_id)], notes_shown=[note_id])
        return out['run_id'], out['node_ids'][0]['id']

    def record(self, run_id, outcomes=None, **kw):
        request = dict(kw)
        if outcomes is not None:
            request['outcomes'] = outcomes
        return hydra.add_outcomes(self.db, run_id, request)


class TheTree(Case):
    def test_saves_a_tree_and_works_out_level_part_and_round(self):
        out = self.save([
            pos('a', part='The list'),
            serious('b', parent='a'),
            pos('c', parent='b'),
            neg('d', part='The subject line', score=3),
        ], domain='email.cold', level='quick', decision='change')
        self.assertEqual(out['run_id'], 1)
        self.assertEqual([n['key'] for n in out['node_ids']], ['a', 'd', 'b', 'c'])  # parents first
        ids = {n['key']: n['id'] for n in out['node_ids']}
        run = hydra.get_run(self.db, 1)
        nodes = {n['id']: n for n in run['nodes']}
        self.assertEqual((nodes[ids['c']]['depth'], nodes[ids['c']]['part'], nodes[ids['c']]['parent_id']), (3, 'The list', ids['b']))
        self.assertEqual((run['run']['domain'], run['run']['level'], run['run']['decision'], run['run']['status']),
                         ('email.cold', 'quick', 'change', 'open'))
        self.assertTrue(all(n['live'] for n in run['nodes']))

    def test_refuses_a_tree_that_breaks_a_rule(self):
        deep = [pos('n1', part='P')] + [neg('n%d' % i, parent='n%d' % (i - 1), score=3) if i % 2 else pos('n%d' % i, parent='n%d' % (i - 1))
                                        for i in range(2, 12)]
        cases = {
            'no nodes': [],
            'a key used twice': [pos('a', part='P'), neg('a', part='P')],
            'a parent that is not in the list': [pos('a', parent='zz')],
            'parents that form a loop': [pos('a', parent='b'), pos('b', parent='a')],
            'two good follow-ups of one outcome': [pos('a', part='P'), pos('b', parent='a'), pos('c', parent='a')],
            'two good first outcomes of one part': [pos('a', part='P'), pos('b', part='P')],
            'the same part spelled two ways': [pos('a', part='The list'), pos('b', part='the  LIST')],
            'a first outcome without a part': [pos('a')],
            'score 0': [pos('a', part='P', score=0)],
            'score 11': [pos('a', part='P', score=11)],
            'score 7.5': [pos('a', part='P', score=7.5)],
            'score true': [pos('a', part='P', score=True)],
            'score in words': [pos('a', part='P', score='high')],
            'a good outcome with a minus score': [pos('a', part='P', score=-6)],
            'a percentage for the probability': [pos('a', part='P', probability='70%')],
            'irreversible as a word': [neg('a', part='P', irreversible='yes')],
            'a serious negative with no action': [neg('a', part='P', score=7)],
            'a serious negative with no signal': [neg('a', part='P', score=8, action_kind='prevent', action='check it')],
            'an irreversible negative with no action': [neg('a', part='P', score=3, irreversible=True)],
            'an unknown kind of action': [serious('a', part='P', action_kind='hope')],
            'round 4': [pos('a', part='P', round=4)],
            'a follow-up in another round than its parent': [pos('a', part='P'), neg('b', parent='a', round=2)],
            'no text': [pos('a', part='P', text='  ')],
            'neither good nor bad': [dict(key='a', part='P', polarity='neutral', text='x', score=5)],
            'eleven levels': deep,
            'more than 120 nodes': [pos('p%d' % i, part='Part %d' % i) for i in range(121)],
        }
        for name, nodes in cases.items():
            with self.subTest(name):
                self.refused(hydra.save_run, body(nodes))
        self.assertEqual((self.count('runs'), self.count('nodes')), (0, 0))

    def test_accepts_the_ways_a_tree_is_written(self):
        out = self.save([
            neg('a', part='P', score='-4'),                 # "-4" is how a negative is written in a tree
            pos('b', part='P', score=6.0),                  # a whole number, whatever its type
            pos('c', part='Q', score='7', probability='HIGH'),
            neg('d', part='Q', score=6, irreversible=False),
            serious('e', parent='c', score=10, round=1),    # a round equal to its parent's
        ])
        nodes = {n['position']: n for n in hydra.get_run(self.db, out['run_id'])['nodes']}
        self.assertEqual([nodes[i]['score'] for i in range(5)], [4, 6, 7, 6, 10])
        self.assertEqual(nodes[2]['probability'], 'high')

    def test_a_tree_stops_at_level_ten(self):
        chain = [pos('n1', part='P')] + [pos('n%d' % i, parent='n%d' % (i - 1)) if i % 2 else neg('n%d' % i, parent='n%d' % (i - 1), score=3)
                                         for i in range(2, 11)]
        self.assertEqual(len(self.save(chain)['node_ids']), 10)

    def test_reports_every_problem_at_once_and_saves_nothing(self):
        err = self.refused(hydra.save_run, body([
            pos('a', part='P', score=0),
            neg('b', part='P', score=9),
            pos('c', parent='nowhere'),
            neg('d', part='Q', probability='60%'),
        ]))
        self.assertEqual(len(err.problems), 4)
        self.assertEqual(self.count('runs'), 0)

    def test_a_later_round_replaces_the_earlier_tree_of_that_part(self):
        out = self.save([
            pos('a', part='The list'), serious('b', part='The list'),
            pos('a2', part='the list', round=2), neg('b2', part='the list', round=2, score=4),
            pos('s', part='The subject line'),
        ], rounds=1)
        run = hydra.get_run(self.db, out['run_id'])
        self.assertEqual(run['run']['rounds'], 2)  # a run cannot claim fewer rounds than its nodes carry
        self.assertEqual({n['position']: n['live'] for n in run['nodes']}, {0: False, 1: False, 2: True, 3: True, 4: True})
        listed = hydra.list_runs(self.db)['runs'][0]
        self.assertEqual((listed['node_count'], listed['serious_count'], listed['worst_score']), (5, 0, 4))

    def test_refuses_a_note_that_does_not_exist(self):
        self.refused(hydra.save_run, body([pos('a', part='P')], notes_shown=[99]))
        self.refused(hydra.save_run, body([neg('a', part='P', note_id=99)]))
        self.assertEqual(self.count('runs'), 0)

    def test_says_when_a_run_is_larger_than_its_level(self):
        nodes = [pos('p%d' % i, part='Part %d' % i) for i in range(16)]
        self.assertIn('about 15', self.save(nodes, level='quick')['over_budget'])
        self.assertIsNone(self.save(nodes, level='standard')['over_budget'])

    def test_checks_the_fields_of_the_run_itself(self):
        nodes = [pos('a', part='P')]
        for name, extra in {
            'no idea': dict(idea=' '),
            'an unknown level': dict(level='huge'),
            'an unknown decision': dict(decision='maybe'),
            'a domain that is not a tag': dict(domain='Cold Email!'),
            'seven alternatives': dict(alternatives=['x'] * 7),
            'an alternative without text': dict(alternatives=[dict(verdict='worse')]),
            'notes_shown that is not a list': dict(notes_shown='1,2'),
        }.items():
            with self.subTest(name):
                self.refused(hydra.save_run, body(nodes, **extra))
        self.assertEqual(self.count('runs'), 0)
        out = self.save(nodes, alternatives=['Do nothing', dict(text='Send to 50 first', verdict='Slower, safer')], project='Shop',
                        subject_ref='commit 1a2b3c', summary='Nothing changed.', final_text='The email, as sent.')
        run = hydra.get_run(self.db, out['run_id'])['run']
        self.assertEqual(run['alternatives'], [dict(text='Do nothing', verdict=None), dict(text='Send to 50 first', verdict='Slower, safer')])
        self.assertEqual((run['project'], run['subject_ref'], run['final_text']), ('Shop', 'commit 1a2b3c', 'The email, as sent.'))


class WhatHappened(Case):
    def setUp(self):
        super().setUp()
        out = self.save([
            pos('good', part='The list'),
            serious('bad', part='The list'),                   # it has an action
            neg('small', part='The subject line', score=4),    # it has none
        ], domain='email.cold', project='Shop')
        self.run_id = out['run_id']
        self.ids = {n['key']: n['id'] for n in out['node_ids']}

    def node(self, key):
        return next(n for n in hydra.get_run(self.db, self.run_id)['nodes'] if n['id'] == self.ids[key])

    def test_records_an_outcome_on_a_node_and_closes_the_run(self):
        out = self.record(self.run_id, [dict(kind='happened', node_id=self.ids['bad'], text='14 addresses bounced', severity=6, source='user')])
        self.assertEqual((out['status'], len(out['outcomes'])), ('open', 1))
        self.assertEqual(self.node('bad')['outcome'], 'happened')
        closed = self.record(self.run_id, resolved=True)
        self.assertEqual(closed['status'], 'resolved')
        self.assertTrue(hydra.get_run(self.db, self.run_id)['run']['resolved_at'])
        reopened = self.record(self.run_id, resolved=False)
        self.assertEqual(reopened['status'], 'open')
        self.assertIsNone(hydra.get_run(self.db, self.run_id)['run']['resolved_at'])

    def test_the_newest_word_on_a_node_replaces_the_earlier_one(self):
        self.record(self.run_id, [dict(kind='happened', node_id=self.ids['bad'], text='it bounced', source='user')])
        out = self.record(self.run_id, [dict(kind='did_not_happen', node_id=self.ids['bad'], mitigated=True, text='no, it was another list', source='user')])
        self.assertEqual([(o['kind'], o['mitigated']) for o in out['outcomes']], [('did_not_happen', True)])
        self.assertEqual(self.node('bad')['outcome'], 'did_not_happen')

    def test_an_agents_own_judgement_never_replaces_evidence(self):
        self.record(self.run_id, [dict(kind='happened', node_id=self.ids['small'], text='I think so', source='agent')])
        self.record(self.run_id, [dict(kind='happened', node_id=self.ids['small'], text='I still think so', source='agent')])
        self.record(self.run_id, [dict(kind='happened', node_id=self.ids['small'], text='2 of 50 opened it', source='measured')])
        err = self.refused(hydra.add_outcomes, self.run_id, dict(outcomes=[
            dict(kind='did_not_happen', node_id=self.ids['small'], text='it looks fine to me', source='agent')]))
        self.assertIn('cannot replace', str(err))
        self.assertEqual(self.node('small')['outcome'], 'happened')
        self.assertEqual(self.count('outcomes'), 1)

    def test_did_not_happen_says_whether_the_action_was_taken(self):
        with_action = dict(kind='did_not_happen', node_id=self.ids['bad'], text='nothing bounced', source='user')
        self.refused(hydra.add_outcomes, self.run_id, dict(outcomes=[with_action]))
        self.refused(hydra.add_outcomes, self.run_id, dict(outcomes=[dict(with_action, mitigated='yes')]))
        out = self.record(self.run_id, [
            dict(with_action, mitigated=True),
            dict(kind='did_not_happen', node_id=self.ids['small'], text='nobody minded', source='user'),      # no action planned
            dict(kind='did_not_happen', node_id=self.ids['good'], mitigated=True, text='it was not ready', source='user'),
        ])
        self.assertEqual({o['node_id']: o['mitigated'] for o in out['outcomes']},
                         {self.ids['bad']: True, self.ids['small']: False, self.ids['good']: None})

    def test_a_miss_becomes_a_candidate_note_for_every_project(self):
        lesson = dict(title='Check the sender name', body='A bulk send keeps the old sender name. Send yourself a test first.')
        out = self.record(self.run_id, [
            dict(kind='miss', text='The sender name was the old company name', severity=7, source='user', note=lesson),
            dict(kind='miss', text='Maybe the timing was off', source='agent', note=dict(title='Timing', body='Morning sends may do worse.')),
            dict(kind='result', text='3 replies', source='measured'),
        ])
        self.assertEqual([n['status'] for n in out['created_notes']], ['candidate', 'candidate'])
        first, second = [self.got(n['id']) for n in out['created_notes']]
        self.assertEqual((first['domain'], first['project'], first['evidence_run_ids']), ('email.cold', None, [self.run_id]))
        self.assertEqual(second['evidence_run_ids'], [])           # an agent's guess is not evidence
        seen = hydra.get_context(self.db, 'email.cold', 'cold email')
        self.assertEqual([n['title'] for n in seen['candidates']], ['Check the sender name'])  # shown without the project
        self.assertEqual(seen['notes'], [])

    def test_refuses_what_it_cannot_read(self):
        ok = dict(kind='result', text='3 replies', source='user')
        other = self.save([pos('x', part='P')])
        for name, request in {
            'outcomes that are not a list': dict(outcomes=ok),
            'resolved as a word': dict(resolved='yes'),
            'nothing at all': dict(),
            'resolved null and nothing else': dict(resolved=None),
            'an unknown kind': dict(outcomes=[dict(ok, kind='maybe')]),
            'no source': dict(outcomes=[dict(kind='result', text='x')]),
            'no text': dict(outcomes=[dict(ok, text='')]),
            'a node of another run': dict(outcomes=[dict(kind='happened', node_id=other['node_ids'][0]['id'], text='x', source='user')]),
            'happened without a node': dict(outcomes=[dict(kind='happened', text='x', source='user')]),
            'a miss on a node': dict(outcomes=[dict(kind='miss', node_id=self.ids['bad'], text='x', source='user')]),
            'severity 11': dict(outcomes=[dict(ok, severity=11)]),
            'a miss linked to a note that is not there': dict(outcomes=[dict(kind='miss', text='x', source='user', note_id=99)]),
            'an outcome id of another run': dict(remove=[99]),
            'a node id of another run': dict(clear_nodes=[other['node_ids'][0]['id']]),
            'an unknown actor': dict(resolved=True, actor='admin'),
        }.items():
            with self.subTest(name):
                self.refused(hydra.add_outcomes, self.run_id, request)
        self.refused(hydra.add_outcomes, 999, dict(resolved=True))
        self.assertEqual(self.count('outcomes'), 0)

    def test_one_bad_entry_saves_none_of_them(self):
        self.refused(hydra.add_outcomes, self.run_id, dict(resolved=True, outcomes=[
            dict(kind='happened', node_id=self.ids['bad'], text='it bounced', source='user'),
            dict(kind='miss', text='the sender name', source='user', note=dict(title='No body here')),
        ]))
        self.assertEqual((self.count('outcomes'), self.count('notes')), (0, 0))
        self.assertEqual((self.node('bad')['outcome'], hydra.get_run(self.db, self.run_id)['run']['status']), ('unknown', 'open'))

    def test_only_the_user_takes_evidence_back(self):
        out = self.record(self.run_id, [
            dict(kind='happened', node_id=self.ids['bad'], text='it bounced', source='user'),
            dict(kind='happened', node_id=self.ids['small'], text='I think so', source='agent'),
            dict(kind='result', text='3 replies', source='measured'),
        ])
        by_node = {o['node_id']: o['id'] for o in out['outcomes']}
        self.refused(hydra.add_outcomes, self.run_id, dict(remove=[by_node[self.ids['bad']]]))
        self.refused(hydra.add_outcomes, self.run_id, dict(clear_nodes=[self.ids['bad']]))
        self.refused(hydra.add_outcomes, self.run_id, dict(remove=[by_node[None]]))
        self.assertEqual(self.count('outcomes'), 3)
        self.record(self.run_id, remove=[by_node[self.ids['small']]])       # an agent takes back its own
        self.assertEqual(self.node('small')['outcome'], 'unknown')
        # a node and its outcome id named together: one removal, no error
        left = self.record(self.run_id, remove=[by_node[self.ids['bad']]], clear_nodes=[self.ids['bad'], self.ids['good']], actor='user')
        self.assertEqual([o['kind'] for o in left['outcomes']], ['result'])
        self.assertEqual(self.node('bad')['outcome'], 'unknown')


class WhatTheNotesLearn(Case):
    def test_a_candidate_becomes_active_on_evidence_from_two_runs_and_goes_back_when_corrected(self):
        note = self.note()
        self.assertEqual((note['status'], note['source']), ('candidate', 'agent'))
        run1, node1 = self.cite(note['id'])
        self.record(run1, [dict(kind='happened', node_id=node1, text='14 bounced', source='user')])
        self.assertEqual(self.got(note['id'])['status'], 'candidate')
        run2, node2 = self.cite(note['id'])
        guess = self.record(run2, [dict(kind='happened', node_id=node2, text='I think it bounced', source='agent')])
        self.assertEqual(guess['promoted'], [])                   # the same guess again is not evidence
        out = self.record(run2, [dict(kind='happened', node_id=node2, text='9 bounced', source='measured')])
        self.assertEqual([n['id'] for n in out['promoted']], [note['id']])
        self.assertEqual((self.got(note['id'])['status'], self.got(note['id'])['evidence_run_ids']), ('active', [run1, run2]))
        fixed = self.record(run2, clear_nodes=[node2], actor='user')
        self.assertEqual([n['id'] for n in fixed['demoted']], [note['id']])
        self.assertEqual(self.got(note['id'])['status'], 'candidate')

    def test_the_same_miss_in_a_second_run_confirms_a_note(self):
        first = self.save([pos('a', part='P')])
        made = self.record(first['run_id'], [dict(kind='miss', text='the sender name was wrong', source='user',
                                                 note=dict(title='Check the sender name', body='Send yourself a test first.'))])
        note_id = made['created_notes'][0]['id']
        second = self.save([pos('a', part='P')])
        out = self.record(second['run_id'], [dict(kind='miss', text='the sender name again', source='user', note_id=note_id)])
        self.assertEqual([n['id'] for n in out['promoted']], [note_id])
        self.assertEqual(self.got(note_id)['status'], 'active')

    def test_three_false_alarms_retire_an_agents_note_and_a_correction_brings_it_back(self):
        note = self.note()
        runs = [self.cite(note['id']) for _ in range(3)]
        for run_id, node_id in runs:
            out = self.record(run_id, [dict(kind='did_not_happen', node_id=node_id, mitigated=False, text='nothing bounced', source='user')])
        self.assertEqual([n['id'] for n in out['retired']], [note['id']])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['harmful_count']), ('retired', 3))
        self.assertIn('3 against 0', got['retired_reason'])
        self.assertEqual(hydra.get_context(self.db, 'general')['candidates'], [])
        run_id, node_id = runs[0]                                 # one of the three was wrong: it did happen
        fixed = self.record(run_id, [dict(kind='happened', node_id=node_id, text='it bounced after all', source='user')])
        self.assertEqual([(n['id'], n['status']) for n in fixed['restored']], [(note['id'], 'candidate')])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['retired_reason'], got['retired_at']), ('candidate', None, None))

    def test_a_prevented_risk_or_an_unlikely_one_is_no_false_alarm(self):
        note = self.note()
        for probability, taken in (('high', True), ('low', False), ('medium', False), ('unknown', False)):
            run_id, node_id = self.cite(note['id'], probability)
            self.record(run_id, [dict(kind='did_not_happen', node_id=node_id, mitigated=taken, text='it did not happen', source='user')])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['harmful_count'], got['shown_count']), ('candidate', 0, 4))

    def test_counts_runs_not_nodes(self):
        note = self.note()
        out = self.save([serious('a', part='The list', probability='high', note_id=note['id']),
                         serious('b', part='The offer', probability='high', note_id=note['id'])], notes_shown=[note['id']])
        ids = [n['id'] for n in out['node_ids']]
        self.record(out['run_id'], [dict(kind='did_not_happen', node_id=i, mitigated=False, text='no', source='user') for i in ids])
        self.assertEqual(self.got(note['id'])['harmful_count'], 1)
        self.record(out['run_id'], [dict(kind='happened', node_id=i, text='yes', source='user') for i in ids])
        got = self.got(note['id'])
        self.assertEqual((got['helpful_count'], got['harmful_count'], got['evidence_run_ids']), (1, 0, [out['run_id']]))

    def read_and_close(self, note_id, source='user', resolved=True):
        out = self.save([pos('a', part='P')], notes_shown=[note_id])
        return self.record(out['run_id'], [dict(kind='result', text='it went fine', source=source)], resolved=resolved)

    def test_a_note_read_in_ten_checked_runs_that_never_matched_is_retired(self):
        note = self.note()
        for _ in range(3):
            self.read_and_close(note['id'], source='agent')       # closed with nothing counted: says nothing
        self.read_and_close(note['id'], resolved=False)           # still open: not checked yet
        for _ in range(9):
            self.read_and_close(note['id'])
        self.assertEqual(self.got(note['id'])['status'], 'candidate')
        last = self.read_and_close(note['id'])
        self.assertEqual([n['id'] for n in last['retired']], [note['id']])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['shown_count'], got['checked_count']), ('retired', 14, 10))
        self.assertIn('never matched', got['retired_reason'])

    def test_a_note_that_matched_once_is_not_dead_weight(self):
        note = self.note()
        run_id, node_id = self.cite(note['id'])
        self.record(run_id, [dict(kind='did_not_happen', node_id=node_id, mitigated=True, text='verified first, nothing bounced', source='user')],
                    resolved=True)
        for _ in range(10):
            self.read_and_close(note['id'])
        self.assertEqual(self.got(note['id'])['status'], 'candidate')

    def test_the_run_a_note_was_born_in_is_not_a_match(self):
        first = self.save([pos('a', part='P')])
        made = self.record(first['run_id'], [dict(kind='miss', text='the sender name was wrong', source='user',
                                                 note=dict(title='Check the sender name', body='Send yourself a test first.'))])
        note_id = made['created_notes'][0]['id']
        for _ in range(10):
            self.read_and_close(note_id)
        self.assertEqual(self.got(note_id)['status'], 'retired')

    def test_the_users_own_notes_are_never_moved_by_the_numbers(self):
        note = self.note(source='user')
        self.assertEqual(note['status'], 'active')                # what the user dictated is active at once
        for _ in range(3):
            run_id, node_id = self.cite(note['id'])
            self.record(run_id, [dict(kind='did_not_happen', node_id=node_id, mitigated=False, text='no', source='user')])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['harmful_count']), ('active', 3))

    def test_only_the_user_activates_a_note_by_hand(self):
        note = self.note()
        err = self.refused(hydra.update_note, note['id'], dict(status='active'))
        self.assertIn('only the user', str(err))
        out = hydra.update_note(self.db, note['id'], dict(status='active', actor='user'))['note']
        self.assertEqual((out['status'], out['source']), ('active', 'user'))
        out = hydra.update_note(self.db, note['id'], dict(status='retired', reason='It was about one customer only'))['note']
        self.assertEqual((out['status'], out['retired_reason']), ('retired', 'It was about one customer only'))
        self.refused(hydra.update_note, note['id'], dict(status='candidate', actor='user'))
        back = hydra.update_note(self.db, note['id'], dict(status='active', actor='user'))['note']
        self.assertEqual((back['status'], back['retired_reason']), ('active', None))

    def test_a_note_retired_by_hand_stays_retired(self):
        note = self.note()
        hydra.update_note(self.db, note['id'], dict(status='retired'))
        for _ in range(2):
            run_id, node_id = self.cite(note['id'])
            self.record(run_id, [dict(kind='happened', node_id=node_id, text='it bounced', source='user')])
        got = self.got(note['id'])
        self.assertEqual((got['status'], got['evidence_run_ids']), ('retired', [1, 2]))

    def test_a_note_the_user_rewrites_becomes_theirs(self):
        note = self.note(applies_when='Any bulk send', review_at='2027-01-31')
        narrowed = hydra.update_note(self.db, note['id'], dict(applies_when='A first email to someone who does not know us'))
        self.assertEqual(narrowed['note']['source'], 'agent')     # an agent's edit leaves it with the numbers
        self.assertNotIn('hint', narrowed)
        out = hydra.update_note(self.db, note['id'], dict(body='A list older than 90 days bounces. Verify it.', actor='user'))
        self.assertEqual((out['note']['source'], out['note']['status'], out['note']['review_at']), ('user', 'candidate', '2027-01-31'))
        self.assertIn('status "active"', out['hint'])
        cleared = hydra.update_note(self.db, note['id'], dict(applies_when=None, review_at=''))['note']
        self.assertEqual((cleared['applies_when'], cleared['review_at']), (None, None))
        untouched = hydra.update_note(self.db, note['id'], dict(title=None, body=None, domain=None))['note']
        self.assertEqual((untouched['title'], untouched['domain']), (note['title'], 'general'))
        for name, patch in {
            'a date that does not exist': dict(review_at='2027-02-30'),
            'a date in another shape': dict(review_at='31.01.2027'),
            'a title that is too long': dict(title='x' * 121),
            'a body that is too long': dict(body='x' * 601),
            'an empty title': dict(title=' '),
            'an unknown mark': dict(mark='great'),
            'a run that is not there': dict(mark='harmful', run_id=99),
        }.items():
            with self.subTest(name):
                self.refused(hydra.update_note, note['id'], patch)
        self.refused(hydra.update_note, 999, dict(title='x'))
        events = [e['op'] for e in hydra.get_note(self.db, note['id'])['events']]
        self.assertEqual(events, ['edit', 'edit', 'edit', 'add'])  # newest first; a refused change leaves no trace

    def test_the_users_misleading_mark_counts_as_a_false_alarm(self):
        note = self.note()
        for _ in range(3):
            out = hydra.update_note(self.db, note['id'], dict(mark='harmful', actor='user', reason='It fires on fresh lists too'))
        self.assertEqual((out['note']['status'], out['note']['harmful_count']), ('retired', 3))
        self.assertEqual([n['id'] for n in out['retired']], [note['id']])
        other = self.note(title='Another')
        for _ in range(3):
            got = hydra.update_note(self.db, other['id'], dict(mark='harmful'))   # an agent's mark is kept, not counted
        self.assertEqual((got['note']['status'], got['note']['harmful_count']), ('candidate', 0))

    def test_a_note_can_ask_to_be_looked_at_again(self):
        due = self.note(title='Due', review_at='2020-01-01', source='user')
        later = self.note(title='Later', review_at='2999-01-01', source='user')
        seen = {n['id']: n['review_due'] for n in hydra.get_context(self.db, 'general')['notes']}
        self.assertEqual(seen, {due['id']: True, later['id']: False})

    def test_a_note_needs_a_title_and_a_body(self):
        for name, fields in {
            'no title': dict(body='x'),
            'no body': dict(title='x'),
            'an unknown source': dict(title='x', body='y', source='owner'),
            'a run that is not there': dict(title='x', body='y', run_id=42),
            'not an object': ['x'],
        }.items():
            with self.subTest(name):
                self.refused(hydra.create_note, fields)
        self.assertEqual(self.count('notes'), 0)


class WhatARunReads(Case):
    def test_reads_the_closest_notes_first(self):
        for title, fields in (('General', {}), ('Email', dict(domain='email')), ('Cold email', dict(domain='email.cold')),
                              ('Cold email to companies', dict(domain='email.cold.b2b')), ('Newsletter', dict(domain='email.newsletter')),
                              ('Ads', dict(domain='ads')), ('Only for the shop', dict(domain='email', project='Shop'))):
            self.note(title=title, source='user', **fields)
        # its own tag, its parents, its children, general, then the rest of the family
        plain = hydra.get_context(self.db, 'email.cold', 'a cold email to 300 people')
        self.assertEqual([n['title'] for n in plain['notes']], ['Cold email', 'Email', 'Cold email to companies', 'General', 'Newsletter'])
        shop = hydra.get_context(self.db, 'email.cold', 'a cold email to 300 people', 'shop')
        self.assertEqual([n['title'] for n in shop['notes']],
                         ['Cold email', 'Only for the shop', 'Email', 'Cold email to companies', 'General', 'Newsletter'])
        # a run tagged more loosely still reads what was learned under a narrower tag, the shallower first
        loose = hydra.get_context(self.db, 'email', 'a cold email')
        self.assertEqual([n['title'] for n in loose['notes']], ['Email', 'Cold email', 'Newsletter', 'Cold email to companies', 'General'])
        self.assertEqual([n['title'] for n in hydra.get_context(self.db, 'general')['notes']], ['General'])
        self.assertEqual([n['title'] for n in hydra.get_context(self.db, None)['notes']], ['General'])
        self.assertEqual([n['title'] for n in hydra.get_context(self.db, 'pricing')['notes']], ['General'])   # another family

    def test_shows_the_tags_already_in_use(self):
        self.assertEqual(hydra.get_context(self.db, 'email')['tags_in_use'], [])
        self.note(title='One', domain='email.cold')
        self.note(title='Two', domain='email.cold', source='user')
        self.note(title='Three', domain='ads', source='user')
        hydra.update_note(self.db, self.note(title='Gone', domain='legal')['id'], dict(status='retired'))
        for tag in ('email.cold', 'email.cold', 'product'):
            self.save([pos('a', part='P')], domain=tag)
        self.assertEqual(hydra.get_context(self.db, 'anything')['tags_in_use'],
                         [dict(tag='email.cold', notes=2, runs=2), dict(tag='ads', notes=1, runs=0), dict(tag='product', notes=0, runs=1)])

    def test_words_rank_inside_a_tier_and_never_lift_a_general_note_over_a_closer_one(self):
        self.note(title='Refund emails get forwarded to the bank', source='user')
        self.note(title='Check the unsubscribe link', domain='email', source='user')
        self.note(title='Refund wording', domain='email', source='user')
        got = hydra.get_context(self.db, 'email', 'refund wording bank')
        self.assertEqual([n['title'] for n in got['notes']],
                         ['Refund wording', 'Check the unsubscribe link', 'Refund emails get forwarded to the bank'])

    def test_reads_eight_notes_and_three_candidates_at_most(self):
        for i in range(10):
            self.note(title='Note %d' % i, source='user')
        self.note(title='A candidate nobody confirmed')              # no evidence: not shown
        hydra.update_note(self.db, self.note(title='Retired', source='user')['id'], dict(status='retired'))
        for i in range(4):
            run = self.save([pos('a', part='P')])
            self.record(run['run_id'], [dict(kind='miss', text='miss %d' % i, source='user', note=dict(title='Lesson %d' % i, body='What went wrong.'))])
        got = hydra.get_context(self.db, 'general')
        self.assertEqual((len(got['notes']), len(got['candidates'])), (8, 3))
        self.assertTrue(all(c['evidence_runs'] == 1 for c in got['candidates']))
        self.assertNotIn('Retired', [n['title'] for n in got['notes']])
        self.assertEqual(got['limits']['serious_score'], 7)

    def test_finds_words_whatever_their_capitals_in_any_language(self):
        self.note(title='\u0130ADE s\u00fcreci uzun s\u00fcrer', body='Iade talebi 14 g\u00fcn\u00fc ge\u00e7er.', source='user')
        self.assertEqual(hydra.list_notes(self.db, 'all', None, 'iade')['count'], 1)
        self.assertEqual(hydra.list_notes(self.db, 'all', None, 'S\u00dcREC')['count'], 1)     # the beginning of a word is enough
        self.assertEqual(hydra.list_notes(self.db, 'all', None, 'kargo')['count'], 0)
        self.assertEqual(hydra.list_notes(self.db, 'all', None, '...')['count'], 0)
        self.save([pos('a', part='P')], idea='So\u011fuk E-POSTA: I\u015eIK kampanyas\u0131')
        self.save([pos('a', part='P')], idea='Raise the price by 10%')
        self.assertEqual(hydra.list_runs(self.db, None, None, '\u0131\u015f\u0131k')['total'], 1)
        self.assertEqual(hydra.list_runs(self.db, None, None, 'e-posta')['total'], 1)
        self.assertEqual(hydra.list_runs(self.db, None, None, '10%')['total'], 1)                 # % is text, not a wildcard
        self.assertEqual(hydra.list_runs(self.db, None, None, '1_%')['total'], 0)
        for words, found in (('price raise', 1),       # every word, in any order
                             ('pri rai', 1),           # the beginning of a word is enough
                             ('rice by 10', 1),        # or the exact text, wherever it is
                             ('price invoice', 0),     # one word that is not there
                             ('rice raise', 0)):
            with self.subTest(words):
                self.assertEqual(hydra.list_runs(self.db, None, None, words)['total'], found)

    def test_lists_notes_and_runs_by_status_and_tag(self):
        self.note(title='Active', source='user', domain='email.cold')
        self.note(title='Candidate', domain='ads')
        self.assertEqual([n['title'] for n in hydra.list_notes(self.db)['notes']], ['Active'])
        self.assertEqual([n['title'] for n in hydra.list_notes(self.db, 'all')['notes']], ['Active', 'Candidate'])
        self.assertEqual([n['title'] for n in hydra.list_notes(self.db, 'all', 'email')['notes']], ['Active'])
        self.refused(hydra.list_notes, 'archived')
        first = self.save([pos('a', part='P')], domain='email.cold')
        self.save([pos('a', part='P')], domain='ads')
        self.record(first['run_id'], resolved=True)
        self.assertEqual([r['id'] for r in hydra.list_runs(self.db)['runs']], [2, 1])              # newest first
        self.assertEqual([r['id'] for r in hydra.list_runs(self.db, 'open')['runs']], [2])
        self.assertEqual([r['id'] for r in hydra.list_runs(self.db, 'resolved')['runs']], [1])
        self.assertEqual([r['id'] for r in hydra.list_runs(self.db, 'all', 'email')['runs']], [1])
        page = hydra.list_runs(self.db, None, None, None, 1, 1)
        self.assertEqual(([r['id'] for r in page['runs']], page['total']), ([1], 2))
        self.refused(hydra.list_runs, 'closed')
        self.refused(hydra.get_run, 99)


class TheScorecard(Case):
    def test_an_empty_store_has_no_score(self):
        m = hydra.get_metrics(self.db)
        self.assertEqual(m['outcomes'], dict(foreseen=0, missed=0, prevented=0, false_alarms=0, real_negatives=0, foreseen_share=None))
        self.assertEqual(m['runs']['total'], 0)

    def test_counts_what_the_trees_foresaw_and_what_they_missed(self):
        out = self.save([
            serious('old', part='The list'),
            serious('new', part='The list', round=2, probability='high'),
            serious('spam', part='The offer', probability='high'),
            serious('late', part='The timing', probability='high'),
        ], decision='change')
        ids = {n['key']: n['id'] for n in out['node_ids']}
        self.record(out['run_id'], [
            dict(kind='happened', node_id=ids['old'], text='on the replaced round: not counted', source='user'),
            dict(kind='happened', node_id=ids['new'], text='it bounced', source='user'),
            dict(kind='did_not_happen', node_id=ids['spam'], mitigated=True, text='started with 50', source='measured'),
            dict(kind='did_not_happen', node_id=ids['late'], mitigated=False, text='nobody minded', source='user'),
            dict(kind='miss', text='the sender name was wrong', source='user'),
            dict(kind='miss', text='an agent guess', source='agent'),
        ], resolved=True)
        m = hydra.get_metrics(self.db)
        self.assertEqual(m['outcomes'], dict(foreseen=1, missed=1, prevented=1, false_alarms=1, real_negatives=2, foreseen_share=0.5))
        self.assertEqual(m['runs'], dict(total=1, open=0, resolved=1, changed=1, stopped=0))
        self.assertEqual(m['notes'], dict(active=0, candidate=0, retired=0))

    def test_prints_a_run_as_a_tree(self):
        out = self.save([
            pos('a', part='The list', text='The list is ready', probability='high'),
            serious('b', parent='a', text='Old addresses bounce', probability='medium', irreversible=True),
            pos('c', parent='b', text='A clean list afterwards', score=6),
            neg('d', part='The list', text='It reaches the wrong people', score=5, probability='low'),
            pos('e', part='The list', round=2, text='A verified list', score=7),
        ], summary='Verification added.', decision='change')
        ids = {n['key']: n['id'] for n in out['node_ids']}
        self.record(out['run_id'], [
            dict(kind='did_not_happen', node_id=ids['e'], text='it was not ready in time', source='user'),
            dict(kind='miss', text='The sender name was wrong', severity=7, source='user'),
        ], resolved=True)
        text = hydra.tree_text(self.db, out['run_id'])
        lines = text.split('\n')
        self.assertEqual(lines[0], 'Run 1   standard   general   resolved')
        self.assertIn('The list   (round 1, replaced by a later round)', lines)
        self.assertIn('The list   (round 2)', lines)
        self.assertIn('\u251c\u2500 [+5 high] The list is ready   #%d' % ids['a'], lines)
        self.assertIn('\u2502  \u2514\u2500 [-8 medium] Old addresses bounce  (cannot be undone)   #%d' % ids['b'], lines)
        self.assertIn('\u2502     \u2502  prevent: verify the addresses first', lines)
        self.assertIn('\u2502     \u2502  signal: more than 5 in 100 bounce', lines)
        self.assertIn('\u2502     \u2514\u2500 [+6 unknown] A clean list afterwards   #%d' % ids['c'], lines)
        self.assertIn('\u2514\u2500 [-5 low] It reaches the wrong people   #%d' % ids['d'], lines)
        self.assertIn('\u2514\u2500 [+7 unknown] A verified list  => did not happen   #%d' % ids['e'], lines)
        self.assertIn('  MISSED: The sender name was wrong, 7 of 10   (user)', lines)
        self.assertLess(lines.index('The list   (round 1, replaced by a later round)'), lines.index('The list   (round 2)'))


class TheCommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hydra-cli-')
        self.home = os.path.join(self.tmp, 'store')   # not there yet: the script makes it

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, **extra):
        env = dict(os.environ, HYDRA_HOME=self.home, PYTHONIOENCODING='utf-8')
        env.update(extra)
        return env

    def cli(self, *args, **kw):
        """(exit code, stdout). Pass text= for stdin; without it stdin is empty."""
        text = kw.pop('text', None)
        feed = dict(input=text) if text is not None else dict(stdin=subprocess.DEVNULL)
        done = subprocess.run([sys.executable, SCRIPT] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, encoding='utf-8', env=self.env(**kw), timeout=120, **feed)
        return done.returncode, done.stdout

    def call(self, *args, **kw):
        """(exit code, the JSON it printed)."""
        code, out = self.cli(*args, **kw)
        return code, json.loads(out)

    RUN = json.dumps(body([pos('a', part='The list'), serious('b', parent='a')], domain='email.cold', level='quick'))

    def test_a_run_from_the_first_read_to_the_scorecard(self):
        code, context = self.call('context', 'email.cold', 'a cold email to 300 people')
        self.assertEqual((code, context['notes'], context['domain']), (0, [], 'email.cold'))
        code, saved = self.call('save', text=self.RUN)
        self.assertEqual((code, saved['run_id']), (0, 1))
        code, tree = self.cli('tree', '1')
        self.assertEqual(code, 0)
        self.assertIn('[-8 unknown] a bad outcome', tree)
        request = os.path.join(self.tmp, 'outcome.json')    # a file works where a here-document does not
        with open(request, 'w', encoding='utf-8') as f:
            json.dump(dict(resolved=True, outcomes=[
                dict(kind='happened', node_id=2, text='14 bounced', source='user'),
                dict(kind='miss', text='the sender name was wrong', source='user', note=dict(title='Check the sender name', body='Send a test first.')),
            ]), f)
        code, out = self.call('outcome', '1', request)
        self.assertEqual((code, out['status'], out['created_notes'][0]['status']), (0, 'resolved', 'candidate'))
        code, changed = self.call('note', '1', text=json.dumps(dict(applies_when='A bulk send')))
        self.assertEqual((code, changed['note']['applies_when']), (0, 'A bulk send'))
        code, added = self.call('note', text=json.dumps(dict(title='Mine', body='What I learned.', source='user')))
        self.assertEqual((code, added['note']['status']), (0, 'active'))
        self.assertEqual(self.call('notes', 'all')[1]['count'], 2)
        self.assertEqual(self.call('notes')[1]['count'], 1)
        self.assertEqual(self.call('runs', 'resolved', 'launch email')[1]['total'], 1)
        self.assertEqual(self.call('run', '1')[1]['run']['status'], 'resolved')
        self.assertEqual(self.call('metrics')[1]['outcomes']['foreseen_share'], 0.5)

    def test_exit_1_and_the_reason_when_it_refuses(self):
        for name, args, text in (
            ('a tree that breaks a rule', ['save'], json.dumps(body([neg('a', part='P', score=9)]))),
            ('JSON that does not parse', ['save'], '{"idea": '),
            ('no JSON at all', ['save'], None),
            ('a list where an object belongs', ['save'], '[]'),
            ('a file that is not there', ['save', os.path.join(self.tmp, 'nope.json')], None),
            ('an unknown command', ['delete', '1'], None),
            ('a run id that is not a number', ['run', 'first'], None),
            ('outcome without a run id', ['outcome'], '{}'),
            ('context without a tag', ['context'], None),
            ('a run that is not there', ['tree', '5'], None),
        ):
            with self.subTest(name):
                code, out = self.call(*args, text=text)
                self.assertEqual(code, 1)
                self.assertTrue(out['error'])
        code, out = self.call('save', text=json.dumps(body([neg('a', part='P', score=9), pos('b', part='P', score=12)])))
        self.assertEqual(len(out['problems']), 2)
        self.assertEqual(self.call('runs')[1]['total'], 0)
        self.assertEqual(self.cli('--help')[0], 0)
        self.assertEqual(self.cli()[0], 1)

    def test_exit_2_when_the_store_itself_fails(self):
        blocked = os.path.join(self.tmp, 'a-file')
        with open(blocked, 'w') as f:
            f.write('not a folder')
        code, out = self.call('runs', HYDRA_HOME=blocked)
        self.assertEqual(code, 2)
        self.assertIn('could not be opened', out['error'])
        self.cli('runs')                                    # a good store, then one from a later version of the script
        import sqlite3
        db = sqlite3.connect(os.path.join(self.home, 'hydra.db'))
        db.execute('PRAGMA user_version = %d' % (hydra.SCHEMA_VERSION + 1))
        db.commit()
        db.close()
        code, out = self.call('runs')
        self.assertEqual(code, 2)
        self.assertIn('newer hydra.py', out['error'])

    def test_keeps_text_in_any_language(self):
        idea = 'So\u011fuk e-posta: \u00e7ok \u015f\u0131k bir ba\u015fl\u0131k \u2014 \u65e5\u672c\u8a9e \U0001f409'
        code, saved = self.call('save', text=json.dumps(body([pos('a', part='Ba\u015fl\u0131k', text='\u0130yi g\u00f6r\u00fcn\u00fcr')], idea=idea),
                                                        ensure_ascii=False))
        self.assertEqual(code, 0)
        self.assertEqual(self.call('run', '1')[1]['run']['idea'], idea)
        code, tree = self.cli('tree', '1')
        self.assertIn(idea, tree)
        self.assertIn('\u0130yi g\u00f6r\u00fcn\u00fcr', tree)
        self.assertEqual(self.call('runs', 'all', '\u015eIK')[1]['total'], 1)

    def together(self, text, count=12):
        """Start `count` saves at the same moment: [(exit code, stdout)]."""
        procs = [subprocess.Popen([sys.executable, SCRIPT, 'save'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env=self.env()) for _ in range(count)]
        for p in procs:
            p.stdin.write(text.encode('utf-8'))
            p.stdin.close()
        results = []
        for p in procs:
            out = p.stdout.read()
            p.stderr.read()
            results.append((p.wait(timeout=120), out.decode('utf-8')))
            p.stdout.close()
            p.stderr.close()
        return results

    def test_many_saves_at_once_all_land(self):
        import sqlite3
        results = self.together(self.RUN)                   # the store does not exist yet: they race to make it
        self.assertEqual([code for code, _ in results], [0] * 12)
        self.assertEqual(sorted(json.loads(out)['run_id'] for _, out in results), list(range(1, 13)))
        # Now twelve that all read the same note before they write, and all rebuild it afterwards.
        self.assertEqual(self.call('note', text=json.dumps(dict(title='Old addresses bounce', body='Verify the list first.')))[0], 0)
        citing = json.dumps(body([serious('n', part='The list', note_id=1)], notes_shown=[1]))
        results = self.together(citing)
        self.assertEqual([code for code, _ in results], [0] * 12, [out for code, out in results if code])
        db = sqlite3.connect(os.path.join(self.home, 'hydra.db'))
        self.assertEqual(db.execute('SELECT count(*), count(DISTINCT run_id) FROM nodes').fetchone(), (36, 24))
        self.assertEqual(db.execute('SELECT count(*) FROM nodes c JOIN nodes p ON p.id = c.parent_id WHERE p.run_id <> c.run_id').fetchone()[0], 0)
        self.assertEqual(db.execute('SELECT shown_count FROM notes WHERE id = 1').fetchone()[0], 12)
        db.close()

    @unittest.skipIf(os.name == 'nt', 'folder modes and select() on a pipe are POSIX')
    def test_the_store_is_the_users_only_and_a_forgotten_body_does_not_hang(self):
        self.cli('runs')
        self.assertEqual(stat.S_IMODE(os.stat(self.home).st_mode), 0o700)
        p = subprocess.Popen([sys.executable, SCRIPT, 'save'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=self.env(HYDRA_STDIN_WAIT='1'))        # stdin stays open and nothing is ever written
        try:
            out = p.stdout.read()
            self.assertEqual(p.wait(timeout=30), 1)
            self.assertIn('no JSON on stdin', json.loads(out.decode('utf-8'))['error'])
        finally:
            p.stdin.close()
            p.stdout.close()
            p.stderr.close()


class TheSkillFile(unittest.TestCase):
    """SKILL.md is what an agent follows. Its examples are run here, as written, against a new store."""

    def setUp(self):
        with open(SKILL, encoding='utf-8') as f:
            self.text = f.read()
        self.tmp = tempfile.mkdtemp(prefix='hydra-skill-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_header_is_one_a_skill_loader_accepts(self):
        match = re.match(r'---\n(.*?)\n---\n', self.text, re.S)
        self.assertTrue(match, 'SKILL.md starts with a --- header')
        fields = dict(line.split(': ', 1) for line in match.group(1).split('\n') if line.strip())
        self.assertEqual(fields['name'], 'hydra')                       # the folder it is installed into
        self.assertTrue(20 < len(fields['description']) <= 1024)        # the Agent Skills limit
        self.assertNotIn(': ', fields['description'])                   # either would end a plain YAML value early
        self.assertNotIn(' #', fields['description'])
        self.assertLess(len(self.text.split('\n')), 500)                # what Claude Code asks of a SKILL.md

    def test_every_example_works_as_written(self):
        examples = re.findall(r'hydra\.py" (save|outcome \d+|note(?: \d+)?) <<\'JSON\'\n(.*?)\nJSON\n', self.text, re.S)
        self.assertEqual([args for args, _ in examples], ['save', 'outcome 1', 'note', 'note 1'], 'the examples tell one story, in this order')
        env = dict(os.environ, HYDRA_HOME=os.path.join(self.tmp, 'store'), PYTHONIOENCODING='utf-8')
        for args, text in examples:
            with self.subTest(args):
                done = subprocess.run([sys.executable, SCRIPT] + args.split(), input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      universal_newlines=True, encoding='utf-8', env=env, timeout=120)
                self.assertEqual(done.returncode, 0, done.stdout)
        db = hydra.open_db(os.path.join(self.tmp, 'store', 'hydra.db'))
        try:
            run = hydra.get_run(db, 1)
            self.assertEqual(run['run']['status'], 'resolved')
            self.assertEqual(sorted(o['kind'] for o in run['outcomes']), ['did_not_happen', 'happened', 'miss', 'result'])
            note = hydra.get_note(db, 1)['note']
            self.assertEqual((note['status'], note['evidence_run_ids']), ('candidate', [1]))
            self.assertIn('sender settings', note['applies_when'])        # the last example narrowed it
            dictated = hydra.get_note(db, 2)['note']
            self.assertEqual((dictated['status'], dictated['source'], dictated['domain']), ('active', 'user', 'email.cold'))
        finally:
            db.close()

    def test_names_every_command_the_script_has(self):
        for command in hydra.COMMANDS.split(', '):
            self.assertRegex(self.text, r'hydra\.py" %s\b' % command)


if __name__ == '__main__':
    unittest.main(verbosity=2)
