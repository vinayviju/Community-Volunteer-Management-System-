"""
Profile and Admin Management tests for Community Volunteer Management System.
Tests: profile viewing/editing, admin user management, account activation/deactivation.
"""
import pytest
from app import db, User, VolunteerProfile, OrganizerProfile


class TestProfile:
    """Test user profile viewing and editing."""

    def test_volunteer_profile_view(self, client, volunteer_user, app):
        """Test volunteer can view their profile."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            response = client.get('/profile')
            assert response.status_code == 200
            assert b'Test Volunteer' in response.data
            assert b'Volunteer' in response.data

    def test_organizer_profile_view(self, client, organizer_user, app):
        """Test organizer can view their profile."""
        with app.app_context():
            client.post('/login', data={
                'email': 'organizer@test.com',
                'password': 'organizer123'
            }, follow_redirects=True)
            response = client.get('/profile')
            assert response.status_code == 200
            assert b'Test Organizer' in response.data
            assert b'Organizer' in response.data

    def test_admin_profile_view(self, client, admin_user, app):
        """Test admin can view their profile."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/profile')
            assert response.status_code == 200
            assert b'Test Admin' in response.data
            assert b'Admin' in response.data

    def test_volunteer_profile_edit(self, client, volunteer_user, app):
        """Test volunteer can edit their profile."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)

            # Get the profile edit page (to ensure it loads)
            response = client.get('/profile/edit')
            assert response.status_code == 200

            # Submit updated profile
            response = client.post('/profile/edit', data={
                'name': 'Updated Volunteer',
                'phone': '9998887777',
                'skills': 'Python, JavaScript',
                'experience': '3 years',
                'availability': 'Weekends',
                'address': '123 Updated St'
            }, follow_redirects=True)
            assert response.status_code == 200

            # Verify updates
            user = User.query.filter_by(email='volunteer@test.com').first()
            assert user.name == 'Updated Volunteer'
            assert user.phone == '9998887777'
            profile = VolunteerProfile.query.filter_by(user_id=user.id).first()
            assert profile.skills == 'Python, JavaScript'
            assert profile.experience == '3 years'
            assert profile.availability == 'Weekends'
            assert profile.address == '123 Updated St'

    def test_organizer_profile_edit(self, client, organizer_user, app):
        """Test organizer can edit their profile."""
        with app.app_context():
            client.post('/login', data={
                'email': 'organizer@test.com',
                'password': 'organizer123'
            }, follow_redirects=True)

            response = client.post('/profile/edit', data={
                'name': 'Updated Organizer',
                'phone': '1112223333',
                'organization_name': 'Updated Org',
                'organization_description': 'Updated description'
            }, follow_redirects=True)
            assert response.status_code == 200

            user = User.query.filter_by(email='organizer@test.com').first()
            assert user.name == 'Updated Organizer'
            assert user.phone == '1112223333'
            profile = OrganizerProfile.query.filter_by(user_id=user.id).first()
            assert profile.organization_name == 'Updated Org'
            assert profile.organization_description == 'Updated description'

    def test_unauthenticated_profile_access(self, client, app):
        """Test unauthenticated user cannot access profile."""
        with app.app_context():
            response = client.get('/profile', follow_redirects=True)
            assert response.status_code == 200
            assert b'login' in response.data.lower()


class TestAdminUserManagement:
    """Test admin user management features."""

    def test_admin_users_page_access(self, client, admin_user, app):
        """Test admin can access user management page."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/users')
            assert response.status_code == 200
            assert b'User Management' in response.data or b'Manage Users' in response.data

    def test_admin_users_search(self, client, admin_user, volunteer_user, app):
        """Test admin can search users."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/users?search=Volunteer')
            assert response.status_code == 200
            assert b'Test Volunteer' in response.data

    def test_admin_users_filter_by_role(self, client, admin_user, volunteer_user, organizer_user, app):
        """Test admin can filter users by role."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/users?role=Volunteer')
            assert response.status_code == 200
            assert b'Volunteer' in response.data

    def test_admin_users_filter_by_status(self, client, admin_user, volunteer_user, inactive_user, app):
        """Test admin can filter users by active/inactive status."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/users?status=inactive')
            assert response.status_code == 200
            assert b'Inactive' in response.data

    def test_admin_user_detail_view(self, client, admin_user, volunteer_user, app):
        """Test admin can view user details."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/users/2')  # volunteer_user id
            assert response.status_code == 200
            assert b'Test Volunteer' in response.data

    def test_admin_toggle_user_activate(self, client, admin_user, inactive_user, app):
        """Test admin can activate an inactive user."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)

            # Toggle inactive user to active
            inactive_user_id = inactive_user.id
            response = client.post(f'/admin/users/{inactive_user_id}/toggle', follow_redirects=True)
            assert response.status_code == 200

            # Verify activation
            user = db.session.get(User, inactive_user_id)
            assert user.is_active == 1

    def test_admin_toggle_user_deactivate(self, client, admin_user, volunteer_user, app):
        """Test admin can deactivate an active user."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)

            # Toggle active user to inactive
            response = client.post('/admin/users/2/toggle', follow_redirects=True)
            assert response.status_code == 200

            # Verify deactivation
            user = db.session.get(User, 2)
            assert user.is_active == 0

    def test_admin_cannot_deactivate_self(self, client, admin_user, app):
        """Test admin cannot deactivate their own account."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)

            # Try to toggle own account
            response = client.post('/admin/users/1/toggle', follow_redirects=True)
            assert response.status_code == 200
            # Should remain active
            user = db.session.get(User, 1)
            assert user.is_active == 1

    def test_non_admin_cannot_access_users(self, client, volunteer_user, app):
        """Test non-admin cannot access user management."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            response = client.get('/admin/users')
            assert response.status_code == 403


class TestHealthEndpoint:
    """Test health check endpoint."""

    def test_health_endpoint(self, client, app):
        """Test health endpoint returns healthy status."""
        with app.app_context():
            response = client.get('/health')
            assert response.status_code == 200
            data = response.get_json()
            assert data['status'] == 'healthy'
            assert data['database'] == 'connected'