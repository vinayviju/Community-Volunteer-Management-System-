import re
from datetime import datetime, timedelta

from flask import g

from app import (
    Assignment,
    Attendance,
    AttendanceAudit,
    Event,
    EventQrToken,
    PhotoVerification,
    User,
    VolunteerPhoto,
    VolunteerQrToken,
    _india_now_naive,
    _token_digest,
    _utc_now_naive,
    db,
)


def _login(client, user):
    g.pop('_login_user', None)
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def _event(organizer, title='QR Attendance Event'):
    start = datetime.now() + timedelta(days=1)
    event = Event(
        title=title,
        description='A test event for attendance scanning.',
        location='Community Hall',
        date=start,
        start_time=start,
        end_time=start + timedelta(hours=2),
        volunteer_count=2,
        status='Active',
        organizer_id=organizer.id,
        gps_latitude=0,
        gps_longitude=0,
        attendance_radius_m=200,
    )
    db.session.add(event)
    db.session.commit()
    return event


def test_event_qr_scan_records_assigned_volunteer_and_rejects_invalid_expired_and_duplicate(
    app, client, organizer_user, volunteer_user,
):
    with app.app_context():
        event = _event(organizer_user)
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Greeter',
            confirmed=1,
        )
        db.session.add(assignment)
        now = _india_now_naive()
        db.session.add_all([
            EventQrToken(
                event_id=event.id,
                token_hash=_token_digest('valid-event-token'),
                expires_at=now + timedelta(hours=1),
            ),
            EventQrToken(
                event_id=event.id,
                token_hash=_token_digest('expired-event-token'),
                expires_at=now - timedelta(seconds=1),
            ),
        ])
        unassigned = User(
            name='Unassigned Volunteer',
            email='unassigned-qr@example.com',
            role='Volunteer',
            is_active=1,
        )
        unassigned.set_password('volunteer123')
        db.session.add(unassigned)
        db.session.commit()

        assert client.get('/volunteer/scan-attendance').status_code == 302
        volunteer_client = app.test_client()
        _login(volunteer_client, volunteer_user)
        dashboard = volunteer_client.get('/volunteer/dashboard')
        scanner = volunteer_client.get('/volunteer/scan-attendance')
        assert b'Scan Attendance' in dashboard.data
        assert b'My Volunteer QR Code' in dashboard.data
        assert b'My Assigned Events' in dashboard.data
        assert b'My Attendance' in dashboard.data
        assert scanner.status_code == 200
        assert b'data-camera-video' in scanner.data
        assert b'data-qr-upload' in scanner.data
        assert b'jsqr@1.4.0' in scanner.data

        path = f'/events/{event.id}/check-in/valid-event-token'
        headers = {'X-Requested-With': 'XMLHttpRequest'}
        invalid = volunteer_client.post(
            f'/events/{event.id}/check-in/not-valid', headers=headers,
        )
        expired = volunteer_client.post(
            f'/events/{event.id}/check-in/expired-event-token', headers=headers,
        )
        assert invalid.status_code == 410
        assert expired.status_code == 410

        unassigned_client = app.test_client()
        _login(unassigned_client, unassigned)
        not_assigned = unassigned_client.post(path, headers=headers)
        assert not_assigned.status_code == 403
        assert Attendance.query.count() == 0

        _login(volunteer_client, volunteer_user)
        first = volunteer_client.post(
            path,
            json={'latitude': 0, 'longitude': 0},
            headers=headers,
        )
        duplicate = volunteer_client.post(
            path,
            json={'latitude': 0, 'longitude': 0, 'action': 'check_in'},
            headers=headers,
        )
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        assert first.status_code == 200
        assert first.json['ok'] is True
        assert first.json['action'] == 'check_in'
        assert first.json['message'] == 'Attendance accepted. Check-in recorded.'
        assert duplicate.status_code == 409
        assert record.status == 'Present'
        assert record.check_in_at is not None
        assert record.check_out_at is None
        assert record.recorded_by == volunteer_user.id
        assert abs((record.recorded_at - _utc_now_naive()).total_seconds()) < 5
        assert db.session.query(AttendanceAudit).filter_by(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            action='event_qr',
            new_status='Present',
        ).count() == 1


