from datetime import datetime, timedelta
from io import BytesIO
import re
import smtplib
from types import SimpleNamespace
from unittest.mock import Mock

from flask import g
from PIL import Image
import pytest
from sqlalchemy.engine import make_url

import app as app_module
from app import (
    Application, Assignment, Attendance, AttendanceAudit, Event, EventInvitation, EventQrToken,
    EventTask, PhotoVerification, User, VolunteerPhoto, VolunteerProfile,
    _expire_invitations, _send_invitation, _start_event_invitation_process,
    _token_digest, _volunteer_rankings, db,
)
from smart_matching import greedy_task_assignment, score_volunteer


def _login(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def _event(organizer, capacity=2):
    start = datetime.now() + timedelta(days=14)
    event = Event(
        title='Community Garden Day',
        description='Plant and maintain the community garden.',
        location='Riverside Garden',
        date=start,
        start_time=start,
        end_time=start + timedelta(hours=3),
        gps_latitude=0,
        gps_longitude=0,
        attendance_radius_m=200,
        required_skills='gardening, first aid',
        volunteer_count=capacity,
        status='Active',
        organizer_id=organizer.id,
    )
    db.session.add(event)
    db.session.commit()
    return event


def test_weighted_ranking_and_availability():
    event = SimpleNamespace(date=datetime(2027, 5, 1), required_skills='first aid, gardening')
    profile = SimpleNamespace(
        skills='First Aid, gardening',
        experience='Trained first aid volunteer',
        availability='Saturday',
    )
    result = score_volunteer(profile, event, attendance_total=4, attendance_present=3)
    assert result['available'] is True
    assert result['components'] == {
        'skill': 100.0,
        'experience': 100.0,
        'availability': 100.0,
        'verified_evidence': 75.0,
    }
    assert result['weights'] == {
        'skill': 0.40,
        'experience': 0.25,
        'availability': 0.20,
        'verified_evidence': 0.15,
    }
    assert result['score'] == 96.25
    unavailable = score_volunteer(
        SimpleNamespace(skills='first aid', experience='', availability='Tuesday'),
        event,
    )
    assert unavailable['available'] is False
    assert unavailable['components']['verified_evidence'] == 0.0
    assert 0 <= unavailable['score'] <= 100


def test_mysql_database_identity_ignores_driver_default_charset_only():
    configured = make_url('mysql+pymysql://user:pass@db.test/community')
    engine = make_url(
        'mysql+pymysql://user:pass@db.test/community?charset=utf8mb4'
    )
    different_database = make_url(
        'mysql+pymysql://user:pass@db.test/other?charset=utf8mb4'
    )

    assert app_module._database_urls_match(configured, engine)
    assert not app_module._database_urls_match(configured, different_database)


def test_rankings_order_by_exact_score_and_use_organizer_verified_attendance(app, organizer_user):
    with app.app_context():
        event = _event(organizer_user)
        day = event.date.strftime('%A')
        high = User(name='High Evidence', email='high-evidence@test.com', role='Volunteer', is_active=1)
        low = User(name='Low Evidence', email='low-evidence@test.com', role='Volunteer', is_active=1)
        high.set_password('volunteer123')
        low.set_password('volunteer123')
        db.session.add_all([high, low])
        db.session.flush()
        db.session.add_all([
            VolunteerProfile(
                user_id=high.id, skills='gardening, first aid',
                experience='gardening, first aid', availability=day,
            ),
            VolunteerProfile(
                user_id=low.id, skills='gardening, first aid',
                experience='gardening, first aid', availability=day,
            ),
        ])
        previous = Event(
            title='Completed community event', description='Previous attendance',
            location='Park', date=datetime.now() - timedelta(days=30),
            start_time=datetime.now() - timedelta(days=30),
            end_time=datetime.now() - timedelta(days=30) + timedelta(hours=2),
            volunteer_count=2, status='Completed', organizer_id=organizer_user.id,
        )
        db.session.add(previous)
        db.session.flush()
        high_assignment = Assignment(
            event_id=previous.id, volunteer_id=high.id, role='Gardening', confirmed=1,
        )
        low_assignment = Assignment(
            event_id=previous.id, volunteer_id=low.id, role='Gardening', confirmed=1,
        )
        db.session.add_all([high_assignment, low_assignment])
        db.session.flush()
        db.session.add_all([
            Attendance(assignment_id=high_assignment.id, status='Present', recorded_by=organizer_user.id),
            Attendance(assignment_id=low_assignment.id, status='Absent', recorded_by=organizer_user.id),
        ])
        db.session.commit()

        rankings = _volunteer_rankings(event)
        by_id = {candidate['user'].id: candidate for candidate in rankings}
        assert by_id[high.id]['score']['score'] == 100.0
        assert by_id[low.id]['score']['score'] == 85.0
        assert rankings.index(by_id[high.id]) < rankings.index(by_id[low.id])


def test_ranking_ties_use_skill_match_then_earlier_application(app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user, capacity=2)
        day = event.date.strftime('%A')
        volunteer_profile = VolunteerProfile.query.filter_by(
            user_id=volunteer_user.id
        ).one()
        volunteer_profile.skills = 'gardening'
        volunteer_profile.experience = 'gardening'
        volunteer_profile.availability = day
        earlier = User(name='Earlier Applicant', email='earlier@test.com', role='Volunteer', is_active=1)
        higher_skill = User(name='Higher Skill', email='higher-skill@test.com', role='Volunteer', is_active=1)
        for user in (earlier, higher_skill):
            user.set_password('volunteer123')
            db.session.add(user)
        db.session.flush()
        db.session.add_all([
            VolunteerProfile(
                user_id=earlier.id, skills='gardening',
                experience='gardening', availability=day,
            ),
            VolunteerProfile(
                user_id=higher_skill.id, skills='gardening, first aid',
                experience='gardening', availability=day,
            ),
            Application(
                event_id=event.id, volunteer_id=volunteer_user.id,
                status='Pending', applied_at=datetime.now() - timedelta(hours=2),
            ),
            Application(
                event_id=event.id, volunteer_id=earlier.id,
                status='Pending', applied_at=datetime.now() - timedelta(hours=1),
            ),
        ])
        db.session.commit()

        rankings = _volunteer_rankings(event)
        eligible = [candidate for candidate in rankings if candidate['eligible']]
        assert [candidate['user'].id for candidate in eligible] == [
            higher_skill.id, volunteer_user.id, earlier.id,
        ], [
            (
                candidate['user'].id,
                candidate['score']['score'],
                candidate['application_time'],
            ) for candidate in eligible
        ]


def test_automatic_invitation_selects_top_n_and_stores_score_breakdown(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=2)
        day = event.date.strftime('%A')
        volunteer_profile = VolunteerProfile.query.filter_by(
            user_id=volunteer_user.id
        ).one()
        volunteer_profile.skills = 'gardening, first aid'
        volunteer_profile.experience = 'gardening, first aid'
        volunteer_profile.availability = day
        middle = User(name='Middle Candidate', email='middle@test.com', role='Volunteer', is_active=1)
        backup = User(name='Backup Candidate', email='backup@test.com', role='Volunteer', is_active=1)
        for user in (middle, backup):
            user.set_password('volunteer123')
            db.session.add(user)
        db.session.flush()
        db.session.add_all([
            VolunteerProfile(
                user_id=middle.id, skills='gardening',
                experience='gardening', availability=day,
            ),
            VolunteerProfile(
                user_id=backup.id, skills='gardening',
                experience='', availability=day,
            ),
        ])
        db.session.commit()
        emailed_volunteers = []
        monkeypatch.setattr(
            app_module, '_send_invitation',
            lambda invitation, token: emailed_volunteers.append(invitation.volunteer_id) or True,
        )

        sent, failed = _start_event_invitation_process(event)

        invitations = EventInvitation.query.filter_by(event_id=event.id).order_by(
            EventInvitation.rank
        ).all()
        assert (sent, failed) == (2, 0)
        assert [invitation.status for invitation in invitations] == ['Sent', 'Sent', 'Queued'], [
            (candidate['user'].name, candidate['eligible'], candidate['score']['score'])
            for candidate in _volunteer_rankings(event)
        ]
        assert invitations[0].volunteer_id == volunteer_user.id
        assert invitations[0].match_score == 85.0
        assert '"skill": 100.0' in invitations[0].score_breakdown
        assert '"verified_evidence": 0.0' in invitations[0].score_breakdown
        assert emailed_volunteers == [volunteer_user.id, middle.id]
        assert Assignment.query.filter_by(event_id=event.id, confirmed=0).count() == 2
        assert Assignment.query.filter_by(event_id=event.id, volunteer_id=backup.id).count() == 0

        sent_again, failed_again = _start_event_invitation_process(event)
        assert (sent_again, failed_again) == (0, 0)
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 3
        assert EventInvitation.query.filter_by(event_id=event.id, status='Sent').count() == 2
        assert emailed_volunteers == [volunteer_user.id, middle.id]


def test_ten_eligible_volunteers_all_dispatch_and_one_smtp_failure_retries(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=10)
        day = event.date.strftime('%A')
        volunteer_profile = VolunteerProfile.query.filter_by(
            user_id=volunteer_user.id
        ).one()
        volunteer_profile.skills = 'gardening, first aid'
        volunteer_profile.experience = 'gardening'
        volunteer_profile.availability = day

        volunteers = [volunteer_user]
        for index in range(9):
            user = User(
                name=f'Eligible Volunteer {index + 2}',
                email=f'eligible{index + 2}@test.com',
                role='Volunteer',
                is_active=1,
            )
            user.set_password('volunteer123')
            db.session.add(user)
            db.session.flush()
            db.session.add(VolunteerProfile(
                user_id=user.id,
                skills='gardening, first aid',
                experience='gardening',
                availability=day,
            ))
            volunteers.append(user)
        db.session.commit()

        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_PORT': 587,
            'SMTP_SENDER': 'volunteers@example.com',
            'SMTP_USERNAME': None,
            'SMTP_PASSWORD': None,
            'SMTP_USE_TLS': False,
            'PUBLIC_BASE_URL': 'https://volunteers.example.test',
        })
        expected_recipients = {user.email for user in volunteers}
        attempts = []
        accepted_recipients = []

        def submit_message(message):
            assert EventInvitation.query.filter_by(event_id=event.id).count() == 10
            recipient = message['To']
            attempts.append(recipient)
            if len(attempts) == 1:
                raise smtplib.SMTPRecipientsRefused({
                    recipient: (550, b'Recipient not accepted'),
                })
            accepted_recipients.append(recipient)
            return {}

        smtp = Mock()
        smtp.send_message.side_effect = submit_message
        smtp_context = Mock()
        smtp_context.__enter__ = Mock(return_value=smtp)
        smtp_context.__exit__ = Mock(return_value=False)
        monkeypatch.setattr(
            app_module.smtplib, 'SMTP', Mock(return_value=smtp_context)
        )

        sent, failed = _start_event_invitation_process(event)

        invitations = EventInvitation.query.filter_by(event_id=event.id).all()
        assert len(invitations) == 10
        assert len({invitation.volunteer_id for invitation in invitations}) == 10
        assert (sent, failed) == (9, 1)
        assert len(attempts) == 10
        assert set(attempts) == expected_recipients
        assert sum(invitation.status == 'Sent' for invitation in invitations) == 9
        failed_invitation = next(
            invitation for invitation in invitations
            if invitation.status == 'DeliveryFailed'
        )
        assert failed_invitation.delivery_status == 'Retry pending'
        assert failed_invitation.sent_at is None
        assert failed_invitation.expires_at is None
        assert Assignment.query.filter_by(event_id=event.id).count() == 10
        assert EventInvitation.query.filter_by(
            event_id=event.id, volunteer_id=volunteer_user.id
        ).count() == 1

        assert _start_event_invitation_process(event) == (0, 0)
        assert len(attempts) == 10
        failed_invitation.next_attempt_at = datetime.now() - timedelta(seconds=1)
        db.session.commit()
        retry_sent, retry_failed = app_module._retry_failed_invitation_emails(
            now=datetime.now()
        )

        invitations = EventInvitation.query.filter_by(event_id=event.id).all()
        assert (retry_sent, retry_failed) == (1, 0)
        assert len(invitations) == 10
        assert all(invitation.status == 'Sent' for invitation in invitations)
        assert all(invitation.delivery_status == 'Sent' for invitation in invitations)
        assert failed_invitation.delivery_attempts == 2
        assert failed_invitation.expires_at == (
            failed_invitation.sent_at + timedelta(hours=8)
        )
        assert len(accepted_recipients) == 10
        assert set(accepted_recipients) == expected_recipients
        assert all(accepted_recipients.count(address) == 1 for address in expected_recipients)
        assert Assignment.query.filter_by(event_id=event.id).count() == 10


