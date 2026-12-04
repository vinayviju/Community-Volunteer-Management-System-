"""
Authentication tests for Community Volunteer Management System.
Tests: registration, login, logout, role-based access, password hashing.
"""
import logging
import smtplib
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

import app as app_module
from app import db, OrganizerProfile, User, VolunteerPhoto, VolunteerProfile


class TestRegistration:
    """Test user registration functionality."""

    def test_volunteer_registration(self, client, app):
        """Test valid volunteer registration."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'New Volunteer',
                'email': 'newvol@test.com',
                'phone': '1112223333',
                'password': 'password123',
                'confirm_password': 'password123',
                'role': 'Volunteer'
            }, follow_redirects=True)
            assert response.status_code == 200

            user = User.query.filter_by(email='newvol@test.com').first()
            assert user is not None
            assert user.role == 'Volunteer'
            assert user.is_active == 1
            assert user.check_password('password123')

            profile = VolunteerProfile.query.filter_by(user_id=user.id).first()
            assert profile is not None

    def test_volunteer_registration_saves_matching_profile_fields(self, client, app):
        with app.app_context():
            response = client.post('/register/volunteer', data={
                'name': 'Prepared Volunteer',
                'email': 'prepared@test.com',
                'phone': '1112223333',
                'skills': 'First aid, gardening',
                'experience': 'Community garden volunteer',
                'availability': 'Weekends',
                'password': 'password123',
                'confirm_password': 'password123',
                'role': 'Volunteer',
            }, follow_redirects=True)
            assert response.status_code == 200
            user = User.query.filter_by(email='prepared@test.com').one()
            profile = VolunteerProfile.query.filter_by(user_id=user.id).one()
            assert profile.skills == 'First aid, gardening'
            assert profile.experience == 'Community garden volunteer'
            assert profile.availability == 'Weekends'

    def test_volunteer_registration_sends_confirmation_to_registered_email(
        self, client, app, monkeypatch,
    ):
        with app.app_context():
            app.config.update({
                'SMTP_HOST': 'smtp.example.test',
                'SMTP_PORT': 587,
                'SMTP_SENDER': 'volunteers@example.com',
                'SMTP_USE_TLS': False,
            })
            smtp = Mock()
            smtp_context = Mock()
            smtp_context.__enter__ = Mock(return_value=smtp)
            smtp_context.__exit__ = Mock(return_value=False)

            def send_message(message):
                user = User.query.filter_by(email='actual-address@test.com').one()
                assert VolunteerProfile.query.filter_by(user_id=user.id).one()
                assert message['To'] == user.email
                return {}

            smtp.send_message.side_effect = send_message
            monkeypatch.setattr(
                app_module.smtplib, 'SMTP', Mock(return_value=smtp_context)
            )

            response = client.post('/register/volunteer', data={
                'name': 'Email Confirmation Volunteer',
                'email': 'actual-address@test.com',
                'phone': '1112223333',
                'password': 'password123',
                'confirm_password': 'password123',
            }, follow_redirects=True)

            assert response.status_code == 200
            smtp.send_message.assert_called_once()
            message = smtp.send_message.call_args.args[0]
            body = message.get_content()
            assert message['To'] == 'actual-address@test.com'
            assert 'Email Confirmation Volunteer' in body
            assert 'Your volunteer registration is confirmed.' in body
            assert 'Registered email: actual-address@test.com' in body
            assert 'Account type: Volunteer' in body

    def test_volunteer_registration_email_failure_is_logged_safely(
        self, client, app, monkeypatch, caplog,
    ):
        with app.app_context():
            app.config.update({
                'SMTP_HOST': 'smtp.example.test',
                'SMTP_PORT': 587,
                'SMTP_SENDER': 'volunteers@example.com',
                'SMTP_USE_TLS': False,
            })
            smtp = Mock()
            smtp_context = Mock()
            smtp_context.__enter__ = Mock(return_value=smtp)
            smtp_context.__exit__ = Mock(return_value=False)
            smtp.send_message.side_effect = smtplib.SMTPAuthenticationError(
                535, b'Authentication failed: internal server details'
            )
            monkeypatch.setattr(
                app_module.smtplib, 'SMTP', Mock(return_value=smtp_context)
            )
            caplog.set_level(logging.ERROR, logger='app')

            response = client.post('/register/volunteer', data={
                'name': 'Email Failure Volunteer',
                'email': 'failure-address@test.com',
                'phone': '1112223333',
                'password': 'password123',
                'confirm_password': 'password123',
            }, follow_redirects=True)

            assert response.status_code == 200
            assert User.query.filter_by(email='failure-address@test.com').one()
            assert 'could not send the confirmation email' in response.get_data(
                as_text=True
            )
            assert 'email was sent' not in response.get_data(as_text=True).lower()
            assert 'SMTP authentication failed (code 535).' in caplog.text
            assert 'internal server details' not in caplog.text
            assert 'internal server details' not in response.get_data(as_text=True)

    def test_organizer_registration(self, client, app):
        """Test valid organizer registration."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'New Organizer',
                'email': 'neworg@test.com',
                'phone': '4445556666',
                'organization_name': 'Community Garden Group',
                'password': 'password123',
                'confirm_password': 'password123',
                'role': 'Organizer',
            }, follow_redirects=True)
            assert response.status_code == 200

            user = User.query.filter_by(email='neworg@test.com').first()
            assert user is not None
            assert user.role == 'Organizer'
            assert user.check_password('password123')

            profile = OrganizerProfile.query.filter_by(user_id=user.id).first()
            assert profile is not None
            assert profile.organization_name == 'Community Garden Group'
            assert VolunteerProfile.query.filter_by(user_id=user.id).first() is None

    def test_organizer_route_does_not_need_volunteer_fields(self, client, app):
        response = client.post('/register/organizer', data={
            'name': 'Route Organizer',
            'email': 'route-organizer@test.com',
            'phone': '4445556666',
            'organization_name': 'Neighborhood Network',
            'password': 'password123',
            'confirm_password': 'password123',
        }, follow_redirects=True)

        assert response.status_code == 200
        with app.app_context():
            user = User.query.filter_by(email='route-organizer@test.com').one()
            profile = OrganizerProfile.query.filter_by(user_id=user.id).one()
            assert profile.organization_name == 'Neighborhood Network'
            assert VolunteerProfile.query.filter_by(user_id=user.id).first() is None

    def test_registration_forms_only_show_role_specific_fields(self, client):
        volunteer_page = client.get('/register/volunteer')
        organizer_page = client.get('/register/organizer')

        assert volunteer_page.status_code == 200
        assert b'action="/register/volunteer"' in volunteer_page.data
        for field in (b'name="skills"', b'name="experience"', b'name="availability"'):
            assert field in volunteer_page.data
            assert field not in organizer_page.data
        assert b'name="profile_photo"' in volunteer_page.data
        assert b'name="organization_name"' in organizer_page.data
        assert b'action="/register/organizer"' in organizer_page.data

    def test_volunteer_registration_can_upload_profile_photo(self, client, app):
        with app.app_context():
            image_data = BytesIO()
            Image.new('RGB', (12, 12), color='blue').save(image_data, format='PNG')
            image_data.seek(0)
            response = client.post('/register/volunteer', data={
                'name': 'Photo Volunteer',
                'email': 'photo-volunteer@test.com',
                'phone': '1112223333',
                'skills': 'First aid',
                'experience': 'Community events',
                'availability': 'Weekends',
                'profile_photo': (image_data, 'profile.png'),
                'password': 'password123',
                'confirm_password': 'password123',
            }, content_type='multipart/form-data', follow_redirects=True)

            assert response.status_code == 200
            user = User.query.filter_by(email='photo-volunteer@test.com').one()
            photo = VolunteerPhoto.query.filter_by(user_id=user.id).one()
            assert photo.photo_path.endswith('.jpg')
            assert Path(app.config['UPLOAD_FOLDER'], photo.photo_path).is_file()

    def test_duplicate_email_rejection(self, client, volunteer_user, app):
        """Test duplicate email is rejected."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'Duplicate',
                'email': 'volunteer@test.com',  # Already exists
                'phone': '1111111111',
                'password': 'password123',
                'confirm_password': 'password123',
                'role': 'Volunteer'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Email already registered' in response.data

    def test_short_password_rejection(self, client, app):
        """Test password shorter than 8 chars is rejected."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'Short Pass',
                'email': 'short@test.com',
                'phone': '1111111111',
                'password': 'pass',  # Too short
                'confirm_password': 'pass',
                'role': 'Volunteer'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'at least 8 characters' in response.data

    def test_password_mismatch_rejection(self, client, app):
        """Test password confirmation mismatch is rejected."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'Mismatch',
                'email': 'mismatch@test.com',
                'phone': '1111111111',
                'password': 'password123',
                'confirm_password': 'different123',
                'role': 'Volunteer'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Passwords do not match' in response.data

    def test_invalid_email_rejection(self, client, app):
        """Test invalid email format is rejected."""
        with app.app_context():
            response = client.post('/register', data={
                'name': 'Bad Email',
                'email': 'not-an-email',
                'phone': '1111111111',
                'password': 'password123',
                'confirm_password': 'password123',
                'role': 'Volunteer'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Invalid email' in response.data or b'email' in response.data.lower()


class TestLogin:
    """Test user login and logout."""

    def test_successful_login_volunteer(self, client, volunteer_user, app):
        """Test volunteer can login successfully."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Welcome back' in response.data or b'volunteer' in response.data.lower()

    def test_successful_login_organizer(self, client, organizer_user, app):
        """Test organizer can login successfully."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'organizer@test.com',
                'password': 'organizer123'
            }, follow_redirects=True)
            assert response.status_code == 200

    def test_successful_login_admin(self, client, admin_user, app):
        """Test admin can login successfully."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            assert response.status_code == 200

    def test_invalid_password_rejection(self, client, volunteer_user, app):
        """Test invalid password is rejected."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'wrongpassword'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Invalid email or password' in response.data

    def test_nonexistent_user_rejection(self, client, app):
        """Test login with nonexistent email is rejected."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'nonexistent@test.com',
                'password': 'password123'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'Invalid email or password' in response.data

    def test_inactive_user_rejection(self, client, inactive_user, app):
        """Test inactive user cannot login."""
        with app.app_context():
            response = client.post('/login', data={
                'email': 'inactive@test.com',
                'password': 'password123'
            }, follow_redirects=True)
            assert response.status_code == 200
            assert b'deactivated' in response.data.lower() or b'inactive' in response.data.lower()

    def test_logout(self, client, volunteer_user, app):
        """Test logout works."""
        with app.app_context():
            # Login first
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)

            # Then logout
            response = client.get('/logout', follow_redirects=True)
            assert response.status_code == 200