def test_volunteer_qr_scan_is_bound_to_event_assignment_and_expires(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        event = _event(organizer_user)
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Usher',
            confirmed=1,
        )
        db.session.add(assignment)
        wrong_event = _event(organizer_user, title='Different Event')
        other_event_assignment = Assignment(
            event_id=wrong_event.id,
            volunteer_id=volunteer_user.id,
            role='Usher',
            confirmed=1,
        )
        db.session.add(other_event_assignment)
        now = _india_now_naive()
        valid_token = 'valid-volunteer-token'
        expired_token = 'expired-volunteer-token'
        db.session.add_all([
            VolunteerQrToken(
                volunteer_id=volunteer_user.id,
                token_hash=_token_digest(valid_token),
                expires_at=now + timedelta(minutes=5),
            ),
            VolunteerQrToken(
                volunteer_id=volunteer_user.id,
                token_hash=_token_digest(expired_token),
                expires_at=now - timedelta(seconds=1),
            ),
            VolunteerQrToken(
                volunteer_id=volunteer_user.id,
                token_hash=_token_digest('revoked-volunteer-token'),
                expires_at=now + timedelta(minutes=5),
                revoked_at=now,
            ),
        ])
        db.session.commit()

        organizer_client = app.test_client()
        _login(organizer_client, organizer_user)
        scan_page = organizer_client.get(
            f'/organizer/events/{event.id}/attendance/scan-volunteer'
        )
        assert scan_page.status_code == 200
        assert b'Scan Volunteer QR' in scan_page.data
        assert b'data-mode="volunteer"' in scan_page.data
        assert b'jsqr@1.4.0' in scan_page.data
        scan_url = f'/organizer/events/{event.id}/attendance/scan'
        assert organizer_client.post(scan_url, json={'token': 'unknown'}).status_code == 404
        assert organizer_client.post(scan_url, json={'token': expired_token}).status_code == 410
        assert organizer_client.post(
            scan_url, json={'token': 'revoked-volunteer-token'}
        ).status_code == 404

        unassigned = User(
            name='Other Volunteer',
            email='other-volunteer@example.com',
            role='Volunteer',
            is_active=1,
        )
        unassigned.set_password('volunteer123')
        db.session.add(unassigned)
        db.session.flush()
        unassigned_token = VolunteerQrToken(
            volunteer_id=unassigned.id,
            token_hash=_token_digest('unassigned-volunteer-token'),
            expires_at=now + timedelta(minutes=5),
        )
        db.session.add(unassigned_token)
        db.session.commit()
        wrong_event_scan = organizer_client.post(
            f'/organizer/events/{wrong_event.id}/attendance/scan',
            json={'token': 'unassigned-volunteer-token'},
        )
        assert wrong_event_scan.status_code == 403
        assert Attendance.query.count() == 0

        first = organizer_client.post(scan_url, json={'token': valid_token})
        duplicate = organizer_client.post(scan_url, json={'token': valid_token})
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        assert first.status_code == 200
        assert first.json['ok'] is True
        assert first.json['message'] == 'Volunteer attendance successful.'
        assert first.json['volunteer_name'] == volunteer_user.name
        assert duplicate.status_code == 409
        assert record.recorded_by == organizer_user.id
        assert db.session.query(AttendanceAudit).filter_by(
            assignment_id=assignment.id,
            action='volunteer_qr',
        ).count() == 1


