import math
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect, text

from app import (
    Assignment,
    Attendance,
    AttendanceAudit,
    Event,
    EventQrToken,
    User,
    _india_now_naive,
    _token_digest,
    db,
)
from migrate_geofenced_attendance import migrate_schema


EVENT_TOKEN = 'geofence-event-token'
EARTH_RADIUS_M = 6_371_000


def _login(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def _attendance_setup(app, organizer, volunteer, radius=200, configured=True):
    start = datetime.now() + timedelta(days=1)
    event = Event(
        title='GPS Attendance Event',
        description='Test event for location-verified attendance.',
        location='Community Hall',
        date=start,
        start_time=start,
        end_time=start + timedelta(hours=2),
        volunteer_count=1,
        status='Active',
        organizer_id=organizer.id,
        gps_latitude=0 if configured else None,
        gps_longitude=0 if configured else None,
        attendance_radius_m=radius,
    )
    db.session.add(event)
    db.session.flush()
    assignment = Assignment(
        event_id=event.id,
        volunteer_id=volunteer.id,
        role='Volunteer',
        confirmed=1,
    )
    db.session.add_all([
        assignment,
        EventQrToken(
            event_id=event.id,
            token_hash=_token_digest(EVENT_TOKEN),
            expires_at=_india_now_naive() + timedelta(hours=1),
        ),
    ])
    db.session.commit()
    client = app.test_client()
    _login(client, volunteer)
    return event, assignment, client, f'/events/{event.id}/check-in/{EVENT_TOKEN}'


def _longitude_for_distance(distance_m):
    return math.degrees(distance_m / EARTH_RADIUS_M)


def _post_location(client, path, distance_m=0, action=None, **overrides):
    payload = {
        'latitude': 0,
        'longitude': _longitude_for_distance(distance_m),
    }
    if action is not None:
        payload['action'] = action
    payload.update(overrides)
    return client.post(path, json=payload)


@pytest.mark.parametrize(
    ('distance_m', 'radius_m', 'accepted'),
    [
        (50, 100, True),
        (150, 200, True),
        (300, 200, False),
        (150, 100, False),
        (450, 500, True),
    ],
)
def test_haversine_radius_boundary_cases(
    app, organizer_user, volunteer_user, distance_m, radius_m, accepted,
):
    with app.app_context():
        event, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user, radius=radius_m
        )

        response = _post_location(client, path, distance_m=distance_m)

        assert response.status_code == (200 if accepted else 403)
        assert response.json['ok'] is accepted
        assert abs(response.json['distance_meters'] - distance_m) < 0.1
        assert (Attendance.query.filter_by(assignment_id=assignment.id).count() == 1) is accepted


def test_checkin_and_checkout_validate_independent_current_locations(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user, radius=200
        )

        checkin = _post_location(client, path, distance_m=40)
        outside_checkout = _post_location(
            client, path, distance_m=300, action='check_out'
        )
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        assert checkin.status_code == 200
        assert checkin.json['action'] == 'check_in'
        assert outside_checkout.status_code == 403
        assert record.check_in_at is not None
        assert record.check_out_at is None

        checkout = _post_location(
            client, path, distance_m=100, action='check_out'
        )
        db.session.refresh(record)
        assert checkout.status_code == 200
        assert checkout.json['action'] == 'check_out'
        assert record.check_out_at is not None
        assert record.check_out_at >= record.check_in_at
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 1
        assert AttendanceAudit.query.filter_by(
            assignment_id=assignment.id, action='event_qr_checkout'
        ).count() == 1


def test_duplicate_checkin_and_checkout_are_rejected(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )

        first_checkin = _post_location(client, path)
        duplicate_checkin = _post_location(client, path, action='check_in')
        first_checkout = _post_location(client, path, action='check_out')
        duplicate_checkout = _post_location(client, path, action='check_out')

        assert first_checkin.status_code == 200
        assert duplicate_checkin.status_code == 409
        assert first_checkout.status_code == 200
        assert duplicate_checkout.status_code == 409
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 1
        assert AttendanceAudit.query.filter_by(
            assignment_id=assignment.id, action='event_qr'
        ).count() == 1
        assert AttendanceAudit.query.filter_by(
            assignment_id=assignment.id, action='event_qr_checkout'
        ).count() == 1