@pytest.mark.parametrize('capacity', [5, 10, 30, 50])
def test_initial_invitation_batch_matches_event_capacity(
    app, organizer_user, volunteer_user, monkeypatch, capacity,
):
    with app.app_context():
        event = _event(organizer_user, capacity=capacity)
        weekday = event.date.strftime('%A')
        VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one().availability = weekday
        volunteers = [volunteer_user]
        for index in range(capacity - 1):
            user = User(
                name=f'Ranked Volunteer {index + 2}',
                email=f'ranked{index + 2}@test.com',
                role='Volunteer',
                is_active=1,
            )
            user.set_password('volunteer123')
            db.session.add(user)
            db.session.flush()
            db.session.add(VolunteerProfile(
                user_id=user.id,
                skills='gardening',
                experience='gardening',
                availability=weekday,
            ))
            volunteers.append(user)
        db.session.commit()
        ranking = _volunteer_rankings(event)
        sent_volunteer_ids = []
        monkeypatch.setattr(
            app_module,
            '_send_invitation',
            lambda invitation, token: sent_volunteer_ids.append(
                invitation.volunteer_id
            ) or True,
        )

        sent, failed = _start_event_invitation_process(event)

        invitations = EventInvitation.query.filter_by(
            event_id=event.id
        ).order_by(EventInvitation.rank).all()
        assert (sent, failed) == (capacity, 0)
        assert len(invitations) == capacity
        assert [invitation.rank for invitation in invitations] == list(
            range(1, capacity + 1)
        )
        assert [invitation.volunteer_id for invitation in invitations] == [
            candidate['user'].id for candidate in ranking[:capacity]
        ]
        assert sent_volunteer_ids == [
            candidate['user'].id for candidate in ranking[:capacity]
        ]
        assert Assignment.query.filter_by(
            event_id=event.id, confirmed=0
        ).count() == capacity


