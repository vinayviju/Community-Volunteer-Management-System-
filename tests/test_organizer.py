from datetime import datetime, timedelta
import re

import app as app_module
from app import Event, EventInvitation, EventTask, User, VolunteerProfile, db


def _login(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def _event_form(event_date, **overrides):
    data = {
        'title': 'Community Garden Day',
        'description': 'Prepare planting beds with local neighbors.',
        'location': 'Riverside Community Garden',
        'date': event_date.strftime('%Y-%m-%dT%H:%M'),
        'start_time': event_date.strftime('%Y-%m-%dT%H:%M'),
        'end_time': (event_date + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M'),
        'required_skills': 'Gardening, teamwork',
        'volunteer_count': '4',
    }
    data.update(overrides)
    return data


def test_organizer_can_create_event_with_tasks(client, app, organizer_user):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        _login(client, organizer_user)
        response = client.post('/organizer/events/create', data=_event_form(
            event_date, tasks='Prepare beds | gardening | 2\nWelcome table | communication | 2',
        ), follow_redirects=True)
        assert response.status_code == 200
        assert b'created successfully' in response.data
        event = Event.query.filter_by(title='Community Garden Day').one()
        assert event.organizer_id == organizer_user.id
        assert event.volunteer_count == 4
        tasks = EventTask.query.filter_by(event_id=event.id).order_by(EventTask.id).all()
        assert [(task.name, task.required_skill, task.positions) for task in tasks] == [
            ('Prepare beds', 'gardening', 2),
            ('Welcome table', 'communication', 2),
        ]


def test_organizer_events_page_shows_and_submits_invitation_action(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        event = Event(
            title='Community Food Distribution Drive',
            description='Pack and distribute food to local families.',
            location='Community Center',
            date=event_date,
            start_time=event_date,
            end_time=event_date + timedelta(hours=2),
            required_skills='food distribution',
            volunteer_count=1,
            status='Active',
            organizer_id=organizer_user.id,
        )
        db.session.add(event)
        db.session.flush()

        profile = VolunteerProfile.query.filter_by(
            user_id=volunteer_user.id
        ).one()
        profile.skills = 'food distribution'
        profile.availability = event_date.strftime('%A')

        backup = User(
            name='Backup Volunteer',
            email='backup@test.com',
            role='Volunteer',
            is_active=1,
        )
        backup.set_password('backup123')
        db.session.add(backup)
        db.session.flush()
        db.session.add(VolunteerProfile(
            user_id=backup.id,
            skills='food distribution',
            availability=event_date.strftime('%A'),
        ))
        db.session.commit()

        monkeypatch.setattr(
            app_module, '_send_invitation', lambda invitation, token: True
        )
        monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
        _login(client, organizer_user)

        page = client.get('/organizer/events')
        action_url = f'/organizer/events/{event.id}/invitations/send'
        assert page.status_code == 200
        assert b'Finalize / Send Invitations' in page.data
        assert action_url.encode() in page.data
        assert b'onsubmit="return confirm(' in page.data
        assert b'name="csrf_token"' in page.data
        csrf_match = re.search(
            rb'name="csrf_token" value="([^"]+)"', page.data
        )
        assert csrf_match is not None

        rejected = client.post(action_url, data={})
        assert rejected.status_code == 400
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 0

        response = client.post(
            action_url,
            data={'csrf_token': csrf_match.group(1).decode()},
            follow_redirects=True,
        )

        invitations = EventInvitation.query.filter_by(
            event_id=event.id
        ).order_by(EventInvitation.rank).all()
        assert response.status_code == 200
        assert b'2 new invitation record(s) created' in response.data
        assert b'1 top-ranked email invitation(s) sent automatically' in response.data
        assert b'Ranked backups queued' in response.data
        assert b'Queued' in response.data
        assert len(invitations) == 2
        assert invitations[0].status == 'Sent'
        assert invitations[0].delivery_status == 'Sent'
        assert invitations[1].status == 'Queued'


def test_event_creation_rejects_bad_date_time_and_capacity(client, app, organizer_user):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        _login(client, organizer_user)
        response = client.post('/organizer/events/create', data=_event_form(
            event_date, end_time=(event_date - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
        ))
        assert response.status_code == 200
        assert b'Event end must be later' in response.data
        response = client.post('/organizer/events/create', data=_event_form(event_date, volunteer_count='0'))
        assert response.status_code == 200
        assert Event.query.count() == 0


def test_event_creation_rejects_invalid_and_past_dates(client, app, organizer_user):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        _login(client, organizer_user)
        invalid = client.post('/organizer/events/create', data=_event_form(event_date, date='not-a-date'))
        assert invalid.status_code == 200
        assert Event.query.count() == 0
        past_date = datetime.now() - timedelta(days=2)
        past = client.post('/organizer/events/create', data=_event_form(past_date))
        assert past.status_code == 200
        assert b'event date must be in the future' in past.data.lower()
        assert Event.query.count() == 0


def test_event_update_and_access_control(client, app, organizer_user):
    with app.app_context():
        event_date = datetime.now() + timedelta(days=14)
        event = Event(
            title='Original title', description='Description', location='Park',
            date=event_date, start_time=event_date,
            end_time=event_date + timedelta(hours=2), volunteer_count=2,
            status='Active', organizer_id=organizer_user.id,
        )
        db.session.add(event)
        db.session.commit()
        _login(client, organizer_user)
        updated = client.post(f'/organizer/events/{event.id}/edit', data=_event_form(
            event_date, title='Updated title', tasks='Setup | logistics | 2',
        ), follow_redirects=True)
        assert updated.status_code == 200
        assert db.session.get(Event, event.id).title == 'Updated title'
        assignments = client.get(f'/organizer/events/{event.id}/assignments')
        assert assignments.status_code == 302
        assert client.get(assignments.headers['Location']).status_code == 200