def test_volunteer_can_generate_and_revoke_private_qr_token(
    app, volunteer_user,
):
    with app.app_context():
        volunteer_client = app.test_client()
        _login(volunteer_client, volunteer_user)
        page = volunteer_client.get('/volunteer/my-qr')
        assert page.status_code == 200
        assert b'My Volunteer QR Code' in page.data
        first = volunteer_client.post('/volunteer/my-qr/generate')
        assert first.status_code == 200
        assert b'data:image/png;base64,' in first.data
        assert b'15 minutes' in first.data
        first_token = VolunteerQrToken.query.filter_by(
            volunteer_id=volunteer_user.id
        ).one()
        assert len(first_token.token_hash) == 64
        assert first_token.expires_at - first_token.created_at == timedelta(minutes=15)

        second = volunteer_client.post('/volunteer/my-qr/generate')
        assert second.status_code == 200
        tokens = VolunteerQrToken.query.filter_by(
            volunteer_id=volunteer_user.id
        ).order_by(VolunteerQrToken.id).all()
        assert len(tokens) == 2
        assert tokens[0].revoked_at is not None
        assert tokens[1].revoked_at is None

        revoked = volunteer_client.post('/volunteer/my-qr/revoke')
        assert revoked.status_code == 302
        db.session.refresh(tokens[1])
        assert tokens[1].revoked_at is not None


def test_organizer_dashboard_history_csv_and_admin_correction_are_audited(
    app, organizer_user, volunteer_user, admin_user,
):
    with app.app_context():
        event = _event(organizer_user)
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Welcome desk',
            confirmed=1,
        )
        db.session.add(assignment)
        db.session.commit()
        organizer_client = app.test_client()
        _login(organizer_client, organizer_user)
        dashboard = organizer_client.get('/organizer/dashboard')
        attendance_page = organizer_client.get(
            f'/organizer/events/{event.id}/attendance'
        )
        assert b'Event-wise attendance history' in dashboard.data
        assert b'Total required' in dashboard.data
        assert b'Attendance Management' in dashboard.data
        assert attendance_page.status_code == 200
        assert b'Generate Event QR Code' in attendance_page.data
        assert b'Scan Volunteer QR' in attendance_page.data
        assert b'Export Attendance CSV' in attendance_page.data
        assert b'Present volunteers' in attendance_page.data
        assert b'Absent volunteers' in attendance_page.data

        admin_client = app.test_client()
        _login(admin_client, admin_user)
        admin_page = admin_client.get(f'/admin/events/{event.id}/attendance')
        assert admin_page.status_code == 200
        corrected = admin_client.post(
            f'/admin/attendance/{assignment.id}/Absent',
            follow_redirects=True,
        )
        assert corrected.status_code == 200
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        assert record.status == 'Absent'
        assert record.recorded_by == admin_user.id
        audit = AttendanceAudit.query.filter_by(
            assignment_id=assignment.id
        ).one()
        assert audit.action == 'admin_correction'
        assert audit.previous_status is None
        assert audit.new_status == 'Absent'
        assert audit.changed_by == admin_user.id

        _login(organizer_client, organizer_user)
        csv_export = organizer_client.get(
            f'/organizer/events/{event.id}/reports.csv'
        )
        assert csv_export.status_code == 200
        assert b'Attendance percentage' in csv_export.data
        history = app.test_client()
        _login(history, volunteer_user)
        volunteer_history = history.get('/volunteer/attendance')
        assert volunteer_history.status_code == 200
        assert b'Attendance History' in volunteer_history.data
        assert b'Asia/Kolkata' in volunteer_history.data