def test_unallocated_task_positions_are_assignable_as_general_volunteer_slots(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=2)
        event.required_skills = 'gardening'
        day = event.date.strftime('%A')
        profile = VolunteerProfile.query.filter_by(
            user_id=volunteer_user.id
        ).one()
        profile.skills = 'gardening'
        profile.availability = day
        profile.experience = 'gardening'
        second = User(
            name='General Volunteer',
            email='general@test.com',
            role='Volunteer',
            is_active=1,
        )
        second.set_password('volunteer123')
        db.session.add(second)
        db.session.flush()
        db.session.add(VolunteerProfile(
            user_id=second.id,
            skills='community outreach',
            availability=day,
        ))
        db.session.add(EventTask(
            event_id=event.id,
            name='Garden setup',
            required_skill='gardening',
            positions=1,
        ))
        db.session.commit()
        delivered = []
        monkeypatch.setattr(
            app_module,
            '_send_invitation',
            lambda invitation, token: delivered.append(invitation.task_name) or True,
        )

        sent, failed = _start_event_invitation_process(event)

        assert (sent, failed) == (2, 0)
        assert sorted(delivered) == ['Garden setup', 'General volunteer']
        assert EventInvitation.query.filter_by(event_id=event.id, status='Sent').count() == 2
        assert Assignment.query.filter_by(event_id=event.id, confirmed=0).count() == 2


def test_organizer_dashboard_shows_invitation_and_headcount_metrics(
    client, app, organizer_user, volunteer_user,
):
    with app.app_context():
        event = _event(organizer_user, capacity=5)
        now = datetime.now()
        users = [volunteer_user]
        for index in range(3):
            user = User(
                name=f'Dashboard Volunteer {index + 2}',
                email=f'dashboard{index + 2}@test.com',
                role='Volunteer',
                is_active=1,
            )
            user.set_password('volunteer123')
            db.session.add(user)
            db.session.flush()
            db.session.add(VolunteerProfile(user_id=user.id))
            users.append(user)
        db.session.flush()
        confirmed_assignment = Assignment(
            event_id=event.id,
            volunteer_id=users[0].id,
            role='General volunteer',
            confirmed=1,
        )
        db.session.add(confirmed_assignment)
        db.session.flush()
        db.session.add_all([
            EventInvitation(
                event_id=event.id, volunteer_id=users[0].id,
                assignment_id=confirmed_assignment.id, rank=1,
                token_hash=_token_digest('dashboard-accepted-token'),
                status='Accepted', delivery_status='Sent',
                sent_at=now - timedelta(hours=2),
                expires_at=now + timedelta(hours=6),
                responded_at=now - timedelta(hours=1),
            ),
            EventInvitation(
                event_id=event.id, volunteer_id=users[1].id,
                rank=2, token_hash=_token_digest('dashboard-pending-token'),
                status='Sent', delivery_status='Sent',
                sent_at=now - timedelta(minutes=10),
                expires_at=now + timedelta(hours=7, minutes=50),
            ),
            EventInvitation(
                event_id=event.id, volunteer_id=users[2].id,
                rank=3, token_hash=_token_digest('dashboard-failed-token'),
                status='DeliveryFailed', delivery_status='Retry pending',
                next_attempt_at=now + timedelta(minutes=1),
            ),
            EventInvitation(
                event_id=event.id, volunteer_id=users[3].id,
                rank=4, token_hash=_token_digest('dashboard-backup-token'),
                status='Queued', delivery_status='Not sent',
            ),
        ])
        db.session.commit()
        _login(client, organizer_user)

        response = client.get('/organizer/dashboard')

        assert response.status_code == 200
        assert b'Required volunteers' in response.data
        assert b'Invitations sent' in response.data
        assert b'Delivery failures' in response.data
        assert b'Pending responses' in response.data
        assert b'Confirmed volunteers' in response.data
        assert b'Remaining vacancies' in response.data
        assert b'Backup queue' in response.data
        html = re.sub(r'\s+', ' ', response.data.decode())
        assert re.search(
            r'<td>5</td> <td>2</td> <td>1</td> <td>1</td> '
            r'<td>1</td> <td>4</td> <td>1</td>',
            html,
        )


def test_accepting_final_position_notifies_once_and_marks_event_filled(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        assignment = Assignment(
            event_id=event.id, volunteer_id=volunteer_user.id,
            role='Garden helper', confirmed=0,
        )
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id,
            assignment_id=assignment.id, task_name='Garden helper', rank=1,
            token_hash=_token_digest('filled-token'), status='Sent',
            sent_at=datetime.now(), expires_at=datetime.now() + timedelta(hours=8),
        )
        db.session.add(invitation)
        db.session.commit()
        notices = []
        monkeypatch.setattr(
            app_module, '_send_organizer_notice',
            lambda event, notice_type: notices.append(notice_type) or True,
        )

        accepted = client.post('/invitations/filled-token', data={'response': 'accept'})

        assert accepted.status_code == 200
        assert b'Your response has been recorded' in accepted.data
        assert b'do not need an account or login' in accepted.data
        assert db.session.get(Event, event.id).volunteers_filled_at is not None
        assert db.session.get(Event, event.id).filled_notification_sent_at is not None
        assert notices == ['filled']
        assert client.post('/invitations/filled-token', data={'response': 'accept'}).status_code == 410


def test_decline_without_backups_notifies_organizer_once(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        assignment = Assignment(
            event_id=event.id, volunteer_id=volunteer_user.id,
            role='Garden helper', confirmed=0,
        )
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id,
            assignment_id=assignment.id, task_name='Garden helper', rank=1,
            token_hash=_token_digest('last-invite-token'), status='Sent',
            sent_at=datetime.now(), expires_at=datetime.now() + timedelta(hours=8),
        )
        db.session.add(invitation)
        db.session.commit()
        notices = []
        monkeypatch.setattr(
            app_module, '_send_organizer_notice',
            lambda event, notice_type: notices.append(notice_type) or True,
        )

        response = client.post(
            '/invitations/last-invite-token', data={'response': 'decline'}
        )

        assert response.status_code == 200
        assert db.session.get(EventInvitation, invitation.id).status == 'Declined'
        assert db.session.get(Event, event.id).backup_notification_sent_at is not None
        assert notices == ['backups']
        assert _expire_invitations() == (0, 0)
        assert notices == ['backups']


def test_greedy_task_assignment_uses_unique_volunteers_and_skill_match():
    task = SimpleNamespace(name='First aid', required_skill='first aid', positions=2)
    candidates = [
        {'user': SimpleNamespace(id=1, name='A Volunteer'), 'profile': SimpleNamespace(skills='first aid'), 'score': {'score': 95, 'available': True}},
        {'user': SimpleNamespace(id=2, name='B Volunteer'), 'profile': SimpleNamespace(skills='gardening'), 'score': {'score': 90, 'available': True}},
        {'user': SimpleNamespace(id=3, name='C Volunteer'), 'profile': SimpleNamespace(skills='first aid'), 'score': {'score': 80, 'available': True}},
    ]
    result = greedy_task_assignment(candidates, [task])
    assert [slot['candidate']['user'].id if slot['candidate'] else None for slot in result] == [1, 3]


