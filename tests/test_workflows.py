from datetime import datetime, timedelta

from flask import g

from app import Application, Assignment, Event, db


def _login(client, user):
    g.pop('_login_user', None)
    password = 'organizer123' if user.role == 'Organizer' else 'volunteer123'
    response = client.post('/login', data={'email': user.email, 'password': password})
    assert response.status_code == 302


def _event(organizer, title='Community Clean-up', capacity=5):
    event = Event(
        title=title,
        description='Clean and restore the local park.',
        location='Riverside Park',
        date=datetime.now() + timedelta(days=7),
        start_time=datetime.now() + timedelta(days=7),
        end_time=datetime.now() + timedelta(days=7, hours=3),
        volunteer_count=capacity,
        status='Active',
        organizer_id=organizer.id,
    )
    db.session.add(event)
    db.session.commit()
    return event


def test_volunteer_can_apply_once_and_duplicate_is_rejected(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user)
        _login(client, volunteer_user)
        first = client.post(f'/events/{event.id}/apply', follow_redirects=True)
        assert first.status_code == 200
        assert b'Application sent' in first.data
        second = client.post(f'/events/{event.id}/apply', follow_redirects=True)
        assert b'already applied' in second.data
        assert Application.query.filter_by(event_id=event.id, volunteer_id=volunteer_user.id).count() == 1


def test_organizer_cannot_manually_select_an_applicant(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user)
        volunteer_client = app.test_client()
        _login(volunteer_client, volunteer_user)
        g.pop('_login_user', None)
        applied = volunteer_client.post(f'/events/{event.id}/apply', follow_redirects=True)
        assert applied.status_code == 200
        application = Application.query.filter_by(event_id=event.id, volunteer_id=volunteer_user.id).one()

        organizer_client = app.test_client()
        _login(organizer_client, organizer_user)
        g.pop('_login_user', None)
        reviewed = organizer_client.post(f'/organizer/applications/{application.id}/accept', follow_redirects=True)
        assert reviewed.status_code == 200
        assert b'Volunteer selection is automatic' in reviewed.data
        assert application.status == 'Pending'
        assert Assignment.query.filter_by(
            event_id=event.id, volunteer_id=volunteer_user.id
        ).count() == 0


def test_organizer_cannot_review_another_organizers_event(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user)
        application = Application(event_id=event.id, volunteer_id=volunteer_user.id, status='Pending')
        db.session.add(application)
        db.session.commit()
        other = type(organizer_user)(name='Other Organizer', email='other@test.com', role='Organizer')
        other.set_password('organizer123')
        db.session.add(other)
        db.session.commit()
        _login(client, other)
        response = client.post(f'/organizer/applications/{application.id}/accept')
        assert response.status_code == 403
        assert application.status == 'Pending'