def test_checkout_requires_attendance_to_remain_present(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )
        assert _post_location(client, path).status_code == 200
        record = Attendance.query.filter_by(assignment_id=assignment.id).one()
        record.status = 'Absent'
        db.session.commit()

        response = _post_location(client, path, action='check_out')

        assert response.status_code == 409
        assert response.json['message'] == 'Check-out requires a Present attendance status.'
        assert record.check_out_at is None


@pytest.mark.parametrize(
    'coordinates',
    [
        {'latitude': 91, 'longitude': 0},
        {'latitude': 0, 'longitude': 181},
        {'latitude': float('nan'), 'longitude': 0},
        {'latitude': True, 'longitude': 0},
        {'latitude': '0', 'longitude': '0'},
    ],
)
def test_invalid_coordinates_are_rejected(
    app, organizer_user, volunteer_user, coordinates,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )

        response = client.post(path, json=coordinates)

        assert response.status_code == 400
        assert response.json['ok'] is False
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 0


def test_missing_event_gps_configuration_blocks_qr_attendance(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user, configured=False
        )

        response = _post_location(client, path)

        assert response.status_code == 409
        assert b'GPS location and attendance radius configured' in response.data
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 0


def test_invalid_qr_token_is_rejected(app, organizer_user, volunteer_user):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )

        response = _post_location(client, path.replace(EVENT_TOKEN, 'invalid-token'))

        assert response.status_code == 410
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 0


def test_unassigned_volunteer_cannot_use_an_event_qr(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, _, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )
        unauthorized = User(
            name='Unassigned Volunteer',
            email='gps-unassigned@example.test',
            role='Volunteer',
            is_active=1,
        )
        unauthorized.set_password('volunteer123')
        db.session.add(unauthorized)
        db.session.commit()
        client = app.test_client()
        _login(client, unauthorized)

        response = _post_location(client, path)

        assert response.status_code == 403
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 0


def test_direct_api_request_cannot_skip_server_location_validation(
    app, organizer_user, volunteer_user,
):
    with app.app_context():
        _, assignment, client, path = _attendance_setup(
            app, organizer_user, volunteer_user
        )

        missing_location = client.post(path, json={'verified': True, 'distance_meters': 0})
        forged_distance = _post_location(
            client, path, distance_m=300, verified=True, distance_meters=0
        )

        assert missing_location.status_code == 400
        assert forged_distance.status_code == 403
        assert forged_distance.json['distance_meters'] == 300
        assert Attendance.query.filter_by(assignment_id=assignment.id).count() == 0


def test_organizer_event_form_saves_gps_coordinates_and_radius(
    app, client, organizer_user,
):
    with app.app_context():
        _login(client, organizer_user)
        start = datetime.now() + timedelta(days=10)
        response = client.post('/organizer/events/create', data={
            'title': 'Geofenced Event',
            'description': 'A test event with GPS configuration.',
            'location': 'Community Hall',
            'gps_latitude': '12.9716',
            'gps_longitude': '77.5946',
            'attendance_radius_m': '200',
            'date': start.strftime('%Y-%m-%dT%H:%M'),
            'start_time': start.strftime('%Y-%m-%dT%H:%M'),
            'end_time': (start + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'volunteer_count': '1',
            'required_skills': '',
            'tasks': '',
        })

        event = Event.query.filter_by(title='Geofenced Event').one()
        assert response.status_code == 302
        assert float(event.gps_latitude) == pytest.approx(12.9716)
        assert float(event.gps_longitude) == pytest.approx(77.5946)
        assert event.attendance_radius_m == 200


def test_geofence_migration_adds_columns_to_existing_schema_idempotently():
    engine = create_engine('sqlite://')
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE events (id INTEGER PRIMARY KEY)'))
        connection.execute(text('CREATE TABLE attendance (id INTEGER PRIMARY KEY)'))

        migrate_schema(connection)
        migrate_schema(connection)

        event_columns = {
            column['name'] for column in inspect(connection).get_columns('events')
        }
        attendance_columns = {
            column['name']
            for column in inspect(connection).get_columns('attendance')
        }
        assert {'gps_latitude', 'gps_longitude', 'attendance_radius_m'} <= event_columns
        assert {'check_in_at', 'check_out_at'} <= attendance_columns
    engine.dispose()