def test_automatic_selection_excludes_schedule_conflicts_and_unavailable_volunteers(
    client, app, organizer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=2)
        task = EventTask(event_id=event.id, name='Garden setup', required_skill='gardening', positions=2)
        conflict_user = User(name='Busy Volunteer', email='busy@test.com', role='Volunteer', is_active=1)
        open_user = User(name='Available Volunteer', email='open@test.com', role='Volunteer', is_active=1)
        unavailable_user = User(name='Unavailable Volunteer', email='unavailable@test.com', role='Volunteer', is_active=1)
        for user in (conflict_user, open_user, unavailable_user):
            user.set_password('volunteer123')
            db.session.add(user)
        db.session.flush()
        weekday = event.date.strftime('%A')
        db.session.add_all([
            VolunteerProfile(user_id=conflict_user.id, skills='gardening', availability=weekday),
            VolunteerProfile(user_id=open_user.id, skills='gardening', availability=weekday),
            VolunteerProfile(user_id=unavailable_user.id, skills='gardening', availability='Tuesday' if weekday != 'Tuesday' else 'Monday'),
            task,
        ])
        overlapping_event = Event(
            title='Overlapping event', description='Conflict test', location='Park',
            date=event.date, start_time=event.start_time,
            end_time=event.end_time, volunteer_count=1, status='Active',
            organizer_id=organizer_user.id,
        )
        db.session.add(overlapping_event)
        db.session.flush()
        db.session.add(Assignment(
            event_id=overlapping_event.id, volunteer_id=conflict_user.id,
            role='Other task', confirmed=1,
        ))
        db.session.commit()
        _login(client, organizer_user)
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)
        response = client.post(f'/organizer/events/{event.id}/assignments/prepare')
        assert response.status_code == 302
        invitations = EventInvitation.query.filter_by(event_id=event.id).all()
        assert [invitation.volunteer_id for invitation in invitations] == [open_user.id]
        assert invitations[0].status == 'Sent'
        review = client.get(f'/organizer/events/{event.id}/assignments')
        assert review.status_code == 302
        status = client.get(f'/organizer/events/{event.id}/invitations')
        assert status.status_code == 200
        assert b'Available Volunteer' in status.data


def test_event_qr_download_is_png_and_uses_event_token(client, app, organizer_user):
    with app.app_context():
        event = _event(organizer_user)
        app.config['PUBLIC_BASE_URL'] = 'https://volunteers.example.test'
        _login(client, organizer_user)
        response = client.get(f'/organizer/events/{event.id}/qr')
        assert response.status_code == 200
        assert response.mimetype == 'image/png'
        assert response.data.startswith(b'\x89PNG\r\n\x1a\n')
        response.close()
        first_token = EventQrToken.query.filter_by(event_id=event.id).one()
        second_response = client.get(f'/organizer/events/{event.id}/qr')
        assert second_response.status_code == 200
        assert EventQrToken.query.filter_by(event_id=event.id).count() == 2
        assert first_token.revoked_at is not None


def test_invitation_decline_promotes_next_ranked_backup(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        backup = User(name='Backup Volunteer', email='backup@test.com', role='Volunteer', is_active=1)
        backup.set_password('backup123')
        db.session.add(backup)
        db.session.flush()
        from app import VolunteerProfile
        db.session.add(VolunteerProfile(user_id=backup.id, skills='gardening', availability=event.date.strftime('%A')))
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Gardening', confirmed=0)
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id,
            assignment_id=assignment.id, task_name='Gardening', rank=1,
            token_hash=_token_digest('decline-token'), status='Sent',
            expires_at=datetime.now() + timedelta(hours=3),
        )
        queued = EventInvitation(
            event_id=event.id, volunteer_id=backup.id,
            task_name='Gardening', rank=2,
            token_hash=_token_digest('queued-token'), status='Queued',
        )
        db.session.add_all([invitation, queued])
        db.session.commit()
        response_notices = []
        monkeypatch.setattr(
            app_module,
            '_send_organizer_response_notice',
            lambda event, invitation, action: response_notices.append(action) or True,
        )
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)

        response = client.post('/invitations/decline-token', data={'response': 'decline'})

        assert response.status_code == 200
        assert response_notices == ['decline']
        assert db.session.get(EventInvitation, queued.id).status == 'Sent'
        promoted_assignment = db.session.get(Assignment, db.session.get(EventInvitation, queued.id).assignment_id)
        assert promoted_assignment.volunteer_id == backup.id
        assert promoted_assignment.confirmed == 0
        assert db.session.get(Assignment, assignment.id).confirmed == -1


def test_expired_invitation_promotes_backup(app, organizer_user, volunteer_user, monkeypatch):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        backup = User(name='Backup', email='backup2@test.com', role='Volunteer', is_active=1)
        backup.set_password('backup123')
        db.session.add(backup)
        db.session.flush()
        from app import VolunteerProfile
        db.session.add(VolunteerProfile(user_id=backup.id, availability=event.date.strftime('%A')))
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Helper', confirmed=0)
        db.session.add(assignment)
        db.session.flush()
        expired = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id, assignment_id=assignment.id,
            task_name='Helper', rank=1, token_hash=_token_digest('expired-token'),
            status='Sent', expires_at=datetime.now() - timedelta(minutes=1),
        )
        queued = EventInvitation(
            event_id=event.id, volunteer_id=backup.id, task_name='Helper',
            rank=2, token_hash=_token_digest('queued-expiry-token'), status='Queued',
        )
        db.session.add_all([expired, queued])
        db.session.commit()
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)
        runner = app_module.app.test_cli_runner()
        result = runner.invoke(args=['expire-invitations'])
        assert result.exit_code == 0
        assert 'Expired 1 invitation(s); promoted 1 backup(s).' in result.output
        assert db.session.get(EventInvitation, expired.id).status == 'Expired'
        assert db.session.get(EventInvitation, queued.id).status == 'Sent'

        repeated_result = runner.invoke(args=['expire-invitations'])
        assert repeated_result.exit_code == 0
        assert 'Expired 0 invitation(s); promoted 0 backup(s).' in repeated_result.output
        assert EventInvitation.query.count() == 2
        assert Assignment.query.count() == 2


def test_backup_promotion_keeps_required_task_skill(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        task = EventTask(
            event_id=event.id, name='Food preparation',
            required_skill='cooking', positions=1,
        )
        unsuitable = User(name='Unsuitable Backup', email='unsuitable@test.com', role='Volunteer', is_active=1)
        suitable = User(name='Suitable Backup', email='suitable@test.com', role='Volunteer', is_active=1)
        unsuitable.set_password('volunteer123')
        suitable.set_password('volunteer123')
        db.session.add_all([task, unsuitable, suitable])
        db.session.flush()
        weekday = event.date.strftime('%A')
        db.session.add_all([
            VolunteerProfile(user_id=unsuitable.id, skills='gardening', availability=weekday),
            VolunteerProfile(user_id=suitable.id, skills='cooking', availability=weekday),
        ])
        assignment = Assignment(
            event_id=event.id, volunteer_id=volunteer_user.id,
            role='Food preparation', confirmed=0,
        )
        db.session.add(assignment)
        db.session.flush()
        expired = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id,
            assignment_id=assignment.id, task_name='Food preparation',
            rank=1, token_hash=_token_digest('expired-task-token'),
            status='Sent', expires_at=datetime.now() - timedelta(minutes=1),
        )
        unsuitable_invitation = EventInvitation(
            event_id=event.id, volunteer_id=unsuitable.id,
            task_name='General volunteer', rank=2,
            token_hash=_token_digest('unsuitable-task-token'), status='Queued',
        )
        suitable_invitation = EventInvitation(
            event_id=event.id, volunteer_id=suitable.id,
            task_name='General volunteer', rank=3,
            token_hash=_token_digest('suitable-task-token'), status='Queued',
        )
        db.session.add_all([expired, unsuitable_invitation, suitable_invitation])
        db.session.commit()
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)

        _expire_invitations()

        assert db.session.get(EventInvitation, unsuitable_invitation.id).status == 'Ineligible'
        promoted = db.session.get(EventInvitation, suitable_invitation.id)
        assert promoted.status == 'Sent'
        promoted_assignment = db.session.get(Assignment, promoted.assignment_id)
        assert promoted_assignment.role == 'Food preparation'


