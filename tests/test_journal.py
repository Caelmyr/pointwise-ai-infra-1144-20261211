from support import Fixture, JOB, RAIL


class TestJournal(Fixture):
    def setUp(self):
        super().setUp()
        self.publish_scale()

    def test_audit_binds_staging_and_active_rack_proof(self):
        plan = self.prepare()
        before = self.run_op('audit-job', JOB)
        self.assertFalse(before['fitted'])
        self.assertTrue(before['stage_logged'])
        self.fit(plan)
        result = self.run_op('audit-job', JOB)
        self.assertEqual(result['proof'], plan['proof'])
        self.assertTrue(result['fitted'])
        self.assertTrue(result['mounted_consistent'])

    def test_receipt_audit_uses_recorded_shade_and_index(self):
        self.shadow([[3, 4]])
        self.fit(self.prepare())
        original = self.pulse('blocked', 2)
        self.shadow([], 'open', 1)
        checked = self.run_op('audit-pulse', RAIL | {'pulse': 'blocked'})
        self.assertEqual(checked['shadow_revision'], 1)
        self.assertEqual(checked['sequence'], original['sequence'])
        self.assertTrue(checked['linked'])
        self.assertTrue(checked['is_in_recorded_band'])

    def test_timeline_cursor_filters_action_and_ref(self):
        card = self.prepare()
        self.fit(card)
        self.run_op('eject', JOB)
        first = self.run_op('journal', RAIL | {'ref': 'night', 'limit': 1})
        self.assertEqual(first['events'][0]['action'], 'stage')
        later = self.run_op('journal', RAIL | {'ref': 'night', 'after': first['next_after']})
        self.assertEqual([entry['action'] for entry in later['events']], ['fit', 'eject'])
        exact = self.run_op('journal', RAIL | {'ref': 'night', 'action': 'eject'})
        self.assertEqual(exact['events'], later['events'][1:])

    def test_fitted_job_trace_can_be_walked_without_mixing_jobs(self):
        card = self.prepare()
        self.fit(card)
        self.run_op('eject', JOB)
        self.fit(self.prepare('indexed', 'second'))
        data = self.run_op('job-events', JOB | {'limit': 2})
        self.assertEqual(list(data['last_by_action']), ['stage', 'fit'])
        rest = self.run_op('job-events', JOB | {'after': data['next_after']})
        self.assertEqual(list(rest['last_by_action']), ['eject'])
        self.assertIsNone(rest['next_after'])

    def test_pulse_links_require_original_receipt_and_event(self):
        self.fit(self.prepare())
        one = self.pulse('one', 2)
        two = self.pulse('two', 3)
        page = self.run_op('pulse-links', RAIL | {'limit': 1})
        self.assertEqual(page['linked'], 1)
        self.assertEqual(page['links'][0]['sequence'], one['sequence'])
        more = self.run_op('pulse-links', RAIL | {'after': page['next_after']})
        self.assertEqual(more['links'][0]['sequence'], two['sequence'])
        self.assertGreater(more['links'][0]['event_sequence'], page['links'][0]['event_sequence'])

    def test_span_rollup_respects_exact_last_event_and_rail(self):
        self.fit(self.prepare())
        self.pulse('one', 2)
        view = self.run_op('journal-state', RAIL)
        self.assertEqual(view['last_action'], 'pulse')
        rollup = self.run_op('rollup', RAIL | {'first': view['latest_sequence'], 'last': view['latest_sequence']})
        self.assertEqual(rollup['counts'], [{'action': 'pulse', 'events': 1}])
        self.assertEqual(rollup['count'], 1)

    def test_modified_activity_event_cannot_attest_original_receipt(self):
        self.fit(self.prepare())
        before = self.pulse('one', 2)
        with self.store.session(True) as db:
            db.execute("UPDATE journal SET details=? WHERE action='pulse' AND ref='one'",
                       ('{"sequence":99,"outcome":"emitted"}',))
        audit = self.run_op('audit-pulse', RAIL | {'pulse': 'one'})
        self.assertEqual(audit['sequence'], before['sequence'])
        self.assertFalse(audit['linked'])
        checks = self.run_op('pulse-links', RAIL)
        self.assertEqual(checks['linked'], 0)
        self.assertIsNone(checks['links'][0]['event_sequence'])
