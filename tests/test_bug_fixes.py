"""Regression tests for verified bug fixes from OpenCode Audit Fix Phase."""
import unittest
from app import app


class TestBugFixes(unittest.TestCase):
    """Tests for verified functional bugs that were fixed."""

    def setUp(self):
        self.app = app.test_client()

    def test_project_recommender_returns_deployment_field(self):
        """Bug: rec.deploy raised AttributeError - should be rec.deployment."""
        res = self.app.post('/api/project-recommender',
                          json={'request_text': 'mobile app'})
        self.assertEqual(res.status_code, 200,
                        "recommender endpoint should return 200, not 500")
        data = res.get_json()
        self.assertIn('deployment', data,
                     "Response should include 'deployment' field")
        self.assertIsInstance(data['deployment'], list,
                             "deployment should be a list")

    def test_repository_catalog_returns_repositories_not_skills(self):
        """Bug: Repository Center JS expected data.skills but API returned data.repositories."""
        res = self.app.get('/api/repository-catalog')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('repositories', data,
                     "API should return 'repositories' field")
        self.assertIn('total', data, "API should return 'total' count")

    def test_repo_center_frontend_expects_repositories(self):
        """Simulate the frontend JavaScript expecting data.repositories."""
        res = self.app.get('/api/repository-catalog')
        data = res.get_json()
        # This is what the frontend JS does: repos = data.repositories || []
        repos = data.get('repositories', [])
        self.assertIsInstance(repos, list, "repositories should be a list")

    def test_skills_api_returns_skills(self):
        """Verify /api/skills returns data.skills for frontend compatibility."""
        res = self.app.get('/api/skills')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('skills', data, "API should return 'skills' field")

    def test_recommender_with_detailed_response(self):
        """Test full recommender response structure."""
        res = self.app.post('/api/project-recommender',
                          json={
                              'request_text': 'web dashboard',
                              'needs_auth': True,
                              'needs_database': True
                          })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()

        # Check all recommended fields exist
        expected_fields = ['project_type', 'stack', 'why', 'repositories',
                          'resources', 'deployment', 'compatibility_notes',
                          'verified', 'note', 'skills_suggested']
        for field in expected_fields:
            self.assertIn(field, data, f"Missing field: {field}")

        # Check repositories have proper structure
        for repo in data['repositories']:
            if isinstance(repo, dict):
                self.assertIn('name', repo)


class TestInputValidation(unittest.TestCase):
    """Tests for proper JSON error handling."""

    def setUp(self):
        self.app = app.test_client()

    def test_recommender_handles_empty_text(self):
        """Recommender should handle empty request_text gracefully."""
        res = self.app.post('/api/project-recommender', json={})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('deployment', data)

    def test_recommender_handles_invalid_types(self):
        """Recommender should coerce string resources to list."""
        res = self.app.post('/api/project-recommender',
                          json={'resources': 'low,mobile'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('deployment', data)


if __name__ == '__main__':
    unittest.main()