def test_invitation_acceptance_and_decline_are_secure_and_idempotent(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user)
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Garden helper', confirmed=0)
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id, assignment_id=assignment.id,
            task_name='Garden helper', rank=1, token_hash=_token_digest('accept-token'),
            status='Sent', expires_at=datetime.now() + timedelta(hours=2),
        )
        db.session.add(invitation)
        db.session.commit()
        response_notices = []
        monkeypatch.setattr(
            app_module,
            '_send_organizer_response_notice',
            lambda event, invitation, action: response_notices.append(action) or True,
        )
        assert client.get('/invitations/unknown-token').status_code == 404
        assert client.get('/invitations/accept-tokeN').status_code == 404
        invitation_page = client.get('/invitations/accept-token')
        assert invitation_page.status_code == 200
        assert b'Community Garden Day' in invitation_page.data
        assert b'Riverside Garden' in invitation_page.data
        accepted = client.post('/invitations/accept-token', data={'response': 'accept'})
        assert accepted.status_code == 200
        assert b'Invitation accepted' in accepted.data
        assert b'do not need an account or login' in accepted.data
        assert db.session.get(Assignment, assignment.id).confirmed == 1
        assert db.session.get(EventInvitation, invitation.id).status == 'Accepted'
        duplicate = client.post('/invitations/accept-token', data={'response': 'decline'})
        assert duplicate.status_code == 410
        assert b'Already accepted' in duplicate.data
        assert response_notices == ['accept']


def test_expired_public_invitation_link_is_rejected_and_promotes_backup(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        backup = User(
            name='Public Link Backup', email='public-backup@test.com',
            role='Volunteer', is_active=1,
        )
        backup.set_password('backup123')
        db.session.add(backup)
        db.session.flush()
        db.session.add(VolunteerProfile(
            user_id=backup.id,
            skills='gardening',
            availability=event.date.strftime('%A'),
        ))
        assignment = Assignment(
            event_id=event.id, volunteer_id=volunteer_user.id,
            role='Gardening', confirmed=0,
        )
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id,
            assignment_id=assignment.id, task_name='Gardening', rank=1,
            token_hash=_token_digest('expired-public-token'), status='Sent',
            sent_at=datetime.now() - timedelta(hours=9),
            expires_at=datetime.now() - timedelta(hours=1),
        )
        queued = EventInvitation(
            event_id=event.id, volunteer_id=backup.id,
            task_name='Gardening', rank=2,
            token_hash=_token_digest('public-backup-token'), status='Queued',
        )
        db.session.add_all([invitation, queued])
        db.session.commit()
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)

        response = client.get('/invitations/expired-public-token')

        assert response.status_code == 410
        assert b'Invitation expired' in response.data
        assert db.session.get(EventInvitation, invitation.id).status == 'Expired'
        assert db.session.get(EventInvitation, queued.id).status == 'Sent'
        assert Assignment.query.filter_by(
            event_id=event.id, volunteer_id=backup.id
        ).count() == 1


def test_organizer_sends_top_ranked_invitation_and_sees_delivery_status(
    client, app, organizer_user, volunteer_user, monkeypatch, caplog,
):
    import logging

    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event.date.strftime('%A')
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Gardening', confirmed=0)
        db.session.add(assignment)
        db.session.commit()
        ranking = _volunteer_rankings(event)
        assert ranking and ranking[0]['eligible'], ranking
        monkeypatch.setattr(app_module, '_send_invitation', lambda invitation, token: True)
        _login(client, organizer_user)
        caplog.set_level(logging.INFO, logger='app')
        response = client.post(f'/organizer/events/{event.id}/invitations/send', follow_redirects=True)
        assert response.status_code == 200
        invitation = EventInvitation.query.filter_by(event_id=event.id, volunteer_id=volunteer_user.id).first()
        assert invitation is not None, response.data.decode()
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 1
        assert invitation.status == 'Sent'
        assert invitation.delivery_status == 'Sent'
        assert invitation.sent_at is not None
        assert invitation.expires_at == invitation.sent_at + timedelta(hours=8)
        assert b'Sent' in response.data
        assert b'Finalize / Send Invitations' in response.data
        assert f'/organizer/events/{event.id}/invitations/send'.encode() in response.data
        workflow_logs = '\n'.join(record.getMessage() for record in caplog.records)
        assert f'event_id={event.id}' in workflow_logs
        assert 'eligible_candidates=1' in workflow_logs
        assert 'invitation_rows_created=1' in workflow_logs
        assert 'queue_size=1' in workflow_logs
        assert 'delivery_sent=1 delivery_failed=0' in workflow_logs
        assert 'database_config_matches_engine=True' in workflow_logs
        assert volunteer_user.email not in workflow_logs
        assert invitation.token_hash not in workflow_logs


