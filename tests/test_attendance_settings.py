from datetime import datetime, timedelta

from app import Attendance, Assignment, Event, PlatformSettings, db


def _login(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def test_admin_settings_are_saved_in_sqlite(client, app, admin_user):
    with app.app_context():
        _login(client, admin_user)
        page = client.get('/admin/settings')
        assert page.status_code == 200
        response = client.post('/admin/settings', data={
            'platform_name': 'CVMS Community',
            'support_email': 'help@example.org',
            'contact_phone': '555-0100',
            'about_text': 'Connecting volunteers with local organizers.',
            'submit': 'Save settings',
        }, follow_redirects=True)
        assert response.status_code == 200
        settings = db.session.get(PlatformSettings, 1)
        assert settings.platform_name == 'CVMS Community'
        assert settings.support_email == 'help@example.org'


def test_organizer_can_record_attendance_and_volunteer_can_view_it(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = Event(title='Past Community Day', description='Community event', location='Park',
                      date=datetime.now() - timedelta(days=2), start_time=datetime.now() - timedelta(days=2),
                      end_time=datetime.now() - timedelta(days=2) + timedelta(hours=2), volunteer_count=2,
                      status='Completed', organizer_id=organizer_user.id)
        db.session.add(event)
        db.session.flush()
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Helper', confirmed=1)
        db.session.add(assignment)
        db.session.commit()
        _login(client, organizer_user)
        page = client.get(f'/organizer/events/{event.id}/attendance')
        assert page.status_code == 200
        marked = client.post(f'/organizer/attendance/{assignment.id}/Present', follow_redirects=True)
        assert marked.status_code == 200
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        assert record.status == 'Present'
        with client.session_transaction() as session:
            session['_user_id'] = str(volunteer_user.id)
            session['_fresh'] = True
        from flask import g
        g.pop('_login_user', None)
        history = client.get('/volunteer/attendance')
        assert history.status_code == 200
        assert b'Past Community Day' in history.data
        assert b'Present' in history.data
