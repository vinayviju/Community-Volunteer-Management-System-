"""
Pytest configuration and fixtures for Community Volunteer Management System.
Uses SQLite for isolated testing - NEVER connects to the production MySQL database.
"""
import pytest
import os

# Force testing mode and SQLite database BEFORE importing app
os.environ['TESTING'] = 'true'
os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

# Import the real app and db AFTER setting env vars
from app import app as flask_app, db, User, VolunteerProfile, OrganizerProfile, Event

# Override app config for testing
flask_app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
flask_app.config['SECRET_KEY'] = 'test-secret-key'
flask_app.config['WTF_CSRF_ENABLED'] = False
flask_app.config['TESTING'] = True
flask_app.config['SMTP_HOST'] = None
flask_app.config['SMTP_SENDER'] = None


# ---- Fixtures ----
@pytest.fixture
def app(tmp_path):
    """Create a fresh application context with empty SQLite database."""
    flask_app.config.update({
        'UPLOAD_FOLDER': str(tmp_path / 'private_uploads'),
        'SMTP_HOST': None,
        'SMTP_PORT': 587,
        'SMTP_USERNAME': None,
        'SMTP_PASSWORD': None,
        'SMTP_SENDER': None,
        'PUBLIC_BASE_URL': None,
        'SMTP_USE_TLS': False,
        'MATCH_WEIGHTS': {
            'skill': 0.40,
            'experience': 0.25,
            'availability': 0.20,
            'verified_evidence': 0.15,
        },
    })
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.rollback()
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())
        db.session.commit()
        db.session.remove()

@pytest.fixture
def client(app):
    """Create a test client."""
    return app.test_client()


@pytest.fixture
def db_session(app):
    """Provide a database session."""
    yield db.session


@pytest.fixture
def admin_user(app):
    """Create an admin user."""
    with app.app_context():
        user = User(
            name='Test Admin',
            email='admin@test.com',
            role='Admin',
            is_active=1
        )
        user.set_password('admin123')
        db.session.add(user)
        db.session.commit()
        yield user
        db.session.remove()


@pytest.fixture
def volunteer_user(app):
    """Create a volunteer user with profile."""
    with app.app_context():
        user = User(
            name='Test Volunteer',
            email='volunteer@test.com',
            phone='1234567890',
            role='Volunteer',
            is_active=1
        )
        user.set_password('volunteer123')
        db.session.add(user)
        db.session.flush()
        profile = VolunteerProfile(user_id=user.id)
        db.session.add(profile)
        db.session.commit()
        yield user
        db.session.remove()


@pytest.fixture
def organizer_user(app):
    """Create an organizer user with profile."""
    with app.app_context():
        user = User(
            name='Test Organizer',
            email='organizer@test.com',
            phone='0987654321',
            role='Organizer',
            is_active=1
        )
        user.set_password('organizer123')
        db.session.add(user)
        db.session.flush()
        profile = OrganizerProfile(
            user_id=user.id,
            organization_name='Test Organization'
        )
        db.session.add(profile)
        db.session.commit()
        yield user
        db.session.remove()


@pytest.fixture
def inactive_user(app):
    """Create an inactive user."""
    with app.app_context():
        user = User(
            name='Inactive User',
            email='inactive@test.com',
            role='Volunteer',
            is_active=0
        )
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()
        yield user
        db.session.remove()


# Helper to log in a user
def login_user(client, email, password):
    return client.post('/login', data={
        'email': email,
        'password': password
    }, follow_redirects=True)