def test_organizer_send_action_explains_when_no_volunteer_is_eligible(
    client, app, organizer_user, volunteer_user,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        event_day = event.date.strftime('%A')
        profile.availability = (
            'Tuesday' if event_day != 'Tuesday' else 'Wednesday'
        )
        db.session.commit()
        _login(client, organizer_user)

        response = client.post(
            f'/organizer/events/{event.id}/invitations/send',
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert EventInvitation.query.count() == 0
        assert b'No eligible volunteers were found' in response.data
        assert b'No eligible backup candidates remain' in response.data


def test_organizer_send_action_persists_retry_status_after_smtp_failure(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event.date.strftime('%A')
        db.session.commit()
        monkeypatch.setattr(
            app_module, '_send_invitation',
            lambda invitation, token: False,
        )
        _login(client, organizer_user)

        response = client.post(
            f'/organizer/events/{event.id}/invitations/send',
            follow_redirects=True,
        )

        invitation = EventInvitation.query.filter_by(event_id=event.id).one()
        assert response.status_code == 200
        assert invitation.status == 'DeliveryFailed'
        assert invitation.delivery_status == 'Retry pending'
        assert invitation.delivery_attempts == 1
        assert invitation.next_attempt_at is not None
        assert invitation.sent_at is None
        assert invitation.expires_at is None
        assert b'email(s) failed' in response.data


def test_organizer_resends_failed_invitation_without_duplicate_records_or_assignment(
    client, app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event.date.strftime('%A')
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Garden setup',
            confirmed=-1,
        )
        db.session.add(assignment)
        db.session.flush()
        invitation = EventInvitation(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            assignment_id=assignment.id,
            task_name='Garden setup',
            rank=1,
            token_hash='0' * 64,
            token_nonce='stable-resend-nonce',
            status='DeliveryFailed',
            delivery_status='Failed',
            delivery_attempts=5,
            last_delivery_error='SMTP connection failed (ConnectionRefusedError).',
        )
        db.session.add(invitation)
        db.session.flush()
        original_token = app_module._invitation_token(invitation)
        original_token_hash = invitation.token_hash
        db.session.commit()
        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_PORT': 587,
            'SMTP_SENDER': 'volunteers@example.com',
            'SMTP_USERNAME': 'smtp-user',
            'SMTP_PASSWORD': 'test-only-password',
            'SMTP_USE_TLS': True,
            'PUBLIC_BASE_URL': 'https://volunteers.example.test',
        })
        monkeypatch.setattr(
            app_module, '_send_invitation', lambda invitation, token: token == original_token
        )
        _login(client, organizer_user)

        page = client.get(f'/organizer/events/{event.id}/invitations')
        resend_url = (
            f'/organizer/events/{event.id}/invitations/{invitation.id}/resend'
        )
        assert page.status_code == 200
        assert b'Resend failed email' in page.data
        assert volunteer_user.email.encode() in page.data
        assert b'volunteers@example.com' in page.data
        assert b'test-only-password' not in page.data
        public_events = client.get('/events')
        assert public_events.status_code == 200
        assert volunteer_user.email.encode() not in public_events.data

        response = client.post(
            resend_url,
            data={'csrf_token': 'test-csrf-token'},
            follow_redirects=True,
        )

        invitation = db.session.get(EventInvitation, invitation.id)
        assert response.status_code == 200
        assert b'The SMTP server accepted the resend' in response.data
        assert b'Inbox delivery is not confirmed' in response.data
        assert invitation.status == 'Sent'
        assert invitation.delivery_status == 'Sent'
        assert invitation.delivery_attempts == 6
        assert invitation.token_hash == original_token_hash
        assert invitation.responded_at is None
        assert invitation.sent_at is not None
        assert invitation.expires_at == invitation.sent_at + timedelta(hours=8)
        assert db.session.get(Assignment, assignment.id).confirmed == 0
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 1
        assert Assignment.query.filter_by(event_id=event.id).count() == 1


@pytest.mark.parametrize('send_success', [True, False])
def test_resending_smtp_accepted_copy_never_extends_original_expiry(
    client, app, organizer_user, volunteer_user, monkeypatch, send_success,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event.date.strftime('%A')
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Garden setup',
            confirmed=0,
        )
        db.session.add(assignment)
        db.session.flush()
        original_sent_at = datetime.now() - timedelta(hours=2)
        original_expiry = original_sent_at + timedelta(hours=8)
        invitation = EventInvitation(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            assignment_id=assignment.id,
            task_name='Garden setup',
            rank=1,
            token_hash='0' * 64,
            token_nonce='stable-copy-nonce',
            status='Sent',
            delivery_status='Sent',
            delivery_attempts=1,
            sent_at=original_sent_at,
            expires_at=original_expiry,
        )
        db.session.add(invitation)
        db.session.flush()
        original_token = app_module._invitation_token(invitation)
        original_hash = invitation.token_hash
        db.session.commit()
        received_expiries = []

        def send_copy(invitation, token, expiration_at=None):
            assert token == original_token
            received_expiries.append(expiration_at)
            invitation.delivery_status = 'Sent' if send_success else 'Failed'
            invitation.last_delivery_error = (
                None if send_success else 'SMTP rejected the recipient (code 550).'
            )
            return send_success

        monkeypatch.setattr(app_module, '_send_invitation', send_copy)
        _login(client, organizer_user)

        page = client.get(f'/organizer/events/{event.id}/invitations')
        assert page.status_code == 200
        assert b'Resend email copy' in page.data
        response = client.post(
            f'/organizer/events/{event.id}/invitations/{invitation.id}/resend',
            follow_redirects=True,
        )

        invitation = db.session.get(EventInvitation, invitation.id)
        assert response.status_code == 200
        assert invitation.status == 'Sent'
        assert invitation.sent_at == original_sent_at
        assert invitation.expires_at == original_expiry
        assert invitation.token_hash == original_hash
        assert invitation.delivery_attempts == 2
        assert received_expiries == [original_expiry]
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 1
        assert Assignment.query.filter_by(event_id=event.id).count() == 1
        if send_success:
            assert invitation.delivery_status == 'Sent'
            assert b'original invitation deadline was not extended' in response.data
        else:
            assert invitation.delivery_status == 'Resend failed'
            assert invitation.last_delivery_error == (
                'SMTP rejected the recipient (code 550).'
            )
            assert b'original invitation deadline was not changed' in response.data


@pytest.mark.parametrize(
    ('status', 'assignment_status'),
    [('Accepted', 1), ('Expired', -1)],
)
def test_resend_does_not_change_accepted_or_expired_invitation(
    client, app, organizer_user, volunteer_user, monkeypatch,
    status, assignment_status,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Garden setup',
            confirmed=assignment_status,
        )
        db.session.add(assignment)
        db.session.flush()
        response_time = datetime.now() - timedelta(hours=1)
        sent_time = response_time - timedelta(hours=8)
        invitation = EventInvitation(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            assignment_id=assignment.id,
            rank=1,
            token_hash=_token_digest(f'{status}-resend-token'),
            status=status,
            delivery_status='Sent',
            sent_at=sent_time,
            expires_at=response_time,
            responded_at=response_time,
        )
        db.session.add(invitation)
        db.session.commit()
        send = Mock(return_value=True)
        monkeypatch.setattr(app_module, '_send_invitation', send)
        _login(client, organizer_user)

        response = client.post(
            f'/organizer/events/{event.id}/invitations/{invitation.id}/resend',
            follow_redirects=True,
        )

        invitation = db.session.get(EventInvitation, invitation.id)
        assert response.status_code == 200
        assert b'Accepted or expired invitations are not changed' in response.data
        assert invitation.status == status
        assert invitation.sent_at == sent_time
        assert invitation.expires_at == response_time
        assert invitation.responded_at == response_time
        send.assert_not_called()


def test_smtp_invitation_contains_event_details_and_secure_response_link(
    app, organizer_user, volunteer_user, monkeypatch, caplog,
):
    import logging

    with app.app_context():
        caplog.set_level(logging.INFO, logger='app')
        event = _event(organizer_user)
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id, task_name='Garden setup',
            rank=1, token_hash=_token_digest('mail-test-token'), status='Sent',
        )
        db.session.add(invitation)
        db.session.commit()
        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_PORT': 587,
            'SMTP_SENDER': 'volunteers@example.com',
            'SMTP_USERNAME': None,
            'SMTP_PASSWORD': None,
            'SMTP_USE_TLS': False,
            'PUBLIC_BASE_URL': 'https://volunteers.example.test',
        })
        smtp = Mock()
        smtp_context = Mock()
        smtp_context.__enter__ = Mock(return_value=smtp)
        smtp_context.__exit__ = Mock(return_value=False)
        smtp.send_message.return_value = {}
        monkeypatch.setattr(app_module.smtplib, 'SMTP', Mock(return_value=smtp_context))
        assert _send_invitation(invitation, 'mail-test-token') is True
        message = smtp.send_message.call_args.args[0]
        message_id = message['Message-ID']
        body = message.get_content()
        assert message['To'] == volunteer_user.email
        assert message_id
        assert message_id in caplog.text
        assert 'Community Garden Day' in body
        assert 'Riverside Garden' in body
        assert 'Garden setup' in body
        assert 'expires 8 hours after it is sent' in body
        assert 'https://volunteers.example.test/invitations/mail-test-token' in body
        assert invitation.delivery_status == 'Sent'

        existing_expiry = datetime.now() + timedelta(hours=2)
        assert _send_invitation(
            invitation, 'mail-test-token', expiration_at=existing_expiry
        ) is True
        resent_body = smtp.send_message.call_args.args[0].get_content()
        assert existing_expiry.strftime('%Y-%m-%d %H:%M:%S') in resent_body
        assert 'does not extend this deadline' in resent_body
        assert 'expires 8 hours after it is sent' not in resent_body

        smtp.send_message.side_effect = smtplib.SMTPAuthenticationError(
            535, b'Authentication failed'
        )
        assert _send_invitation(invitation, 'mail-test-token') is False
        assert invitation.delivery_status == 'Failed'
        assert invitation.last_delivery_error == 'SMTP authentication failed (code 535).'
        assert volunteer_user.email not in caplog.text


