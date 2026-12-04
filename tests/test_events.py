from datetime import datetime, timedelta

import app as app_module
from app import Event, EventInvitation, VolunteerProfile, db


def test_organizer_can_create_event_and_see_it(client, app, organizer_user):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        with client.session_transaction() as session:
            session['_user_id'] = str(organizer_user.id)
            session['_fresh'] = True
        response = client.post('/organizer/events/create', data={
            'title': 'Community Garden Day',
            'description': 'Prepare planting beds with local neighbors.',
            'location': 'Riverside Community Garden',
            'date': event_date.strftime('%Y-%m-%dT%H:%M'),
            'start_time': event_date.strftime('%Y-%m-%dT%H:%M'),
            'end_time': (event_date + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M'),
            'required_skills': 'Gardening, teamwork',
            'volunteer_count': '8',
            'submit': 'Create Event',
        }, follow_redirects=True)
        assert response.status_code == 200
        assert b'created successfully' in response.data
        event = Event.query.filter_by(title='Community Garden Day').one()
        assert event.organizer_id == organizer_user.id
        assert event.volunteer_count == 8
        assert b'Community Garden Day' in response.data


def test_invalid_event_is_not_saved(client, app, organizer_user):
    with app.app_context():
        with client.session_transaction() as session:
            session['_user_id'] = str(organizer_user.id)
            session['_fresh'] = True
        response = client.post('/organizer/events/create', data={
            'title': '',
            'description': '',
            'location': '',
            'date': 'not-a-date',
            'start_time': 'not-a-date',
            'end_time': 'not-a-date',
            'volunteer_count': '0',
        })
        assert response.status_code == 200
        assert Event.query.count() == 0
        assert b'This field is required' in response.data or b'Not a valid datetime value' in response.data


def test_event_creation_automatically_invites_top_required_count(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.experience = 'gardening'
        profile.availability = event_date.strftime('%A')
        db.session.commit()
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)
        with client.session_transaction() as session:
            session['_user_id'] = str(organizer_user.id)
            session['_fresh'] = True

        response = client.post('/organizer/events/create', data={
            'title': 'Automatic Garden Event',
            'description': 'Prepare the community garden.',
            'location': 'Riverside Community Garden',
            'date': event_date.strftime('%Y-%m-%dT%H:%M'),
            'start_time': event_date.strftime('%Y-%m-%dT%H:%M'),
            'end_time': (event_date + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M'),
            'required_skills': 'gardening',
            'volunteer_count': '1',
            'submit': 'Create Event',
        }, follow_redirects=True)

        event = Event.query.filter_by(title='Automatic Garden Event').one()
        invitations = EventInvitation.query.filter_by(event_id=event.id).all()
        assert response.status_code == 200
        assert b'created successfully' in response.data
        assert len(invitations) == 1
        assert invitations[0].volunteer_id == volunteer_user.id
        assert invitations[0].status == 'Sent'


def test_activating_an_event_automatically_creates_and_dispatches_invitations(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        event = Event(
            title='Reactivated Garden Event',
            description='Prepare the community garden.',
            location='Riverside Community Garden',
            date=event_date,
            start_time=event_date,
            end_time=event_date + timedelta(hours=2),
            required_skills='gardening',
            volunteer_count=1,
            status='Cancelled',
            organizer_id=organizer_user.id,
        )
        db.session.add(event)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event_date.strftime('%A')
        db.session.commit()
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)
        with client.session_transaction() as session:
            session['_user_id'] = str(organizer_user.id)
            session['_fresh'] = True

        response = client.post(
            f'/organizer/events/{event.id}/status',
            data={'status': 'Active'},
            follow_redirects=True,
        )

        invitations = EventInvitation.query.filter_by(event_id=event.id).all()
        assert response.status_code == 200
        assert db.session.get(Event, event.id).status == 'Active'
        assert len(invitations) == 1
        assert invitations[0].status == 'Sent'