def test_scanner_routes_accept_normalized_volunteer_roles_without_granting_organizer_access(
    app, volunteer_user, organizer_user,
):
    with app.app_context():
        event = _event(organizer_user)
        volunteer_user.role = ' volunteer '
        db.session.commit()

        volunteer_client = app.test_client()
        login_response = volunteer_client.post(
            '/login',
            data={
                'email': volunteer_user.email,
                'password': 'volunteer123',
            },
            follow_redirects=True,
        )
        assert login_response.status_code == 200
        assert b'Scan Attendance' in login_response.data
        for path in (
            '/volunteer/scan-attendance',
            '/volunteer/my-qr',
            '/volunteer/attendance',
            '/volunteer/assignments',
        ):
            assert volunteer_client.get(path).status_code == 200
        assert volunteer_client.post(
            '/volunteer/my-qr/generate'
        ).status_code == 200

        for path in (
            f'/organizer/events/{event.id}/edit',
            f'/organizer/events/{event.id}/applications',
            f'/organizer/events/{event.id}/recommendations',
            f'/organizer/events/{event.id}/invitations',
            f'/organizer/events/{event.id}/attendance',
            f'/organizer/events/{event.id}/reports',
            f'/organizer/events/{event.id}/photo-verifications',
            f'/organizer/events/{event.id}/qr',
        ):
            assert volunteer_client.get(path).status_code == 403, path
        g.pop('_login_user', None)
        assert app.test_client().get('/volunteer/scan-attendance').status_code == 302