@pytest.mark.parametrize(
    ('base_url', 'expected'),
    [
        ('https://volunteers.example.test', True),
        ('http://192.168.1.25:5000', True),
        ('http://10.0.0.12:5000', True),
        ('http://127.0.0.1:5000', False),
        ('https://localhost', False),
        ('http://volunteers.example.test', False),
        ('ftp://192.168.1.25', False),
    ],
)
def test_invitation_base_url_requires_public_https_or_private_lan_http(
    base_url, expected,
):
    assert app_module._valid_invitation_base_url(base_url) is expected


@pytest.mark.parametrize(
    'address',
    ['broken-address', 'volunteer@localhost', 'volunteer@@example.test'],
)
def test_invalid_mail_addresses_are_rejected(address):
    assert app_module._valid_mail_address(address) is False


def test_smtp_invitation_refuses_loopback_link_before_sending(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user)
        invitation = EventInvitation(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            rank=1,
            token_hash=_token_digest('localhost-link-token'),
            status='Dispatching',
        )
        db.session.add(invitation)
        db.session.commit()
        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_SENDER': 'volunteers@example.com',
            'PUBLIC_BASE_URL': 'http://127.0.0.1:5000',
        })
        smtp = Mock()
        monkeypatch.setattr(app_module.smtplib, 'SMTP', smtp)

        assert _send_invitation(invitation, 'localhost-link-token') is False
        assert invitation.delivery_status == 'Failed'
        assert invitation.last_delivery_error == (
            'Sender, recipient, or invitation base URL is invalid.'
        )
        smtp.assert_not_called()


def test_smtp_recipient_rejection_records_safe_response_code(
    app, organizer_user, volunteer_user, monkeypatch, caplog,
):
    with app.app_context():
        event = _event(organizer_user)
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id, task_name='Garden setup',
            rank=1, token_hash=_token_digest('recipient-refused-token'), status='Dispatching',
        )
        db.session.add(invitation)
        db.session.commit()
        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_PORT': 587,
            'SMTP_SENDER': 'volunteers@example.com',
            'SMTP_USERNAME': None,
            'SMTP_PASSWORD': None,
            'SMTP_USE_TLS': False,
            'PUBLIC_BASE_URL': 'https://volunteers.example.test',
        })
        smtp = Mock()
        smtp.send_message.return_value = {
            volunteer_user.email: (550, b'Recipient not accepted'),
        }
        smtp_context = Mock()
        smtp_context.__enter__ = Mock(return_value=smtp)
        smtp_context.__exit__ = Mock(return_value=False)
        monkeypatch.setattr(
            app_module.smtplib, 'SMTP', Mock(return_value=smtp_context)
        )

        assert _send_invitation(invitation, 'recipient-refused-token') is False
        assert invitation.delivery_status == 'Failed'
        assert invitation.last_delivery_error == 'SMTP rejected the recipient (code 550).'
        assert volunteer_user.email not in invitation.last_delivery_error
        assert volunteer_user.email not in caplog.text


def test_smtp_connection_failure_is_reported_without_address_or_secret(
    app, organizer_user, volunteer_user, monkeypatch, caplog,
):
    with app.app_context():
        event = _event(organizer_user)
        invitation = EventInvitation(
            event_id=event.id, volunteer_id=volunteer_user.id, task_name='Garden setup',
            rank=1, token_hash=_token_digest('connection-failed-token'), status='Dispatching',
        )
        db.session.add(invitation)
        db.session.commit()
        app.config.update({
            'SMTP_HOST': 'smtp.example.test',
            'SMTP_PORT': 587,
            'SMTP_SENDER': 'volunteers@example.com',
            'SMTP_USERNAME': 'smtp-user',
            'SMTP_PASSWORD': 'test-only-password',
            'SMTP_USE_TLS': False,
            'PUBLIC_BASE_URL': 'https://volunteers.example.test',
        })
        monkeypatch.setattr(
            app_module.smtplib,
            'SMTP',
            Mock(side_effect=ConnectionRefusedError('connection refused')),
        )

        assert _send_invitation(invitation, 'connection-failed-token') is False
        assert invitation.delivery_status == 'Failed'
        assert invitation.last_delivery_error == (
            'SMTP connection failed (ConnectionRefusedError).'
        )
        assert volunteer_user.email not in caplog.text
        assert 'test-only-password' not in caplog.text