class TestPasswordHashing:
    """Test password hashing and verification."""

    def test_password_is_hashed(self, volunteer_user, app):
        """Test password is stored as hash, not plaintext."""
        with app.app_context():
            user = User.query.filter_by(email='volunteer@test.com').first()
            assert user.password_hash != 'volunteer123'
            assert len(user.password_hash) > 50  # Hashed password

    def test_password_verification(self, volunteer_user, app):
        """Test password verification works correctly."""
        with app.app_context():
            user = User.query.filter_by(email='volunteer@test.com').first()
            assert user.check_password('volunteer123') is True
            assert user.check_password('wrongpassword') is False


class TestRoleBasedAccess:
    """Test role-based dashboard access."""

    def test_admin_dashboard_access(self, client, admin_user, app):
        """Test admin can access admin dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'admin@test.com',
                'password': 'admin123'
            }, follow_redirects=True)
            response = client.get('/admin/dashboard')
            assert response.status_code == 200

    def test_organizer_dashboard_access(self, client, organizer_user, app):
        """Test organizer can access organizer dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'organizer@test.com',
                'password': 'organizer123'
            }, follow_redirects=True)
            response = client.get('/organizer/dashboard')
            assert response.status_code == 200

    def test_volunteer_dashboard_access(self, client, volunteer_user, app):
        """Test volunteer can access volunteer dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            response = client.get('/volunteer/dashboard')
            assert response.status_code == 200

    def test_volunteer_cannot_access_admin(self, client, volunteer_user, app):
        """Test volunteer cannot access admin dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            response = client.get('/admin/dashboard')
            assert response.status_code == 403

    def test_volunteer_cannot_access_organizer(self, client, volunteer_user, app):
        """Test volunteer cannot access organizer dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'volunteer@test.com',
                'password': 'volunteer123'
            }, follow_redirects=True)
            response = client.get('/organizer/dashboard')
            assert response.status_code == 403

    def test_organizer_cannot_access_admin(self, client, organizer_user, app):
        """Test organizer cannot access admin dashboard."""
        with app.app_context():
            client.post('/login', data={
                'email': 'organizer@test.com',
                'password': 'organizer123'
            }, follow_redirects=True)
            response = client.get('/admin/dashboard')
            assert response.status_code == 403

    def test_unauthenticated_cannot_access_dashboard(self, client, app):
        """Test unauthenticated user is redirected to login."""
        with app.app_context():
            response = client.get('/volunteer/dashboard', follow_redirects=True)
            assert response.status_code == 200
            assert b'login' in response.data.lower()