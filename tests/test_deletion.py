import unittest
from unittest.mock import patch

import core
import scholarship as s
import test_scholarship


class DeletionTests(unittest.TestCase):
    setUp = test_scholarship.ScholarshipTests.setUp
    model = test_scholarship.ScholarshipTests.model
    run_session = test_scholarship.ScholarshipTests.run_session

    def test_chat_deletion_cleans_memory_events_and_context_but_keeps_paper(self):
        job = self.run_session()
        core.events(job["id"], "system", "Recorded event")
        followup = s.create("Follow up", "discuss", context_session_id=job["id"])
        s.control(followup["id"], "pause")
        s.delete_session(job["id"])
        self.assertIsNone(core.get("job", job["id"]))
        self.assertFalse(any(m["session_id"] == job["id"] for m in core.all_items("memory")))
        self.assertFalse(any(e["job_id"] == job["id"] for e in core.all_items("event")))
        self.assertIsNone(s.get(followup["id"])["context_session_id"])
        self.assertFalse(any(e.get("session_id") == job["id"] for e in s.get(followup["id"])["shared_context"]))
        self.assertEqual(core.paper(), self.version)

    def test_active_requests_block_deletion_and_late_results_cannot_recreate_chat(self):
        job = s.create("Question", "discuss")
        with self.assertRaisesRegex(ValueError, "Pause or stop"):
            s.delete_session(job["id"])
        with self.assertRaisesRegex(ValueError, "Pause or stop"):
            core.delete_project()
        def late(*args, **kwargs):
            s.control(job["id"], "pause")
            s.delete_session(job["id"])
            return {"kind": "hypothesis", "queries": [], "missing_evidence": []}
        with patch("providers.complete", side_effect=late):
            s.execute(job["id"])
        self.assertIsNone(core.get("job", job["id"]))

    def test_project_deletion_is_scoped_and_default_is_not_recreated(self):
        other = core.create_project("Keep this project")
        self.run_session()
        core.delete_project()
        core.ensure_projects()
        self.assertIsNone(core.get("project", "default"))
        with self.assertRaisesRegex(ValueError, "Unknown project"):
            core.put("event", {"id": "late"})
        with core.project_scope(other["id"]):
            self.assertEqual(core.paper()["title"], "Keep this project")
            self.assertEqual(core.all_items("job"), [])
            self.assertIsNone(core.get("version", self.version["id"]))

    def test_last_project_replaced_with_empty_project(self):
        result = core.delete_project()
        self.assertNotEqual(result["next_project"], "default")
        self.assertEqual(len(core.all_items("project")), 1)
        with core.project_scope(result["next_project"]):
            self.assertEqual(core.paper()["sections"], [])
            self.assertEqual(core.all_items("memory"), [])

    def test_other_project_chat_cannot_be_deleted(self):
        job = self.run_session()
        other = core.create_project("Other")
        with core.project_scope(other["id"]):
            with self.assertRaisesRegex(ValueError, "Unknown session"):
                s.delete_session(job["id"])
        self.assertIsNotNone(core.get("job", job["id"]))