def test_failed_invitation_email_retries_same_invitation_and_token(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        event = _event(organizer_user, capacity=1)
        profile = VolunteerProfile.query.filter_by(user_id=volunteer_user.id).one()
        profile.skills = 'gardening'
        profile.availability = event.date.strftime('%A')
        db.session.commit()
        attempts = []

        def fail_then_succeed(invitation, token):
            attempts.append((invitation.volunteer_id, token))
            if len(attempts) == 1:
                invitation.delivery_status = 'Failed'
                invitation.last_delivery_error = 'SMTP server disconnected.'
                return False
            invitation.delivery_status = 'Sent'
            return True

        monkeypatch.setattr(app_module, '_send_invitation', fail_then_succeed)
        sent, failed = _start_event_invitation_process(event)
        invitation = EventInvitation.query.filter_by(event_id=event.id).one()
        token_hash = invitation.token_hash

        assert (sent, failed) == (0, 1)
        assert invitation.status == 'DeliveryFailed'
        assert invitation.delivery_status == 'Retry pending'
        assert invitation.delivery_attempts == 1
        assert invitation.next_attempt_at is not None
        assert invitation.last_delivery_error == 'SMTP server disconnected.'

        invitation.next_attempt_at = datetime.now() - timedelta(seconds=1)
        db.session.commit()
        runner = app_module.app.test_cli_runner()
        retry_result = runner.invoke(args=['expire-invitations'])

        invitation = db.session.get(EventInvitation, invitation.id)
        assert retry_result.exit_code == 0
        assert 'Retried successfully 1 email(s); failed 0 retry attempt(s).' in retry_result.output
        assert invitation.status == 'Sent'
        assert invitation.delivery_status == 'Sent'
        assert invitation.delivery_attempts == 2
        assert invitation.token_hash == token_hash
        assert EventInvitation.query.filter_by(event_id=event.id).count() == 1
        assert [user_id for user_id, _ in attempts] == [volunteer_user.id, volunteer_user.id]
        assert attempts[0][1] == attempts[1][1]
        assert runner.invoke(args=['expire-invitations']).exit_code == 0
        assert len(attempts) == 2


def test_qr_checkin_requires_confirmed_assignment_and_prevents_duplicates(app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user)
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Helper', confirmed=1)
        db.session.add(assignment)
        db.session.flush()
        qr_record = EventQrToken(
            event_id=event.id, token_hash=_token_digest('event-secret'),
            expires_at=app_module._india_now_naive() + timedelta(days=10),
        )
        db.session.add(qr_record)
        unassigned = User(name='Unassigned', email='unassigned@test.com', role='Volunteer', is_active=1)
        unassigned.set_password('volunteer123')
        db.session.add(unassigned)
        db.session.commit()
        unassigned_client = app.test_client()
        _login(unassigned_client, unassigned)
        path = f'/events/{event.id}/check-in/event-secret'
        assert unassigned_client.post(path).status_code == 403
        g.pop('_login_user', None)
        volunteer_client = app.test_client()
        _login(volunteer_client, volunteer_user)
        with volunteer_client.session_transaction() as session:
            assert session['_user_id'] == str(volunteer_user.id)
        assert db.session.get(Assignment, assignment.id).volunteer_id == volunteer_user.id
        assert db.session.get(Assignment, assignment.id).confirmed == 1
        assert EventQrToken.query.filter_by(event_id=event.id, token_hash=_token_digest('event-secret')).one()
        qr_page = volunteer_client.get(path)
        assert qr_page.status_code == 200, qr_page.data.decode()
        assert b'Verify location and check-in' in qr_page.data
        assert volunteer_client.get(f'/events/{event.id}/check-in/not-the-token').status_code == 404
        first = volunteer_client.post(
            path,
            json={'latitude': 0, 'longitude': 0},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        second = volunteer_client.post(
            path,
            json={'latitude': 0, 'longitude': 0, 'action': 'check_in'},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        assert first.status_code == 200
        assert first.json['ok'] is True
        assert first.json['message'] == 'Attendance accepted. Check-in recorded.'
        assert second.status_code == 409
        assert second.json['ok'] is False
        assert db.session.query(AttendanceAudit).filter_by(
            assignment_id=assignment.id, action='event_qr'
        ).count() == 1
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 1
        assert db.session.query(Attendance).filter_by(assignment_id=assignment.id).one().recorded_by == volunteer_user.id


def test_organizer_attendance_report_csv(client, app, organizer_user, volunteer_user):
    with app.app_context():
        event = _event(organizer_user, capacity=2)
        task = EventTask(event_id=event.id, name='Helper', required_skill='help', positions=2)
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Helper', confirmed=1)
        db.session.add(task)
        db.session.add(assignment)
        db.session.flush()
        db.session.add(Attendance(assignment_id=assignment.id, status='Present', recorded_by=organizer_user.id))
        db.session.commit()
        _login(client, organizer_user)
        page = client.get(f'/organizer/events/{event.id}/reports')
        export = client.get(f'/organizer/events/{event.id}/reports.csv')
        event_details = client.get(f'/events/{event.id}')
        assert page.status_code == 200
        assert b'Vacant positions' in page.data
        assert b'Task-wise attendance' in page.data
        assert b'Open location in map' in event_details.data
        assert b'Riverside%20Garden' in event_details.data
        assert export.status_code == 200
        assert export.mimetype == 'text/csv'
        assert b'Community Garden Day,2,1,1,1,1,0,100' in export.data
        assert b'Helper,2,1,1,1,1,0,100' in export.data


def test_private_profile_photo_upload_and_consent(client, app, volunteer_user, tmp_path):
    with app.app_context():
        app.config['UPLOAD_FOLDER'] = str(tmp_path)
        _login(client, volunteer_user)
        image_bytes = BytesIO()
        Image.new('RGB', (12, 12), color='blue').save(image_bytes, format='PNG')
        image_bytes.seek(0)
        response = client.post('/profile/edit', data={
            'name': volunteer_user.name,
            'phone': volunteer_user.phone,
            'skills': 'first aid',
            'experience': 'trained',
            'availability': 'Weekends',
            'photo_verification_consent': 'yes',
            'profile_photo': (image_bytes, 'portrait.png'),
        }, content_type='multipart/form-data')
        assert response.status_code == 302
        photo = VolunteerPhoto.query.filter_by(user_id=volunteer_user.id).one()
        assert photo.verification_consent is True
        assert photo.photo_path.endswith('.jpg')
        assert (tmp_path / photo.photo_path).exists()
        private_response = client.get(f'/private-photos/{photo.photo_path}')
        assert private_response.status_code == 200
        assert private_response.mimetype == 'image/jpeg'
        private_response.close()


def test_manual_photo_verification_is_restricted_to_event_organizer(client, app, organizer_user, volunteer_user, tmp_path):
    with app.app_context():
        app.config['UPLOAD_FOLDER'] = str(tmp_path)
        event = _event(organizer_user)
        assignment = Assignment(event_id=event.id, volunteer_id=volunteer_user.id, role='Helper', confirmed=1)
        photo = VolunteerPhoto(user_id=volunteer_user.id, photo_path='profile.jpg', verification_consent=True)
        review = PhotoVerification(event_id=event.id, volunteer_id=volunteer_user.id, live_photo_path='live.jpg')
        db.session.add_all([assignment, photo, review])
        db.session.commit()
        Image.new('RGB', (12, 12), color='blue').save(tmp_path / 'profile.jpg', format='JPEG')
        Image.new('RGB', (12, 12), color='green').save(tmp_path / 'live.jpg', format='JPEG')
        _login(client, organizer_user)
        page = client.get(f'/organizer/events/{event.id}/photo-verifications')
        assert page.status_code == 200
        registered_photo = client.get('/private-photos/profile.jpg')
        assert registered_photo.status_code == 200
        registered_photo.close()
        reviewed = client.post(f'/organizer/photo-verifications/{review.id}/Uncertain')
        assert reviewed.status_code == 302
        assert db.session.get(PhotoVerification, review.id).status == 'Uncertain'
        g.pop('_login_user', None)
        _login(client, volunteer_user)
        private_response = client.get('/private-photos/live.jpg')
        assert private_response.status_code == 200
        private_response.close()


def test_volunteer_photo_submission_requires_consent_and_creates_review(client, app, organizer_user, volunteer_user, tmp_path):
    with app.app_context():
        app.config['UPLOAD_FOLDER'] = str(tmp_path)
        event = _event(organizer_user)
        db.session.add(Assignment(
            event_id=event.id, volunteer_id=volunteer_user.id, role='Gardening', confirmed=1,
        ))
        photo = VolunteerPhoto(
            user_id=volunteer_user.id, photo_path='registered.jpg',
            verification_consent=True,
        )
        db.session.add(photo)
        db.session.commit()
        _login(client, volunteer_user)
        image_bytes = BytesIO()
        Image.new('RGB', (12, 12), color='orange').save(image_bytes, format='PNG')
        image_bytes.seek(0)
        response = client.post(
            f'/volunteer/events/{event.id}/photo-verification',
            data={'live_photo': (image_bytes, 'live.png')},
            content_type='multipart/form-data',
            follow_redirects=True,
        )
        assert response.status_code == 200
        review = PhotoVerification.query.filter_by(event_id=event.id, volunteer_id=volunteer_user.id).one()
        assert review.status == 'Pending'
        assert (tmp_path / review.live_photo_path).exists()