def test_normalized_organizer_can_scan_and_manage_only_owned_events(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        app.config['PUBLIC_BASE_URL'] = 'https://community.example.com'
        organizer_user.role = ' Organization '
        db.session.commit()
        owned_event = _event(organizer_user, title='Owned QR Event')
        other_organizer = User(
            name='Other Organizer',
            email='other-organizer-qr@example.com',
            role='Organizer',
            is_active=1,
        )
        other_organizer.set_password('organizer123')
        db.session.add(other_organizer)
        db.session.commit()
        other_event = _event(other_organizer, title='Other Organizer Event')
        volunteer_assignment = Assignment(
            event_id=owned_event.id,
            volunteer_id=volunteer_user.id,
            role='Helper',
            confirmed=1,
        )
        volunteer_token = 'organization-role-volunteer-token'
        db.session.add_all([
            volunteer_assignment,
            VolunteerQrToken(
                volunteer_id=volunteer_user.id,
                token_hash=_token_digest(volunteer_token),
                expires_at=_india_now_naive() + timedelta(minutes=5),
            ),
        ])
        db.session.commit()

        organizer_client = app.test_client()
        login_response = organizer_client.post(
            '/login',
            data={
                'account_type': 'Organizer',
                'email': organizer_user.email,
                'password': 'organizer123',
            },
            follow_redirects=True,
        )
        assert login_response.status_code == 200
        organizer_event_paths = (
            f'/organizer/events/{owned_event.id}/edit',
            f'/organizer/events/{owned_event.id}/applications',
            f'/organizer/events/{owned_event.id}/recommendations',
            f'/organizer/events/{owned_event.id}/invitations',
            f'/organizer/events/{owned_event.id}/attendance',
            f'/organizer/events/{owned_event.id}/reports',
            f'/organizer/events/{owned_event.id}/photo-verifications',
            f'/organizer/events/{owned_event.id}/qr',
            f'/organizer/events/{owned_event.id}/attendance/scan-volunteer',
        )
        for path in organizer_event_paths:
            assert organizer_client.get(path).status_code == 200, path
        scanned = organizer_client.post(
            f'/organizer/events/{owned_event.id}/attendance/scan',
            json={'token': volunteer_token},
        )
        assert scanned.status_code == 200
        assert scanned.json['ok'] is True
        assert Attendance.query.filter_by(
            assignment_id=volunteer_assignment.id
        ).one().status == 'Present'
        other_event_paths = (
            f'/organizer/events/{other_event.id}/edit',
            f'/organizer/events/{other_event.id}/applications',
            f'/organizer/events/{other_event.id}/recommendations',
            f'/organizer/events/{other_event.id}/invitations',
            f'/organizer/events/{other_event.id}/attendance',
            f'/organizer/events/{other_event.id}/reports',
            f'/organizer/events/{other_event.id}/photo-verifications',
            f'/organizer/events/{other_event.id}/qr',
            f'/organizer/events/{other_event.id}/attendance/scan-volunteer',
        )
        for path in other_event_paths:
            assert organizer_client.get(path).status_code == 403, path

        assert organizer_client.get('/volunteer/scan-attendance').status_code == 403
        g.pop('_login_user', None)
        anonymous_client = app.test_client()
        for path in organizer_event_paths:
            assert anonymous_client.get(path).status_code == 302, path


def test_generic_login_does_not_promote_unknown_roles_to_volunteers(
    app, volunteer_user,
):
    with app.app_context():
        volunteer_user.role = 'CommunityMember'
        db.session.commit()
        client = app.test_client()
        response = client.post(
            '/login',
            data={
                'email': volunteer_user.email,
                'password': 'volunteer123',
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b'unsupported role' in response.data.lower()
        assert client.get('/volunteer/scan-attendance').status_code == 302


def test_organization_role_can_view_photos_for_its_events_only(
    app, organizer_user, volunteer_user, tmp_path,
):
    with app.app_context():
        organizer_user.role = 'Organization'
        db.session.commit()
        own_event = _event(organizer_user, title='Owned Photo Review')
        other_organizer = User(
            name='Photo Event Owner',
            email='photo-owner@example.com',
            role='Organizer',
            is_active=1,
        )
        other_organizer.set_password('organizer123')
        db.session.add(other_organizer)
        db.session.commit()
        other_event = _event(other_organizer, title='Foreign Photo Review')
        db.session.add_all([
            VolunteerPhoto(
                user_id=volunteer_user.id,
                photo_path='volunteer-profile.jpg',
            ),
            PhotoVerification(
                event_id=own_event.id,
                volunteer_id=volunteer_user.id,
                live_photo_path='own-live.jpg',
            ),
            PhotoVerification(
                event_id=other_event.id,
                volunteer_id=volunteer_user.id,
                live_photo_path='foreign-live.jpg',
            ),
        ])
        db.session.commit()
        app.config['UPLOAD_FOLDER'] = str(tmp_path)
        for filename in ('volunteer-profile.jpg', 'own-live.jpg', 'foreign-live.jpg'):
            (tmp_path / filename).write_bytes(b'test image bytes')

        client = app.test_client()
        _login(client, organizer_user)
        for filename, expected_status in (
            ('volunteer-profile.jpg', 200),
            ('own-live.jpg', 200),
            ('foreign-live.jpg', 404),
        ):
            response = client.get(f'/private-photos/{filename}')
            assert response.status_code == expected_status
            response.close()


def test_event_qr_scan_honors_csrf_header_from_scanner_page(
    app, organizer_user, volunteer_user, monkeypatch,
):
    with app.app_context():
        monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
        event = _event(organizer_user, title='CSRF Scanner Event')
        assignment = Assignment(
            event_id=event.id,
            volunteer_id=volunteer_user.id,
            role='Helper',
            confirmed=1,
        )
        token = 'csrf-protected-event-token'
        db.session.add_all([
            assignment,
            EventQrToken(
                event_id=event.id,
                token_hash=_token_digest(token),
                expires_at=_india_now_naive() + timedelta(hours=1),
            ),
        ])
        db.session.commit()

        volunteer_client = app.test_client()
        _login(volunteer_client, volunteer_user)
        page = volunteer_client.get('/volunteer/scan-attendance')
        csrf_match = re.search(rb'data-csrf="([^"]+)"', page.data)
        assert page.status_code == 200
        assert csrf_match
        checkin_path = f'/events/{event.id}/check-in/{token}'
        scanner_header = {'X-Requested-With': 'XMLHttpRequest'}
        rejected = volunteer_client.post(checkin_path, headers=scanner_header)
        assert rejected.status_code == 400

        scanner_header['X-CSRFToken'] = csrf_match.group(1).decode('ascii')
        accepted = volunteer_client.post(
            checkin_path,
            json={'latitude': 0, 'longitude': 0},
            headers=scanner_header,
        )
        assert accepted.status_code == 200
        assert accepted.json['ok'] is True
        assert accepted.json['action'] == 'check_in'
        assert Attendance.query.filter_by(assignment_id=assignment.id).one().status == 'Present'
