from datetime import datetime, timedelta

from app import (
    Application, Assignment, Event, EventInvitation, _token_digest, db,
)


def _as_user(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def _make_event(owner):
    event = Event(title='Park Clean-up', description='Restore the neighborhood park.', location='Riverside',
                  date=datetime.now() + timedelta(days=10), start_time=datetime.now() + timedelta(days=10),
                  end_time=datetime.now() + timedelta(days=10, hours=2), required_skills='cleanup, gardening',
                  volunteer_count=6, status='Active', organizer_id=owner.id)
    db.session.add(event)
    db.session.commit()
    return event


def test_public_event_directory_and_details_use_database(client, app, organizer_user):
    with app.app_context():
        event = _make_event(organizer_user)
        listing = client.get('/events')
        detail = client.get(f'/events/{event.id}')
        assert listing.status_code == detail.status_code == 200
        assert b'Park Clean-up' in listing.data and b'Riverside' in detail.data


def test_volunteer_opportunities_list_all_active_events_with_actual_statuses(
    client, app, organizer_user, volunteer_user,
):
    with app.app_context():
        names = ('Confirmed event', 'Pending event', 'Declined event', 'Applied event', 'Open event')
        events = [_make_event(organizer_user) for _ in names]
        for event, name in zip(events, names):
            event.title = name
        confirmed_event, pending_event, declined_event, applied_event, _ = events

        confirmed_assignment = Assignment(
            event_id=confirmed_event.id,
            volunteer_id=volunteer_user.id,
            role='Volunteer',
            confirmed=1,
        )
        pending_assignment = Assignment(
            event_id=pending_event.id,
            volunteer_id=volunteer_user.id,
            role='Volunteer',
            confirmed=0,
        )
        db.session.add_all([confirmed_assignment, pending_assignment])
        db.session.flush()
        db.session.add_all([
            EventInvitation(
                event_id=confirmed_event.id,
                volunteer_id=volunteer_user.id,
                assignment_id=confirmed_assignment.id,
                rank=1,
                token_hash=_token_digest('confirmed-opportunity-token'),
                status='Accepted',
            ),
            EventInvitation(
                event_id=pending_event.id,
                volunteer_id=volunteer_user.id,
                assignment_id=pending_assignment.id,
                rank=1,
                token_hash=_token_digest('pending-opportunity-token'),
                status='Sent',
            ),
            EventInvitation(
                event_id=declined_event.id,
                volunteer_id=volunteer_user.id,
                rank=1,
                token_hash=_token_digest('declined-opportunity-token'),
                status='Declined',
            ),
            Application(
                event_id=applied_event.id,
                volunteer_id=volunteer_user.id,
                status='Pending',
            ),
        ])
        expired_event = _make_event(organizer_user)
        expired_event.title = 'Past active event'
        expired_event.date = datetime.now() - timedelta(days=1)
        expired_event.start_time = expired_event.date
        expired_event.end_time = expired_event.date + timedelta(hours=2)
        cancelled_event = _make_event(organizer_user)
        cancelled_event.title = 'Cancelled event'
        cancelled_event.status = 'Cancelled'
        completed_event = _make_event(organizer_user)
        completed_event.title = 'Completed event'
        completed_event.status = 'Completed'
        db.session.commit()

        _as_user(client, volunteer_user)
        response = client.get('/events')

        assert response.status_code == 200
        for name in names:
            assert name.encode() in response.data
        assert b'5 active events' in response.data
        assert b'Confirmed' in response.data
        assert b'Invitation Pending' in response.data
        assert b'Declined' in response.data
        assert b'Not Selected' in response.data
        assert b'Apply' in response.data
        for name in ('Past active event', 'Cancelled event', 'Completed event'):
            assert name.encode() not in response.data


def test_volunteer_application_assignment_and_recommendation_pages_render(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _make_event(organizer_user)
        db.session.add(Application(event_id=event.id, volunteer_id=volunteer_user.id, status='Pending'))
        db.session.add(Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Volunteer', confirmed=0))
        db.session.commit()
        _as_user(client, volunteer_user)
        for path in ('/volunteer/applications', '/volunteer/assignments', '/volunteer/recommendations'):
            response = client.get(path)
            assert response.status_code == 200, path
            assert b'Park Clean-up' in response.data or path.endswith('recommendations')


def test_organizer_management_and_skill_recommendation_pages_render(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _make_event(organizer_user)
        db.session.add(Application(event_id=event.id, volunteer_id=volunteer_user.id, status='Pending'))
        db.session.commit()
        _as_user(client, organizer_user)
        for path in ('/organizer/events', f'/organizer/events/{event.id}/applications', f'/organizer/events/{event.id}/recommendations'):
            response = client.get(path)
            assert response.status_code == 200, path
            assert b'Park Clean-up' in response.data


def test_admin_event_monitor_reports_and_csv_export_render(client, app, admin_user, organizer_user):
    with app.app_context():
        _make_event(organizer_user)
        _as_user(client, admin_user)
        assert client.get('/admin/events').status_code == 200
        assert client.get('/admin/reports').status_code == 200
        csv_response = client.get('/admin/reports/export.csv?start=2020-01-01&end=2030-01-01')
        assert csv_response.status_code == 200
        assert b'Park Clean-up' in csv_response.data
        assert csv_response.mimetype == 'text/csv'
