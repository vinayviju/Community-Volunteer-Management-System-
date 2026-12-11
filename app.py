from flask import Flask, jsonify, render_template, redirect, url_for, flash, request, abort, Response, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFProtect, generate_csrf
from wtforms import FileField, StringField, PasswordField, SubmitField, SelectField, SelectChoice, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, ValidationError, Length, Optional
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo
import base64
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from email_validator import EmailNotValidError, validate_email
from io import BytesIO
from urllib.parse import urljoin, urlsplit
import hashlib
import ipaddress
import json
import math
import os
import secrets
import smtplib
import csv
import io
import qrcode
from itsdangerous import URLSafeSerializer
from PIL import Image, UnidentifiedImageError
from PIL.Image import DecompressionBombError
from sqlalchemy import and_, or_
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from config import Config
from forms import EventForm
from smart_matching import score_volunteer, skill_matches

app = Flask(__name__)
app.config.from_object(Config)
app.logger.setLevel('INFO')

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
csrf = CSRFProtect(app)
app.jinja_env.globals['csrf_token'] = generate_csrf


def _now_naive():
    return datetime.now()


def _india_now_naive():
    return datetime.now(ZoneInfo('Asia/Kolkata')).replace(tzinfo=None)


def _utc_now_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@app.template_filter('india_datetime')
def _format_india_datetime(value, format_string='%d %b %Y Ã‚Â· %I:%M:%S %p'):
    if value is None:
        return 'Ã¢â‚¬â€'
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo('Asia/Kolkata')).strftime(format_string)


def _india_iso(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo('Asia/Kolkata')).isoformat()


def _safe_redirect_target(target):
    if not target:
        return None
    reference = urlsplit(request.host_url)
    destination = urlsplit(urljoin(request.host_url, target))
    if destination.scheme in ('http', 'https') and destination.netloc == reference.netloc:
        return target
    return None


# Models
class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20))
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # Admin, Organizer, Volunteer
    is_active = db.Column(db.Integer, default=1)  # 1=active, 0=inactive
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships
    volunteer_profile = db.relationship('VolunteerProfile', backref='user', uselist=False)
    organizer_profile = db.relationship('OrganizerProfile', backref='user', uselist=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


def _role_key(role):
    key = role.strip().casefold() if isinstance(role, str) else ''
    return 'organizer' if key == 'organization' else key


def _user_has_role(user, expected_role):
    return _role_key(user.role) == _role_key(expected_role)


class VolunteerProfile(db.Model):
    __tablename__ = 'volunteer_profiles'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    address = db.Column(db.String(200))
    skills = db.Column(db.Text)
    experience = db.Column(db.Text)
    availability = db.Column(db.String(100))

class OrganizerProfile(db.Model):
    __tablename__ = 'organizer_profiles'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    organization_name = db.Column(db.String(150))
    organization_description = db.Column(db.Text)
    contact_information = db.Column(db.String(200))

# Placeholder Event model for dashboards
class Event(db.Model):
    __tablename__ = 'events'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)
    location = db.Column(db.String(200))
    gps_latitude = db.Column(db.Numeric(10, 7))
    gps_longitude = db.Column(db.Numeric(10, 7))
    attendance_radius_m = db.Column(db.Integer)
    required_skills = db.Column(db.Text)
    volunteer_count = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='Active')  # Active, Completed, Cancelled
    organizer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    volunteers_filled_at = db.Column(db.DateTime)
    filled_notification_sent_at = db.Column(db.DateTime)
    backup_notification_sent_at = db.Column(db.DateTime)


class Application(db.Model):
    __tablename__ = 'applications'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='Pending')  # Pending, Accepted, Rejected, Withdrawn
    applied_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Assignment(db.Model):
    __tablename__ = 'assignments'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    role = db.Column(db.String(100))
    assigned_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    confirmed = db.Column(db.Integer, default=0)  # 0 = pending confirmation, 1 = confirmed


class Attendance(db.Model):
    __tablename__ = 'attendance'
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignments.id'), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False)  # Present, Absent
    recorded_at = db.Column(db.DateTime, default=_utc_now_naive, nullable=False)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    check_in_at = db.Column(db.DateTime)
    check_out_at = db.Column(db.DateTime)


class AttendanceAudit(db.Model):
    __tablename__ = 'attendance_audit'
    id = db.Column(db.Integer, primary_key=True)
    attendance_id = db.Column(db.Integer, db.ForeignKey('attendance.id'), nullable=False, index=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignments.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    changed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.String(30), nullable=False)
    previous_status = db.Column(db.String(20))
    new_status = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_utc_now_naive)


class PlatformSettings(db.Model):
    __tablename__ = 'platform_settings'
    id = db.Column(db.Integer, primary_key=True)
    platform_name = db.Column(db.String(100), nullable=False, default='CVMS')
    support_email = db.Column(db.String(120))
    contact_phone = db.Column(db.String(30))
    about_text = db.Column(db.Text)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class EventTask(db.Model):
    __tablename__ = 'event_tasks'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    required_skill = db.Column(db.String(100))
    positions = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class AssignmentProposal(db.Model):
    __tablename__ = 'assignment_proposals'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    task_name = db.Column(db.String(150), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='Proposed')
    __table_args__ = (db.UniqueConstraint('event_id', 'volunteer_id', name='uq_proposal_event_volunteer'),)


class EventInvitation(db.Model):
    __tablename__ = 'event_invitations'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignments.id'))
    task_name = db.Column(db.String(150))
    rank = db.Column(db.Integer, nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default='Queued')
    match_score = db.Column(db.Float)
    score_breakdown = db.Column(db.Text)
    sent_at = db.Column(db.DateTime)
    dispatch_started_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime)
    delivery_status = db.Column(db.String(20), nullable=False, default='Not sent')
    delivery_attempts = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    next_attempt_at = db.Column(db.DateTime)
    last_delivery_error = db.Column(db.String(200))
    token_nonce = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=_now_naive)
    responded_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint('event_id', 'volunteer_id', name='uq_invitation_event_volunteer'),)


class EventQrToken(db.Model):
    __tablename__ = 'event_qr_tokens'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_india_now_naive)
    revoked_at = db.Column(db.DateTime)


class VolunteerQrToken(db.Model):
    __tablename__ = 'volunteer_qr_tokens'
    id = db.Column(db.Integer, primary_key=True)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_india_now_naive)
    revoked_at = db.Column(db.DateTime)


class PhotoVerification(db.Model):
    __tablename__ = 'photo_verifications'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False, index=True)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    live_photo_path = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='Pending')
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=_now_naive)


class VolunteerPhoto(db.Model):
    __tablename__ = 'volunteer_photos'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    photo_path = db.Column(db.String(255), nullable=False)
    verification_consent = db.Column(db.Boolean, nullable=False, default=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now_naive, onupdate=_now_naive)


@app.context_processor
def inject_platform_settings():
    settings = db.session.get(PlatformSettings, 1)
    return {'platform_settings': settings, 'platform_name': settings.platform_name if settings else 'CVMS'}

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def _token_digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _validated_coordinate(value, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    coordinate = float(value)
    if not math.isfinite(coordinate) or not minimum <= coordinate <= maximum:
        return None
    return coordinate


def _event_geofence(event):
    try:
        latitude = float(event.gps_latitude)
        longitude = float(event.gps_longitude)
    except (TypeError, ValueError, OverflowError):
        return None
    radius = event.attendance_radius_m
    if (
        not math.isfinite(latitude)
        or not -90 <= latitude <= 90
        or not math.isfinite(longitude)
        or not -180 <= longitude <= 180
        or radius not in (100, 200, 500)
    ):
        return None
    return latitude, longitude, radius


def _haversine_distance_meters(latitude1, longitude1, latitude2, longitude2):
    earth_radius_m = 6_371_000
    latitude_delta = math.radians(latitude2 - latitude1)
    longitude_delta = math.radians(longitude2 - longitude1)
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(math.radians(latitude1))
        * math.cos(math.radians(latitude2))
        * math.sin(longitude_delta / 2) ** 2
    )
    central_angle = 2 * math.asin(math.sqrt(min(1.0, max(0.0, haversine))))
    return earth_radius_m * central_angle


def _safe_database_target(url):
    driver = url.drivername.split('+', 1)[0]
    host = url.host or 'local'
    database = url.database or '(default)'
    if driver == 'sqlite' and database not in ('', ':memory:'):
        database = os.path.basename(database)
    return driver, host, database


def _database_urls_match(configured_url, engine_url):
    identity_fields = (
        'drivername', 'username', 'password', 'host', 'port', 'database',
    )
    if any(
        getattr(configured_url, field) != getattr(engine_url, field)
        for field in identity_fields
    ):
        return False
    configured_query = dict(configured_url.query)
    engine_query = dict(engine_url.query)
    if configured_url.drivername.startswith('mysql'):
        configured_query.pop('charset', None)
        engine_query.pop('charset', None)
    return configured_query == engine_query


def _invitation_token(invitation):
    if not invitation.token_nonce:
        invitation.token_nonce = secrets.token_urlsafe(24)
    serializer = URLSafeSerializer(
        app.config['SECRET_KEY'],
        salt='community-volunteer-invitation',
    )
    token = serializer.dumps({
        'invitation_id': invitation.id,
        'nonce': invitation.token_nonce,
    })
    invitation.token_hash = _token_digest(token)
    return token


def _smtp_response_code(error):
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        response_codes = [
            response[0]
            for response in error.recipients.values()
            if isinstance(response, tuple)
            and response
            and isinstance(response[0], int)
        ]
        return response_codes[0] if response_codes else None
    if isinstance(error, smtplib.SMTPResponseException):
        code = getattr(error, 'smtp_code', None)
        return code if isinstance(code, int) else None
    return None


def _safe_delivery_error(error):
    response_code = _smtp_response_code(error)
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return (
            f'SMTP authentication failed (code {response_code}).'
            if response_code else 'SMTP authentication failed.'
        )
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return (
            f'SMTP rejected the recipient (code {response_code}).'
            if response_code else 'SMTP rejected the recipient.'
        )
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return 'SMTP server disconnected.'
    if isinstance(error, (TimeoutError,)):
        return 'SMTP connection timed out.'
    if response_code:
        return f'SMTP server rejected the message (code {response_code}).'
    if isinstance(error, OSError):
        return f'SMTP connection failed ({type(error).__name__}).'
    return 'SMTP delivery failed ({0}).'.format(type(error).__name__)


def _valid_mail_address(value):
    address = parseaddr(value or '')[1]
    if not address or address.count('@') != 1:
        return False
    if '\r' in (value or '') or '\n' in (value or ''):
        return False
    try:
        validate_email(address, check_deliverability=False)
    except EmailNotValidError:
        return False
    return True


def _valid_invitation_base_url(value):
    try:
        parsed_url = urlsplit(value or '')
        hostname = parsed_url.hostname
    except ValueError:
        return False
    if (
        not hostname
        or parsed_url.username
        or parsed_url.password
        or parsed_url.query
        or parsed_url.fragment
        or hostname.lower() in ('localhost',)
    ):
        return False
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address and (
        address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    ):
        return False
    if parsed_url.scheme == 'https':
        return True
    return bool(
        parsed_url.scheme == 'http'
        and address
        and address.is_private
    )


def _send_registration_confirmation(user):
    host = app.config.get('SMTP_HOST')
    sender = app.config.get('SMTP_SENDER')
    recipient = user.email or ''
    if not host or not sender:
        app.logger.error(
            'Registration confirmation not sent for user %s: SMTP configuration is incomplete',
            user.id,
        )
        return False
    if (
        not _valid_mail_address(sender)
        or not _valid_mail_address(recipient)
        or '\r' in sender or '\n' in sender
        or '\r' in recipient or '\n' in recipient
    ):
        app.logger.error(
            'Registration confirmation not sent for user %s: sender or recipient is invalid',
            user.id,
        )
        return False

    message = EmailMessage()
    message['Subject'] = 'Volunteer registration confirmation'
    message['From'] = sender
    message['To'] = recipient
    registered_at = (
        user.created_at.strftime('%Y-%m-%d %H:%M UTC')
        if user.created_at else 'Not available'
    )
    message.set_content(
        f'Hello {user.name},\n\n'
        'Your volunteer registration is confirmed.\n\n'
        f'Name: {user.name}\n'
        f'Registered email: {recipient}\n'
        'Account type: Volunteer\n'
        f'Registration date: {registered_at}\n\n'
        'You can now sign in to your Community Volunteer Management System account.'
    )
    try:
        with smtplib.SMTP(host, app.config.get('SMTP_PORT', 587), timeout=10) as smtp:
            if app.config.get('SMTP_USE_TLS', True):
                smtp.starttls()
            username = app.config.get('SMTP_USERNAME')
            if username:
                smtp.login(username, app.config.get('SMTP_PASSWORD') or '')
            refused_recipients = smtp.send_message(message)
            if refused_recipients:
                raise smtplib.SMTPRecipientsRefused(refused_recipients)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        safe_error = _safe_delivery_error(exc)
        app.logger.error(
            'Registration confirmation SMTP submission failed user_id=%s safe_error=%s',
            user.id,
            safe_error,
        )
        return False
    app.logger.info(
        'Registration confirmation SMTP submission accepted user_id=%s inbox_delivery_confirmed=false',
        user.id,
    )
    return True


def _invitation_mail_diagnostic(volunteer):
    sender = app.config.get('SMTP_SENDER') or ''
    recipient = volunteer.email or ''
    username = app.config.get('SMTP_USERNAME')
    password = app.config.get('SMTP_PASSWORD')
    if username and password:
        authentication = 'Configured'
    elif username or password:
        authentication = 'Incomplete'
    else:
        authentication = 'Not configured'
    base_url = app.config.get('PUBLIC_BASE_URL') or ''
    return {
        'recipient': recipient,
        'recipient_valid': _valid_mail_address(recipient),
        'sender': sender,
        'sender_valid': _valid_mail_address(sender),
        'smtp_host_configured': bool(app.config.get('SMTP_HOST')),
        'smtp_port': app.config.get('SMTP_PORT', 587),
        'smtp_tls_enabled': bool(app.config.get('SMTP_USE_TLS', True)),
        'smtp_authentication': authentication,
        'public_base_url_valid': _valid_invitation_email_base_url(base_url),
    }


def _event_interval(event):
    start = event.start_time or event.date
    end = event.end_time or (start + timedelta(hours=2) if start else None)
    return start, end


def _has_schedule_conflict(volunteer_id, event):
    start, end = _event_interval(event)
    if not start or not end:
        return True
    assignments = db.session.query(Assignment, Event).join(
        Event, Assignment.event_id == Event.id
    ).filter(
        Assignment.volunteer_id == volunteer_id,
        Assignment.confirmed != -1,
        Event.id != event.id,
        Event.status == 'Active',
    ).all()
    for assignment, other_event in assignments:
        other_start, other_end = _event_interval(other_event)
        if other_start and other_end and start < other_end and other_start < end:
            return True
    return False


def _private_upload(field_name='profile_photo'):
    upload = request.files.get(field_name)
    if not upload or not upload.filename:
        return None
    if request.content_length and request.content_length > 5 * 1024 * 1024:
        raise ValueError('Photo uploads must be 5 MB or smaller.')
    extension = os.path.splitext(secure_filename(upload.filename))[1].lower()
    if extension not in ('.jpg', '.jpeg', '.png', '.webp'):
        raise ValueError('Upload a JPG, PNG, or WebP image.')
    try:
        image = Image.open(upload.stream)
        if image.format not in ('JPEG', 'PNG', 'WEBP'):
            raise ValueError('Upload a valid JPG, PNG, or WebP image.')
        image.verify()
        upload.stream.seek(0)
        image = Image.open(upload.stream).convert('RGB')
        if image.width * image.height > 20_000_000:
            raise ValueError('Photo dimensions are too large.')
    except (UnidentifiedImageError, DecompressionBombError, OSError) as exc:
        raise ValueError('The uploaded file is not a valid image.') from exc
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    stored_name = secrets.token_hex(24) + '.jpg'
    image.save(os.path.join(app.config['UPLOAD_FOLDER'], stored_name), format='JPEG', quality=88, optimize=True)
    return stored_name


def _valid_invitation_email_base_url(value):
    if _valid_invitation_base_url(value):
        return True

    if app.testing or not app.config.get('ALLOW_LOCAL_INVITATION_URLS', False):
        return False

    try:
        parsed = urlsplit(value or '')
        return (
            parsed.scheme == 'http'
            and parsed.hostname == '127.0.0.1'
            and parsed.port == 5000
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False

def _send_invitation(invitation, token, expiration_at=None):
    host = app.config.get('SMTP_HOST')
    sender = app.config.get('SMTP_SENDER')
    public_base_url = app.config.get('PUBLIC_BASE_URL')
    if not host or not sender:
        invitation.delivery_status = 'Not configured'
        invitation.last_delivery_error = 'SMTP configuration is incomplete.'
        app.logger.error('Invitation %s not sent: SMTP configuration is incomplete', invitation.id)
        return False
    if not public_base_url:
        invitation.delivery_status = 'Not configured'
        invitation.last_delivery_error = 'PUBLIC_BASE_URL is not configured.'
        app.logger.error('Invitation %s not sent: PUBLIC_BASE_URL is not configured', invitation.id)
        return False
    event = db.session.get(Event, invitation.event_id)
    volunteer = db.session.get(User, invitation.volunteer_id)
    if not event or not volunteer:
        invitation.delivery_status = 'Failed'
        invitation.last_delivery_error = 'Invitation event or volunteer is missing.'
        app.logger.error('Invitation %s not sent: event or volunteer is missing', invitation.id)
        return False
    recipient = volunteer.email or ''
    try:
        parsed_base_url = urlsplit(public_base_url)
    except ValueError:
        parsed_base_url = None
    if (
        not _valid_mail_address(sender)
        or not _valid_mail_address(recipient)
        or '\r' in sender or '\n' in sender
        or '\r' in recipient or '\n' in recipient
        or not _valid_invitation_email_base_url(public_base_url)
    ):
        invitation.delivery_status = 'Failed'
        invitation.last_delivery_error = 'Sender, recipient, or invitation base URL is invalid.'
        app.logger.error('Invitation %s not sent: invalid mail address or invitation base URL', invitation.id)
        return False
    invite_url = urljoin(
        public_base_url.rstrip('/') + '/',
        url_for('invitation_response', token=token).lstrip('/'),
    )
    message = EmailMessage()
    safe_title = ' '.join(event.title.replace('\r', ' ').replace('\n', ' ').split())
    message['Subject'] = 'Volunteer invitation: ' + safe_title
    message['From'] = sender
    message['To'] = volunteer.email
    message['Message-ID'] = make_msgid()
    start = event.start_time or event.date
    expiry_notice = (
        f'This invitation expires at {expiration_at.strftime("%Y-%m-%d %H:%M:%S")} '
        'application time. Sending another copy does not extend this deadline.\n\n'
        if expiration_at
        else 'This invitation expires 8 hours after it is sent.\n\n'
    )
    message.set_content(
        f"Hello {volunteer.name},\n\n"
        f"You are invited to volunteer for {event.title}.\n"
        f"Date: {event.date.strftime('%Y-%m-%d %H:%M') if event.date else 'To be announced'}\n"
        f"Time: {start.strftime('%H:%M') if start else 'To be announced'}"
        f" - {event.end_time.strftime('%H:%M') if event.end_time else 'To be announced'}\n"
        f"Location: {event.location or 'To be announced'}\nTask: {invitation.task_name or 'Volunteer'}\n\n"
        f'{expiry_notice}'
        f"Review and accept or decline securely here: {invite_url}\n"
    )
    try:
        with smtplib.SMTP(host, app.config.get('SMTP_PORT', 587), timeout=10) as smtp:
            if app.config.get('SMTP_USE_TLS', True):
                smtp.starttls()
            username = app.config.get('SMTP_USERNAME')
            if username:
                smtp.login(username, app.config.get('SMTP_PASSWORD') or '')
            refused_recipients = smtp.send_message(message)
            if refused_recipients:
                raise smtplib.SMTPRecipientsRefused(refused_recipients)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        invitation.delivery_status = 'Failed'
        invitation.last_delivery_error = _safe_delivery_error(exc)
        app.logger.error(
            'Invitation SMTP submission failed invitation_id=%s message_id=%s safe_error=%s',
            invitation.id,
            message['Message-ID'],
            invitation.last_delivery_error,
        )
        return False
    invitation.delivery_status = 'Sent'
    invitation.last_delivery_error = None
    app.logger.info(
        'Invitation SMTP submission accepted invitation_id=%s message_id=%s inbox_delivery_confirmed=false',
        invitation.id,
        message['Message-ID'],
    )
    return True


def _volunteer_rankings(event):
    applications = {}
    for application in Application.query.filter_by(event_id=event.id).order_by(
        Application.applied_at.asc(), Application.id.asc()
    ).all():
        applications.setdefault(application.volunteer_id, application.applied_at)
    people = db.session.query(User, VolunteerProfile).outerjoin(
        VolunteerProfile, VolunteerProfile.user_id == User.id
    ).filter(User.role == 'Volunteer', User.is_active == 1).all()
    ranked = []
    for user, profile in people:
        attendance_rows = db.session.query(Attendance.status).join(
            Assignment, Attendance.assignment_id == Assignment.id
        ).join(User, Attendance.recorded_by == User.id).filter(
            Assignment.volunteer_id == user.id,
            User.role.in_(('Organizer', 'Admin')),
        ).all()
        total = len(attendance_rows)
        present = sum(status == 'Present' for (status,) in attendance_rows)
        score = score_volunteer(profile, event, attendance_total=total, attendance_present=present)
        conflict = _has_schedule_conflict(user.id, event)
        ranked.append({
            'user': user,
            'profile': profile,
            'score': score,
            'conflict': conflict,
            'eligible': score['available'] and not conflict,
            'application_time': _comparable_datetime(
                applications.get(user.id) or user.created_at
            ),
        })
    ranked.sort(key=lambda item: (
        -item['score']['score'],
        -item['score']['components']['skill'],
        item['application_time'],
        item['user'].id,
    ))
    return ranked


def _comparable_datetime(value):
    if value is None:
        return datetime.max
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _parse_event_tasks(text, volunteer_count):
    tasks = []
    for line in (text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split('|')]
        if len(parts) > 3 or not parts[0] or len(parts[0]) > 150:
            raise ValueError('Use one task per line: Task name | skill | positions.')
        skill = parts[1] if len(parts) > 1 else ''
        if len(skill) > 100:
            raise ValueError('Task skills must be 100 characters or fewer.')
        try:
            positions = int(parts[2]) if len(parts) > 2 and parts[2] else 1
        except ValueError as exc:
            raise ValueError('Task positions must be a whole number.') from exc
        if positions < 1:
            raise ValueError('Each task must have at least one position.')
        tasks.append({'name': parts[0], 'skill': skill, 'positions': positions})
    if not tasks and volunteer_count:
        tasks.append({'name': 'General volunteer', 'skill': '', 'positions': volunteer_count})
    if sum(task['positions'] for task in tasks) > volunteer_count:
        raise ValueError('The total task positions cannot exceed volunteers needed.')
    unallocated = volunteer_count - sum(task['positions'] for task in tasks)
    if unallocated:
        general_task = next(
            (task for task in tasks if task['name'].casefold() == 'general volunteer'),
            None,
        )
        if general_task:
            general_task['positions'] += unallocated
        else:
            tasks.append({
                'name': 'General volunteer',
                'skill': '',
                'positions': unallocated,
            })
    return tasks


def _attendance_metrics(event):
    assignments = Assignment.query.filter(
        Assignment.event_id == event.id,
        Assignment.confirmed != -1,
    ).all()
    attendance_by_assignment = {
        record.assignment_id: record
        for record in Attendance.query.join(Assignment).filter(
            Assignment.event_id == event.id,
            Assignment.confirmed != -1,
        ).all()
    }
    present = sum(record.status == 'Present' for record in attendance_by_assignment.values())
    absent = sum(record.status == 'Absent' for record in attendance_by_assignment.values())
    assigned = len(assignments)
    confirmed = sum(assignment.confirmed == 1 for assignment in assignments)
    required = max(0, event.volunteer_count or 0)
    task_rows = []

    def add_task_metrics(name, required_positions, task_assignments):
        task_attendance = [
            attendance_by_assignment[assignment.id]
            for assignment in task_assignments
            if assignment.id in attendance_by_assignment
        ]
        task_present = sum(record.status == 'Present' for record in task_attendance)
        task_absent = sum(record.status == 'Absent' for record in task_attendance)
        task_rows.append({
            'task': name,
            'required': required_positions,
            'assigned': len(task_assignments),
            'confirmed': sum(assignment.confirmed == 1 for assignment in task_assignments),
            'vacant': max(0, required_positions - len(task_assignments)),
            'present': task_present,
            'absent': task_absent,
            'attendance_percentage': (
                round(task_present * 100 / len(task_assignments))
                if task_assignments else 0
            ),
        })

    tasks = EventTask.query.filter_by(
        event_id=event.id, is_active=True
    ).order_by(EventTask.id).all()
    matched_assignments = set()
    if tasks:
        for task in tasks:
            task_assignments = [
                assignment for assignment in assignments
                if (assignment.role or 'General volunteer').strip().casefold()
                == task.name.strip().casefold()
            ]
            matched_assignments.update(assignment.id for assignment in task_assignments)
            add_task_metrics(task.name, max(0, task.positions or 0), task_assignments)

    untracked_assignments = [
        assignment for assignment in assignments
        if assignment.id not in matched_assignments
    ]
    if untracked_assignments:
        role_groups = {}
        for assignment in untracked_assignments:
            name = (assignment.role or 'General volunteer').strip() or 'General volunteer'
            role_groups.setdefault(name, []).append(assignment)
        for name, task_assignments in role_groups.items():
            add_task_metrics(name, len(task_assignments), task_assignments)
    elif not tasks and not task_rows:
        add_task_metrics('General volunteer', required, [])

    return {
        'required': required,
        'assigned': assigned,
        'confirmed': confirmed,
        'vacant': max(0, required - assigned),
        'present': present,
        'absent': absent,
        'attendance_percentage': round(present * 100 / assigned) if assigned else 0,
        'task_rows': task_rows,
    }


def _record_attendance(assignment, status, actor_id, action):
    now = _utc_now_naive()
    record = Attendance.query.filter_by(
        assignment_id=assignment.id
    ).with_for_update().first()
    previous_status = record.status if record else None
    if record:
        record.status = status
        record.recorded_by = actor_id
        record.recorded_at = now
    else:
        record = Attendance(
            assignment_id=assignment.id,
            status=status,
            recorded_by=actor_id,
            recorded_at=now,
        )
        db.session.add(record)
        db.session.flush()
    db.session.add(AttendanceAudit(
        attendance_id=record.id,
        assignment_id=assignment.id,
        event_id=assignment.event_id,
        volunteer_id=assignment.volunteer_id,
        changed_by=actor_id,
        action=action,
        previous_status=previous_status,
        new_status=status,
        created_at=now,
    ))
    return record


def _attendance_audit_rows(event_id):
    return db.session.query(AttendanceAudit, User).join(
        User, AttendanceAudit.changed_by == User.id
    ).filter(
        AttendanceAudit.event_id == event_id
    ).order_by(
        AttendanceAudit.created_at.desc(), AttendanceAudit.id.desc()
    ).limit(100).all()


INVITATION_EXPIRY = timedelta(hours=8)
INVITATION_DISPATCH_TIMEOUT = timedelta(minutes=15)
INVITATION_DELIVERY_MAX_ATTEMPTS = 5
INVITATION_DELIVERY_RETRY_BASE = timedelta(minutes=1)


def _lock_event(event_id):
    return Event.query.filter_by(id=event_id).with_for_update().populate_existing().first()


def _store_invitation_score(invitation, candidate):
    invitation.match_score = candidate['score']['score']
    invitation.score_breakdown = json.dumps({
        'components': candidate['score']['components'],
        'weights': candidate['score']['weights'],
    }, sort_keys=True)


def _ensure_ranked_invitation_pool(event):
    protected_assignments = {
        invitation.assignment_id
        for invitation in EventInvitation.query.filter(
            EventInvitation.event_id == event.id,
            EventInvitation.status.in_(('Sent', 'Dispatching', 'Accepted')),
            EventInvitation.assignment_id.isnot(None),
        ).all()
    }
    for assignment in Assignment.query.filter_by(
        event_id=event.id, confirmed=0
    ).all():
        if assignment.id not in protected_assignments:
            assignment.confirmed = -1
    rankings = [item for item in _volunteer_rankings(event) if item['eligible']]
    invitations = {
        invitation.volunteer_id: invitation
        for invitation in EventInvitation.query.filter_by(event_id=event.id).all()
    }
    for rank, candidate in enumerate(rankings, start=1):
        user = candidate['user']
        invitation = invitations.get(user.id)
        if invitation is None:
            assignment = Assignment.query.filter_by(
                event_id=event.id, volunteer_id=user.id
            ).first()
            status = 'Queued'
            assignment_id = None
            if assignment and assignment.confirmed == 1:
                status = 'Accepted'
                assignment_id = assignment.id
            else:
                if assignment and assignment.confirmed == 0:
                    assignment.confirmed = -1
                assignment = None
            token = secrets.token_urlsafe(32)
            invitation = EventInvitation(
                event_id=event.id,
                volunteer_id=user.id,
                assignment_id=assignment_id,
                rank=rank,
                token_hash=_token_digest(token),
                status=status,
                responded_at=_now_naive() if status == 'Accepted' else None,
            )
            db.session.add(invitation)
            db.session.flush()
            _store_invitation_score(invitation, candidate)
            invitations[user.id] = invitation
        elif invitation.status == 'Queued':
            invitation.rank = rank
            _store_invitation_score(invitation, candidate)
        elif invitation.status == 'Sent':
            if invitation.sent_at is None:
                invitation.sent_at = invitation.created_at
            invitation.expires_at = invitation.sent_at + INVITATION_EXPIRY
    return rankings


def _promote_queued_invitations(event):
    event = _lock_event(event.id)
    if not event or event.status != 'Active':
        return []
    capacity = max(0, event.volunteer_count or 0)
    active_assignments = Assignment.query.filter(
        Assignment.event_id == event.id,
        Assignment.confirmed != -1,
    ).all()
    vacancies = max(0, capacity - len(active_assignments))
    if vacancies == 0:
        return []
    tasks = EventTask.query.filter_by(
        event_id=event.id, is_active=True
    ).order_by(EventTask.id).all()
    task_vacancies = {
        task.name.casefold(): max(0, task.positions - sum(
            (assignment.role or '').strip().casefold() == task.name.strip().casefold()
            for assignment in active_assignments
        ))
        for task in tasks
    }
    configured_task_positions = sum(max(0, task.positions or 0) for task in tasks)
    configured_general_positions = sum(
        max(0, task.positions or 0)
        for task in tasks
        if task.name.strip().casefold() == 'general volunteer'
    )
    assigned_general_positions = sum(
        (assignment.role or '').strip().casefold() == 'general volunteer'
        for assignment in active_assignments
    )
    unallocated_general_assignments = max(
        0, assigned_general_positions - configured_general_positions
    )
    general_vacancies = max(
        0,
        capacity - configured_task_positions - unallocated_general_assignments,
    )
    queued = EventInvitation.query.filter_by(
        event_id=event.id, status='Queued'
    ).order_by(
        EventInvitation.rank.asc(), EventInvitation.id.asc()
    ).with_for_update().populate_existing().all()
    candidates = {
        candidate['user'].id: candidate
        for candidate in _volunteer_rankings(event)
    }
    dispatch_queue = []
    for invitation in queued:
        if vacancies <= 0:
            break
        candidate = candidates.get(invitation.volunteer_id)
        if not candidate or not candidate['eligible']:
            invitation.status = 'Ineligible'
            continue
        assignment = Assignment.query.filter_by(
            event_id=event.id, volunteer_id=invitation.volunteer_id
        ).first()
        if assignment and assignment.confirmed == 1:
            invitation.assignment_id = assignment.id
            invitation.status = 'Accepted'
            invitation.responded_at = invitation.responded_at or _now_naive()
            continue
        if assignment and assignment.confirmed != -1:
            invitation.status = 'Ineligible'
            continue
        task_name = invitation.task_name or 'General volunteer'
        use_unallocated_general_position = False
        if tasks:
            compatible_tasks = [
                task for task in tasks
                if task_vacancies.get(task.name.casefold(), 0) > 0
                and skill_matches(
                    candidate['profile'].skills if candidate['profile'] else '',
                    task.required_skill,
                )
            ]
            intended_task = next(
                (
                    task for task in compatible_tasks
                    if task.name.casefold() == task_name.strip().casefold()
                ),
                None,
            )
            if intended_task is None and compatible_tasks:
                intended_task = max(
                    compatible_tasks,
                    key=lambda task: (
                        task_vacancies[task.name.casefold()],
                        task.positions,
                        -task.id,
                    ),
                )
            if intended_task is None:
                if general_vacancies > 0:
                    task_name = 'General volunteer'
                    use_unallocated_general_position = True
                elif any(task_vacancies.values()):
                    invitation.status = 'Ineligible'
                    continue
                else:
                    continue
            else:
                task_name = intended_task.name
        if assignment is None:
            assignment = Assignment(
                event_id=event.id,
                volunteer_id=invitation.volunteer_id,
                role=task_name,
                confirmed=0,
            )
            db.session.add(assignment)
            db.session.flush()
        else:
            assignment.role = task_name
            assignment.confirmed = 0
        token = _invitation_token(invitation)
        invitation.task_name = task_name
        invitation.assignment_id = assignment.id
        invitation.status = 'Dispatching'
        invitation.dispatch_started_at = _now_naive()
        invitation.sent_at = None
        invitation.expires_at = None
        invitation.next_attempt_at = None
        invitation.delivery_status = 'Pending'
        invitation.last_delivery_error = None
        _store_invitation_score(invitation, candidate)
        dispatch_queue.append((invitation.id, token))
        vacancies -= 1
        if use_unallocated_general_position:
            general_vacancies -= 1
        elif tasks:
            task_vacancies[task_name.casefold()] -= 1
    return dispatch_queue


def _send_organizer_notice(event, notice_type):
    organizer = db.session.get(User, event.organizer_id)
    host = app.config.get('SMTP_HOST')
    sender = app.config.get('SMTP_SENDER')
    if not organizer or not host or not sender:
        return False
    message = EmailMessage()
    message['From'] = sender
    message['To'] = organizer.email
    if notice_type == 'filled':
        message['Subject'] = f'Volunteer positions filled: {event.title}'
        message.set_content(
            f'All {event.volunteer_count} volunteer positions for "{event.title}" are confirmed.'
        )
    else:
        confirmed = Assignment.query.filter_by(
            event_id=event.id, confirmed=1
        ).count()
        message['Subject'] = f'No eligible backups remain: {event.title}'
        message.set_content(
            f'No eligible backup volunteers remain for "{event.title}". '
            f'{confirmed} of {event.volunteer_count} positions are confirmed.'
        )
    try:
        with smtplib.SMTP(host, app.config.get('SMTP_PORT', 587), timeout=10) as smtp:
            if app.config.get('SMTP_USE_TLS', True):
                smtp.starttls()
            username = app.config.get('SMTP_USERNAME')
            if username:
                smtp.login(username, app.config.get('SMTP_PASSWORD') or '')
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        app.logger.exception(
            'Organizer notification delivery failed for event %s (%s)',
            event.id, notice_type,
        )
        return False
    return True


def _send_organizer_response_notice(event, invitation, action):
    organizer = db.session.get(User, event.organizer_id)
    volunteer = db.session.get(User, invitation.volunteer_id)
    host = app.config.get('SMTP_HOST')
    sender = app.config.get('SMTP_SENDER')
    if (
        not organizer or not volunteer or not host
        or not _valid_mail_address(sender)
        or not _valid_mail_address(organizer.email)
    ):
        app.logger.error(
            'Invitation response notification not sent invitation_id=%s: '
            'organizer or SMTP configuration is invalid',
            invitation.id,
        )
        return False
    response_label = 'accepted' if action == 'accept' else 'declined'
    message = EmailMessage()
    message['From'] = sender
    message['To'] = organizer.email
    message['Subject'] = f'Invitation {response_label}: {event.title}'
    message['Message-ID'] = make_msgid()
    message.set_content(
        f'{volunteer.name} {response_label} the invitation for "{event.title}".\n'
        f'Task: {invitation.task_name or "Volunteer"}\n'
        f'Invitation ID: {invitation.id}\n'
    )
    try:
        with smtplib.SMTP(host, app.config.get('SMTP_PORT', 587), timeout=10) as smtp:
            if app.config.get('SMTP_USE_TLS', True):
                smtp.starttls()
            username = app.config.get('SMTP_USERNAME')
            if username:
                smtp.login(username, app.config.get('SMTP_PASSWORD') or '')
            refused_recipients = smtp.send_message(message)
            if refused_recipients:
                raise smtplib.SMTPRecipientsRefused(refused_recipients)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        app.logger.error(
            'Invitation response notification failed invitation_id=%s '
            'message_id=%s safe_error=%s',
            invitation.id,
            message['Message-ID'],
            _safe_delivery_error(exc),
        )
        return False
    app.logger.info(
        'Invitation response notification SMTP accepted invitation_id=%s '
        'message_id=%s inbox_delivery_confirmed=false',
        invitation.id,
        message['Message-ID'],
    )
    return True


def _update_event_completion_and_notify(event_id):
    event = _lock_event(event_id)
    if not event or event.status != 'Active':
        return
    capacity = max(0, event.volunteer_count or 0)
    confirmed = Assignment.query.filter_by(
        event_id=event.id, confirmed=1
    ).count()
    if capacity and confirmed >= capacity:
        if event.volunteers_filled_at is None:
            event.volunteers_filled_at = _now_naive()
        surplus = EventInvitation.query.filter(
            EventInvitation.event_id == event.id,
            EventInvitation.status.in_(('Sent', 'Dispatching', 'Queued', 'DeliveryFailed')),
        ).with_for_update().populate_existing().all()
        for invitation in surplus:
            invitation.status = 'Cancelled'
            if invitation.assignment_id:
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment and assignment.confirmed == 0:
                    assignment.confirmed = -1
        if event.filled_notification_sent_at is None and _send_organizer_notice(event, 'filled'):
            event.filled_notification_sent_at = _now_naive()
        db.session.commit()
        return
    queued = EventInvitation.query.filter_by(
        event_id=event.id, status='Queued'
    ).count()
    pending = EventInvitation.query.filter(
        EventInvitation.event_id == event.id,
        or_(
            EventInvitation.status.in_(('Sent', 'Dispatching')),
            and_(
                EventInvitation.status == 'DeliveryFailed',
                EventInvitation.next_attempt_at.isnot(None),
            ),
        ),
    ).count()
    if (
        capacity
        and confirmed < capacity
        and queued == 0
        and pending == 0
        and event.backup_notification_sent_at is None
        and _send_organizer_notice(event, 'backups')
    ):
        event.backup_notification_sent_at = _now_naive()
    db.session.commit()


def _deliver_invitation_batch(dispatch_queue):
    sent = 0
    failed = 0
    affected_events = set()
    for invitation_id, token in dispatch_queue:
        invitation_snapshot = db.session.get(EventInvitation, invitation_id)
        if not invitation_snapshot:
            continue
        event_id = invitation_snapshot.event_id
        event = _lock_event(event_id)
        invitation = EventInvitation.query.filter_by(
            id=invitation_id
        ).with_for_update().populate_existing().first()
        if not event or not invitation or invitation.status != 'Dispatching':
            db.session.rollback()
            continue
        affected_events.add(event_id)
        invitation.delivery_attempts = (invitation.delivery_attempts or 0) + 1
        attempt = invitation.delivery_attempts
        invitation.delivery_status = 'Sending'
        db.session.commit()

        delivered = _send_invitation(invitation, token)
        delivery_error = invitation.last_delivery_error
        event = _lock_event(event_id)
        invitation = EventInvitation.query.filter_by(
            id=invitation_id
        ).with_for_update().populate_existing().first()
        if not event or not invitation or invitation.status != 'Dispatching':
            db.session.rollback()
            continue
        if delivered:
            sent_at = _now_naive()
            invitation.status = 'Sent'
            invitation.sent_at = sent_at
            invitation.expires_at = sent_at + INVITATION_EXPIRY
            invitation.dispatch_started_at = None
            invitation.delivery_status = 'Sent'
            invitation.next_attempt_at = None
            invitation.last_delivery_error = None
            sent += 1
        else:
            invitation.status = 'DeliveryFailed'
            invitation.dispatch_started_at = None
            invitation.last_delivery_error = delivery_error or 'SMTP delivery failed.'
            if attempt < INVITATION_DELIVERY_MAX_ATTEMPTS:
                delay = INVITATION_DELIVERY_RETRY_BASE * (2 ** (attempt - 1))
                invitation.next_attempt_at = _now_naive() + delay
                invitation.delivery_status = 'Retry pending'
            else:
                invitation.next_attempt_at = None
                invitation.delivery_status = 'Failed'
            if attempt >= INVITATION_DELIVERY_MAX_ATTEMPTS and invitation.assignment_id:
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment:
                    assignment.confirmed = -1
            failed += 1
        db.session.commit()
    for event_id in affected_events:
        _update_event_completion_and_notify(event_id)
    return sent, failed


def _retry_failed_invitation_emails(now=None):
    now = now or _now_naive()
    due_ids = [
        invitation_id for (invitation_id,) in db.session.query(EventInvitation.id).filter(
            EventInvitation.status == 'DeliveryFailed',
            EventInvitation.next_attempt_at <= now,
            EventInvitation.delivery_attempts < INVITATION_DELIVERY_MAX_ATTEMPTS,
        ).order_by(EventInvitation.next_attempt_at, EventInvitation.id).all()
    ]
    dispatch_queue = []
    backup_queue = []
    for invitation_id in due_ids:
        invitation_snapshot = db.session.get(EventInvitation, invitation_id)
        if not invitation_snapshot:
            continue
        event = _lock_event(invitation_snapshot.event_id)
        invitation = EventInvitation.query.filter_by(
            id=invitation_id
        ).with_for_update().populate_existing().first()
        if (
            not event or event.status != 'Active' or not invitation
            or invitation.status != 'DeliveryFailed'
            or not invitation.next_attempt_at or invitation.next_attempt_at > now
            or invitation.delivery_attempts >= INVITATION_DELIVERY_MAX_ATTEMPTS
        ):
            db.session.rollback()
            continue
        ranked_candidate = next((
            candidate for candidate in _volunteer_rankings(event)
            if candidate['user'].id == invitation.volunteer_id
        ), None)
        if not ranked_candidate or not ranked_candidate['eligible']:
            invitation.status = 'Ineligible'
            invitation.next_attempt_at = None
            invitation.delivery_status = 'Failed'
            if invitation.assignment_id:
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment and assignment.confirmed == 0:
                    assignment.confirmed = -1
            backup_queue.extend(_promote_queued_invitations(event))
            db.session.commit()
            continue
        token = _invitation_token(invitation)
        invitation.status = 'Dispatching'
        invitation.dispatch_started_at = now
        invitation.next_attempt_at = None
        invitation.delivery_status = 'Pending'
        db.session.commit()
        dispatch_queue.append((invitation.id, token))
    backup_sent, backup_failed = _deliver_invitation_batch(backup_queue)
    retry_sent, retry_failed = _deliver_invitation_batch(dispatch_queue)
    return retry_sent + backup_sent, retry_failed + backup_failed


def _start_event_invitation_process(event):
    event_id = event.id if event else None
    engine_url = db.engine.url
    configured_url = make_url(app.config['SQLALCHEMY_DATABASE_URI'])
    driver, host, database = _safe_database_target(engine_url)
    database_config_matches = _database_urls_match(configured_url, engine_url)
    event = _lock_event(event_id) if event_id else None
    if not event:
        app.logger.warning(
            'Invitation workflow skipped event_id=%s reason=event_not_found '
            'db_driver=%s db_host=%s db_name=%s database_config_matches_engine=%s',
            event_id,
            driver,
            host,
            database,
            database_config_matches,
        )
        return 0, 0
    if event.status != 'Active':
        app.logger.info(
            'Invitation workflow skipped event_id=%s reason=event_not_active status=%s '
            'db_driver=%s db_host=%s db_name=%s database_config_matches_engine=%s',
            event.id,
            event.status,
            driver,
            host,
            database,
            database_config_matches,
        )
        return 0, 0
    previous_invitation_count = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    rankings = _ensure_ranked_invitation_pool(event)
    eligible_count = sum(candidate['eligible'] for candidate in rankings)
    active_candidate_count = len(rankings)
    db.session.commit()
    prepared_invitation_count = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    invitation_rows_created = max(
        0, prepared_invitation_count - previous_invitation_count
    )
    dispatch_queue = _promote_queued_invitations(event)
    db.session.commit()
    task_positions = sum(
        task.positions or 0
        for task in EventTask.query.filter_by(
            event_id=event.id, is_active=True
        ).all()
    )
    app.logger.info(
        'Invitation workflow prepared event_id=%s status=%s required=%s task_positions=%s '
        'active_candidates=%s eligible_candidates=%s invitation_rows_created=%s '
        'invitation_rows_total=%s queue_size=%s db_driver=%s db_host=%s db_name=%s '
        'database_config_matches_engine=%s',
        event.id,
        event.status,
        event.volunteer_count or 0,
        task_positions,
        active_candidate_count,
        eligible_count,
        invitation_rows_created,
        prepared_invitation_count,
        len(dispatch_queue),
        driver,
        host,
        database,
        database_config_matches,
    )
    sent, failed = _deliver_invitation_batch(dispatch_queue)
    persisted_invitation_count = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    app.logger.info(
        'Invitation workflow completed event_id=%s invitation_rows=%s queue_size=%s '
        'delivery_sent=%s delivery_failed=%s',
        event.id,
        persisted_invitation_count,
        len(dispatch_queue),
        sent,
        failed,
    )
    _update_event_completion_and_notify(event.id)
    return sent, failed


def _flash_invitation_action_result(
    event, sent, failed, invitation_rows_created=None
):
    created_summary = (
        f'{invitation_rows_created} new invitation record(s) created; '
        if invitation_rows_created is not None
        else ''
    )
    if event.status != 'Active':
        flash(
            'No invitations were sent because this event is not active.',
            'warning',
        )
        return

    invitation_count = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    if invitation_count == 0:
        rankings = _volunteer_rankings(event)
        eligible_count = sum(candidate['eligible'] for candidate in rankings)
        if eligible_count == 0:
            flash(
                'No eligible volunteers were found. Check that volunteer accounts are active, '
                'profiles match the event day, and volunteers have no overlapping active assignments.',
                'warning',
            )
        else:
            flash(
                'Eligible volunteers were found, but no invitation records are visible in this '
                'database. Check the invitation workflow log for the configured database target.',
                'danger',
            )
        return

    if failed:
        flash(
            f'{created_summary}'
            f'{sent} email(s) sent; {failed} email(s) failed. '
            'Review delivery and retry status below.',
            'warning',
        )
    elif sent:
        flash(
            f'{created_summary}'
            f'{sent} top-ranked email invitation(s) sent automatically. '
            'Remaining eligible volunteers stay in ranked backup order.',
            'success',
        )
    else:
        queued_count = EventInvitation.query.filter_by(
            event_id=event.id, status='Queued'
        ).count()
        if queued_count:
            flash(
                f'{created_summary}'
                f'no new email was sent. {queued_count} ranked backup invitation(s) remain queued; '
                'review current assignments and open positions.',
                'info',
            )
        else:
            flash(
                f'{created_summary}'
                'no new email was sent. Existing invitations are already dispatched or no positions remain open.',
                'info',
            )


def _expire_invitations(now=None):
    now = now or _now_naive()
    stale_dispatch_before = now - INVITATION_DISPATCH_TIMEOUT
    candidate_event_ids = {
        event_id for (event_id,) in db.session.query(EventInvitation.event_id).filter(
            or_(
                and_(
                    EventInvitation.status == 'Sent',
                    EventInvitation.expires_at <= now,
                ),
                and_(
                    EventInvitation.status == 'Dispatching',
                    EventInvitation.dispatch_started_at <= stale_dispatch_before,
                ),
            )
        ).distinct().all()
    }
    expired_count = 0
    dispatch_queue = []
    affected_events = set(candidate_event_ids)
    for event_id in sorted(candidate_event_ids):
        event = _lock_event(event_id)
        if not event or event.status != 'Active':
            continue
        expired = EventInvitation.query.filter(
            EventInvitation.event_id == event_id,
            EventInvitation.status == 'Sent',
            EventInvitation.expires_at <= now,
        ).with_for_update().populate_existing().all()
        stale_dispatches = EventInvitation.query.filter(
            EventInvitation.event_id == event_id,
            EventInvitation.status == 'Dispatching',
            EventInvitation.dispatch_started_at <= stale_dispatch_before,
        ).with_for_update().populate_existing().all()
        for invitation in expired:
            invitation.status = 'Expired'
            invitation.responded_at = now
            expired_count += 1
            if invitation.assignment_id:
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment:
                    assignment.confirmed = -1
        for invitation in stale_dispatches:
            invitation.status = 'DeliveryFailed'
            invitation.last_delivery_error = 'Previous email dispatch did not finish.'
            if (invitation.delivery_attempts or 0) < INVITATION_DELIVERY_MAX_ATTEMPTS:
                invitation.delivery_status = 'Retry pending'
                invitation.next_attempt_at = now
            else:
                invitation.delivery_status = 'Failed'
                invitation.next_attempt_at = None
            if (
                (invitation.delivery_attempts or 0) >= INVITATION_DELIVERY_MAX_ATTEMPTS
                and invitation.assignment_id
            ):
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment:
                    assignment.confirmed = -1
        dispatch_queue.extend(_promote_queued_invitations(event))
        db.session.commit()
    promoted_count = len(dispatch_queue)
    _deliver_invitation_batch(dispatch_queue)
    for event in Event.query.filter_by(status='Active').all():
        affected_events.add(event.id)
    for event_id in sorted(affected_events):
        _update_event_completion_and_notify(event_id)
    return expired_count, promoted_count


@app.cli.command('expire-invitations')
def expire_invitations_command():
    """Expire unanswered invitations and promote eligible backups."""
    expired, promoted = _expire_invitations()
    retried, failed = _retry_failed_invitation_emails()
    print(
        f'Expired {expired} invitation(s); promoted {promoted} backup(s). '
        f'Retried successfully {retried} email(s); failed {failed} retry attempt(s).'
    )


# Forms
class RegistrationForm(FlaskForm):
    name = StringField('Full Name', validators=[DataRequired()])
    email = StringField('Email', validators=[DataRequired(), Email()])
    phone = StringField('Phone', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=8, message='Password must be at least 8 characters')])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password', message='Passwords do not match')])
    submit = SubmitField('Register')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data).first()
        if user:
            raise ValidationError('Email already registered.')


class VolunteerRegistrationForm(RegistrationForm):
    skills = TextAreaField('Skills', validators=[Optional(), Length(max=5000)])
    experience = TextAreaField('Experience', validators=[Optional(), Length(max=5000)])
    availability = StringField('Availability', validators=[Optional(), Length(max=100)])
    profile_photo = FileField('Profile photo')


class OrganizerRegistrationForm(RegistrationForm):
    organization_name = StringField(
        'Organization name',
        validators=[DataRequired(), Length(max=150)],
    )
    organization_description = TextAreaField(
        'Organization description',
        validators=[Optional(), Length(max=5000)],
    )
    contact_information = StringField(
        'Organization contact information',
        validators=[Optional(), Length(max=200)],
    )


class LoginForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')


class SettingsForm(FlaskForm):
    platform_name = StringField('Platform name', validators=[DataRequired(), Length(max=100)])
    support_email = StringField('Support email', validators=[Optional(), Email(), Length(max=120)])
    contact_phone = StringField('Contact phone', validators=[Optional(), Length(max=30)])
    about_text = TextAreaField('About the platform', validators=[Optional(), Length(max=2000)])
    submit = SubmitField('Save settings')

# Routes
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/home')
def home():
    featured_events = Event.query.filter_by(status='Active').order_by(Event.date.asc()).limit(3).all()
    return render_template('landing.html', featured_events=featured_events)

@app.route('/events')
def public_events():
    now = _now_naive()
    events = Event.query.filter(
        Event.status == 'Active',
        Event.date >= now,
    ).order_by(Event.date.asc(), Event.id.asc()).all()
    event_ids = [event.id for event in events]
    invitations = {}
    assignments = {}
    applications = {}
    if current_user.is_authenticated and current_user.role == 'Volunteer' and event_ids:
        invitations = {
            invitation.event_id: invitation
            for invitation in EventInvitation.query.filter(
                EventInvitation.event_id.in_(event_ids),
                EventInvitation.volunteer_id == current_user.id,
            ).all()
        }
        assignments = {
            assignment.event_id: assignment
            for assignment in Assignment.query.filter(
                Assignment.event_id.in_(event_ids),
                Assignment.volunteer_id == current_user.id,
                Assignment.confirmed != -1,
            ).order_by(Assignment.id.desc()).all()
        }
        applications = {
            application.event_id: application
            for application in Application.query.filter(
                Application.event_id.in_(event_ids),
                Application.volunteer_id == current_user.id,
            ).order_by(Application.applied_at.desc(), Application.id.desc()).all()
        }
    event_rows = []
    for event in events:
        invitation = invitations.get(event.id)
        assignment = assignments.get(event.id)
        application = applications.get(event.id)
        if assignment and assignment.confirmed == 1 or invitation and invitation.status == 'Accepted':
            status = 'Confirmed'
        elif assignment and assignment.confirmed == 0:
            status = 'Invitation Pending'
        elif invitation and invitation.status in ('Sent', 'Dispatching'):
            status = 'Invitation Pending'
        elif invitation and invitation.status == 'DeliveryFailed' and invitation.next_attempt_at:
            status = 'Invitation Pending'
        elif invitation and invitation.status == 'Declined':
            status = 'Declined'
        elif invitation or application:
            status = 'Not Selected'
        elif current_user.is_authenticated and current_user.role != 'Volunteer':
            status = 'Not Selected'
        else:
            status = 'Apply'
        event_rows.append({
            'event': event,
            'status': status,
            'can_apply': (
                status == 'Apply'
                and current_user.is_authenticated
                and current_user.role == 'Volunteer'
            ),
            'login_to_apply': status == 'Apply' and not current_user.is_authenticated,
        })
    return render_template(
        'events.html',
        events=events,
        event_rows=event_rows,
        active_event_count=len(events),
    )

@app.route('/events/<int:event_id>')
def public_event_detail(event_id):
    event = db.get_or_404(Event, event_id)
    visible = event.status == 'Active'
    if current_user.is_authenticated:
        visible = visible or current_user.role == 'Admin' or (
            _user_has_role(current_user, 'Organizer')
            and event.organizer_id == current_user.id
        )
    if not visible:
        abort(404)
    application = None
    if current_user.is_authenticated and current_user.role == 'Volunteer':
        application = Application.query.filter_by(event_id=event.id, volunteer_id=current_user.id).first()
    return render_template('event_detail.html', event=event, application=application)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if _user_has_role(current_user, 'Admin'):
            return redirect(url_for('admin_dashboard'))
        if _user_has_role(current_user, 'Organizer'):
            return redirect(url_for('organizer_dashboard'))
        if _user_has_role(current_user, 'Volunteer'):
            return redirect(url_for('volunteer_dashboard'))
        abort(403)

    account_type = request.form.get('account_type', '') if request.method == 'POST' else ''
    if account_type in ('Volunteer', 'Organizer'):
        form = LoginForm()
        if form.validate_on_submit():
            user = User.query.filter_by(email=form.email.data).first()
            if not user or not user.check_password(form.password.data) or not _user_has_role(user, account_type):
                flash(f'Invalid {account_type.lower()} email or password.', 'danger')
            elif not user.is_active:
                flash('Your account is deactivated. Contact an administrator.', 'danger')
            else:
                login_user(user)
                flash(f'Welcome back, {user.name}!', 'success')
                endpoint = (
                    'volunteer_dashboard'
                    if _user_has_role(user, 'Volunteer')
                    else 'organizer_dashboard'
                )
                next_target = _safe_redirect_target(request.form.get('next') or request.args.get('next'))
                if next_target:
                    return redirect(next_target)
                return redirect(url_for(endpoint))
    else:
        form = LoginForm()
        if request.method == 'POST' and form.validate_on_submit():
            user = User.query.filter_by(email=form.email.data).first()
            if not user or not user.check_password(form.password.data):
                flash('Invalid email or password.', 'danger')
            elif not user.is_active:
                flash('Your account is deactivated. Contact an administrator.', 'danger')
            else:
                role = _role_key(user.role)
                endpoints = {
                    'admin': 'admin_dashboard',
                    'organizer': 'organizer_dashboard',
                    'volunteer': 'volunteer_dashboard',
                }
                if role not in endpoints:
                    flash('This account has an unsupported role. Contact an administrator.', 'danger')
                else:
                    login_user(user)
                    flash(f'Welcome back, {user.name}!', 'success')
                    next_target = _safe_redirect_target(request.form.get('next') or request.args.get('next'))
                    if next_target:
                        return redirect(next_target)
                    return redirect(url_for(endpoints[role]))

    volunteer_form = LoginForm()
    organizer_form = LoginForm()
    if request.method == 'POST' and account_type == 'Volunteer':
        volunteer_form = form
    elif request.method == 'POST' and account_type == 'Organizer':
        organizer_form = form
    return render_template('login.html', form=form, volunteer_form=volunteer_form, organizer_form=organizer_form)


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated:
        if current_user.role == 'Admin':
            return redirect(url_for('admin_dashboard'))
        abort(403)
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data, role='Admin').first()
        if not user or not user.check_password(form.password.data):
            flash('Invalid administrator email or password.', 'danger')
        elif not user.is_active:
            flash('This administrator account is deactivated.', 'danger')
        else:
            login_user(user)
            flash(f'Welcome back, {user.name}!', 'success')
            return redirect(url_for('admin_dashboard'))
    return render_template('admin_login.html', form=form)

def _handle_registration(role):
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = VolunteerRegistrationForm() if role == 'Volunteer' else OrganizerRegistrationForm()
    if form.validate_on_submit():
        profile_photo_path = None
        if role == 'Volunteer':
            try:
                profile_photo_path = _private_upload()
            except ValueError as exc:
                form.profile_photo.errors.append(str(exc))
                return render_template(
                    'register.html',
                    form=form,
                    registration_role=role,
                    form_action=url_for('register_volunteer'),
                )

        user = User(name=form.name.data, email=form.email.data, phone=form.phone.data, role=role)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        if role == 'Volunteer':
            profile = VolunteerProfile(
                user_id=user.id,
                skills=(form.skills.data or '').strip(),
                experience=(form.experience.data or '').strip(),
                availability=(form.availability.data or '').strip(),
            )
            db.session.add(profile)
            if profile_photo_path:
                db.session.add(VolunteerPhoto(
                    user_id=user.id,
                    photo_path=profile_photo_path,
                ))
        else:
            profile = OrganizerProfile(
                user_id=user.id,
                organization_name=form.organization_name.data.strip(),
                organization_description=(form.organization_description.data or '').strip(),
                contact_information=(form.contact_information.data or '').strip(),
            )
            db.session.add(profile)

        db.session.commit()
        if role == 'Volunteer' and not _send_registration_confirmation(user):
            flash(
                'Registration successful, but we could not send the confirmation email. '
                'Please contact support if needed.',
                'warning',
            )
        else:
            flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template(
        'register.html',
        form=form,
        registration_role=role,
        form_action=url_for(
            'register_volunteer' if role == 'Volunteer' else 'register_organizer'
        ),
    )


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        role = request.form.get('role', 'Volunteer')
        if role not in ('Volunteer', 'Organizer'):
            abort(400)
    else:
        role = 'Volunteer'
    return _handle_registration(role)


@app.route('/register/volunteer', methods=['GET', 'POST'])
def register_volunteer():
    return _handle_registration('Volunteer')


@app.route('/register/organizer', methods=['GET', 'POST'])
def register_organizer():
    return _handle_registration('Organizer')

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    if current_user.role != 'Admin': abort(403)
    stats = {
        'total_users': User.query.count(),
        'total_volunteers': User.query.filter_by(role='Volunteer').count(),
        'total_organizers': User.query.filter_by(role='Organizer').count(),
        'total_events': Event.query.count(),
        'total_admins': User.query.filter_by(role='Admin').count()
    }
    recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()
    activity_items = []
    for user in User.query.order_by(User.created_at.desc()).limit(5).all():
        activity_items.append({'at': user.created_at, 'icon': 'person-plus', 'label': f'{user.name} registered as {user.role}'})
    for application, user, event in db.session.query(Application, User, Event).join(
        User, Application.volunteer_id == User.id
    ).join(Event, Application.event_id == Event.id).order_by(Application.applied_at.desc()).limit(5).all():
        activity_items.append({'at': application.applied_at, 'icon': 'file-earmark-text', 'label': f'{user.name} applied for {event.title} ({application.status.lower()})'})
    for assignment, user, event in db.session.query(Assignment, User, Event).join(
        User, Assignment.volunteer_id == User.id
    ).join(Event, Assignment.event_id == Event.id).order_by(Assignment.assigned_at.desc()).limit(5).all():
        activity_items.append({'at': assignment.assigned_at, 'icon': 'calendar2-check', 'label': f'{user.name} assigned to {event.title}'})
    activity_items.sort(key=lambda item: item['at'] or datetime.min, reverse=True)
    return render_template('admin/dashboard.html', stats=stats, recent_users=recent_users, activity_items=activity_items[:8])

@app.route('/organizer/dashboard')
@login_required
def organizer_dashboard():
    if not _user_has_role(current_user, 'Organizer'): abort(403)
    my_events = Event.query.filter_by(organizer_id=current_user.id).all()
    event_ids = [e.id for e in my_events]
    stats = {
        'total_events': len(my_events),
        'active_events': Event.query.filter_by(organizer_id=current_user.id, status='Active').count(),
        'completed_events': Event.query.filter_by(organizer_id=current_user.id, status='Completed').count(),
        'cancelled_events': Event.query.filter_by(organizer_id=current_user.id, status='Cancelled').count(),
        'total_applications': Application.query.filter(Application.event_id.in_(event_ids)).count() if event_ids else 0,
        'approved_applications': Application.query.filter(
            Application.event_id.in_(event_ids),
            Application.status == 'Accepted'
        ).count() if event_ids else 0,
        'assigned_volunteers': Assignment.query.filter(
            Assignment.event_id.in_(event_ids), Assignment.confirmed == 1
        ).count() if event_ids else 0,
        'total_volunteers': db.session.query(Application.volunteer_id).filter(
            Application.event_id.in_(event_ids)
        ).distinct().count() if event_ids else 0,
        'upcoming_events': Event.query.filter(
            Event.organizer_id == current_user.id, Event.status == 'Active', Event.date >= datetime.now()
        ).count(),
        'pending_applications': Application.query.filter(
            Application.event_id.in_(event_ids),
            Application.status == 'Pending'
        ).count() if event_ids else 0,
    }
    recent_events = sorted(my_events, key=lambda e: e.date, reverse=True)[:5]
    application_counts = {event.id: Application.query.filter_by(event_id=event.id).count() for event in recent_events}
    attendance_overview = {
        event.id: _attendance_metrics(event) for event in recent_events
    }
    recent_attendance = []
    if event_ids:
        recent_attendance = db.session.query(
            Attendance, Assignment, Event, User
        ).join(
            Assignment, Attendance.assignment_id == Assignment.id
        ).join(
            Event, Assignment.event_id == Event.id
        ).join(
            User, Assignment.volunteer_id == User.id
        ).filter(
            Event.organizer_id == current_user.id
        ).order_by(
            Attendance.recorded_at.desc()
        ).limit(10).all()
    invitation_metrics = {
        event.id: {
            'required': max(0, event.volunteer_count or 0),
            'sent': 0,
            'delivery_failures': 0,
            'pending_responses': 0,
            'confirmed': 0,
            'vacancies': max(0, event.volunteer_count or 0),
            'backup_queue': 0,
        }
        for event in recent_events
    }
    recent_event_ids = list(invitation_metrics)
    if recent_event_ids:
        recent_invitations = EventInvitation.query.filter(
            EventInvitation.event_id.in_(recent_event_ids)
        ).all()
        confirmed_assignments = Assignment.query.filter(
            Assignment.event_id.in_(recent_event_ids),
            Assignment.confirmed == 1,
        ).all()
        confirmed_volunteers = {}
        for assignment in confirmed_assignments:
            confirmed_volunteers.setdefault(assignment.event_id, set()).add(
                assignment.volunteer_id
            )
        now = _now_naive()
        for invitation in recent_invitations:
            values = invitation_metrics[invitation.event_id]
            if invitation.sent_at is not None:
                values['sent'] += 1
            if (
                invitation.status == 'DeliveryFailed'
                or invitation.delivery_status in (
                    'Retry pending', 'Failed', 'Resend failed'
                )
            ):
                values['delivery_failures'] += 1
            if (
                invitation.status == 'Sent'
                and invitation.sent_at is not None
                and invitation.responded_at is None
                and invitation.expires_at is not None
                and invitation.expires_at > now
            ):
                values['pending_responses'] += 1
            if invitation.status == 'Queued':
                values['backup_queue'] += 1
        for event_id, volunteers in confirmed_volunteers.items():
            values = invitation_metrics[event_id]
            values['confirmed'] = len(volunteers)
            values['vacancies'] = max(
                0, values['required'] - values['confirmed']
            )
    return render_template(
        'organizer/dashboard.html',
        stats=stats,
        my_events=recent_events,
        application_counts=application_counts,
        invitation_metrics=invitation_metrics,
        attendance_overview=attendance_overview,
        recent_attendance=recent_attendance,
    )

@app.route('/organizer/events')
@login_required
def organizer_events():
    if not _user_has_role(current_user, 'Organizer'):
        abort(403)
    events = Event.query.filter_by(organizer_id=current_user.id).order_by(Event.date.desc()).all()
    application_counts = {event.id: Application.query.filter_by(event_id=event.id).count() for event in events}
    return render_template('organizer/events.html', events=events, application_counts=application_counts)

@app.route('/volunteer/dashboard')
@login_required
def volunteer_dashboard():
    if not _user_has_role(current_user, 'Volunteer'): abort(403)
    available_events = Event.query.filter_by(status='Active').order_by(Event.date.asc()).limit(20).all()
    stats = {
        'available': Event.query.filter_by(status='Active').count(),
        'applied': Application.query.filter_by(volunteer_id=current_user.id).count(),
        'confirmed': Assignment.query.filter_by(volunteer_id=current_user.id, confirmed=1).count(),
        'completed': db.session.query(Assignment.id).join(Event, Assignment.event_id == Event.id).filter(Assignment.volunteer_id == current_user.id, Event.status == 'Completed').count()
    }
    assignments = db.session.query(Assignment, Event).join(Event, Assignment.event_id == Event.id).filter(Assignment.volunteer_id == current_user.id).order_by(Assignment.assigned_at.desc()).limit(4).all()
    my_applications = {application.event_id: application for application in Application.query.filter_by(volunteer_id=current_user.id).all()}
    profile = VolunteerProfile.query.filter_by(user_id=current_user.id).first()
    completion_fields = [current_user.phone, profile.skills if profile else None, profile.experience if profile else None, profile.availability if profile else None, profile.address if profile else None]
    profile_completion = round(sum(bool(value and str(value).strip()) for value in completion_fields) * 100 / len(completion_fields))
    return render_template('volunteer/dashboard.html', stats=stats, events=available_events, assignments=assignments, my_applications=my_applications, profile=profile, profile_completion=profile_completion)


def _skill_match(profile, event):
    required = [skill.strip().lower() for skill in (event.required_skills or '').replace(';', ',').split(',') if skill.strip()]
    offered = [skill.strip().lower() for skill in ((profile.skills if profile else '') or '').replace(';', ',').split(',') if skill.strip()]
    matched = [skill for skill in required if any(skill == candidate or skill in candidate or candidate in skill for candidate in offered)]
    percentage = round(len(matched) * 100 / len(required)) if required else 0
    return {'required': required, 'matched': matched, 'percentage': percentage}

@app.route('/volunteer/attendance')
@login_required
def volunteer_attendance():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    records = db.session.query(Attendance, Assignment, Event, User).join(
        Assignment, Attendance.assignment_id == Assignment.id
    ).join(Event, Assignment.event_id == Event.id).join(
        User, Attendance.recorded_by == User.id
    ).filter(
        Assignment.volunteer_id == current_user.id
    ).order_by(Attendance.recorded_at.desc()).all()
    return render_template('volunteer/attendance.html', records=records)


@app.route('/volunteer/scan-attendance')
@login_required
def volunteer_scan_attendance():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    return render_template('volunteer/scan_attendance.html')


@app.route('/volunteer/my-qr')
@login_required
def volunteer_attendance_qr():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    return render_template('volunteer/my_qr.html')


@app.route('/volunteer/my-qr/generate', methods=['POST'])
@login_required
def volunteer_generate_attendance_qr():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    now = _india_now_naive()
    User.query.filter_by(id=current_user.id).with_for_update().first()
    active_tokens = VolunteerQrToken.query.filter(
        VolunteerQrToken.volunteer_id == current_user.id,
        VolunteerQrToken.revoked_at.is_(None),
        VolunteerQrToken.expires_at > now,
    ).with_for_update().all()
    for active_token in active_tokens:
        active_token.revoked_at = now
    token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(minutes=15)
    db.session.add(VolunteerQrToken(
        volunteer_id=current_user.id,
        token_hash=_token_digest(token),
        expires_at=expires_at,
        created_at=now,
    ))
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception(
            'Volunteer QR token creation failed volunteer_id=%s',
            current_user.id,
        )
        flash('A volunteer QR code could not be created. Please try again.', 'danger')
        return redirect(url_for('volunteer_attendance_qr'))
    image = qrcode.make(f'CVMSV1:{token}')
    output = BytesIO()
    image.save(output, format='PNG')
    qr_image = base64.b64encode(output.getvalue()).decode('ascii')
    return render_template(
        'volunteer/my_qr.html',
        qr_image=qr_image,
        expires_at=expires_at,
    )


@app.route('/volunteer/my-qr/revoke', methods=['POST'])
@login_required
def volunteer_revoke_attendance_qr():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    now = _india_now_naive()
    active_tokens = VolunteerQrToken.query.filter(
        VolunteerQrToken.volunteer_id == current_user.id,
        VolunteerQrToken.revoked_at.is_(None),
        VolunteerQrToken.expires_at > now,
    ).with_for_update().all()
    for active_token in active_tokens:
        active_token.revoked_at = now
    revoked = len(active_tokens)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception(
            'Volunteer QR token revocation failed volunteer_id=%s',
            current_user.id,
        )
        flash('The volunteer QR code could not be revoked. Please try again.', 'danger')
        return redirect(url_for('volunteer_attendance_qr'))
    if revoked:
        flash('Your active volunteer QR code has been revoked.', 'success')
    else:
        flash('There was no active volunteer QR code to revoke.', 'info')
    return redirect(url_for('volunteer_attendance_qr'))


@app.route('/volunteer/applications')
@login_required
def volunteer_applications():
    if current_user.role != 'Volunteer':
        abort(403)
    rows = db.session.query(Application, Event).join(Event, Application.event_id == Event.id).filter(
        Application.volunteer_id == current_user.id
    ).order_by(Application.applied_at.desc()).all()
    return render_template('volunteer/applications.html', applications=rows)

@app.route('/volunteer/assignments')
@login_required
def volunteer_assignments():
    if not _user_has_role(current_user, 'Volunteer'):
        abort(403)
    assignments = db.session.query(Assignment, Event).join(Event, Assignment.event_id == Event.id).filter(
        Assignment.volunteer_id == current_user.id,
        Assignment.confirmed != -1,
    ).order_by(Event.date.asc()).all()
    photo = VolunteerPhoto.query.filter_by(user_id=current_user.id).first()
    return render_template('volunteer/assignments.html', assignments=assignments, photo=photo)

@app.route('/volunteer/recommendations')
@login_required
def volunteer_recommendations():
    if current_user.role != 'Volunteer':
        abort(403)
    profile = VolunteerProfile.query.filter_by(user_id=current_user.id).first()
    events = Event.query.filter_by(status='Active').order_by(Event.date.asc()).all()
    recommendations = [(event, _skill_match(profile, event)) for event in events]
    recommendations.sort(key=lambda row: row[1]['percentage'], reverse=True)
    return render_template('volunteer/recommendations.html', recommendations=recommendations, profile=profile)

@app.route('/events/<int:event_id>/apply', methods=['POST'])
@login_required
def apply_for_event(event_id):
    if current_user.role != 'Volunteer':
        abort(403)
    event = db.get_or_404(Event, event_id)
    if event.status != 'Active':
        flash('Applications are closed for this event.', 'warning')
        return redirect(url_for('volunteer_dashboard'))
    existing = Application.query.filter_by(event_id=event.id, volunteer_id=current_user.id).first()
    if existing:
        flash('You have already applied for this event.', 'info')
        return redirect(url_for('volunteer_dashboard'))
    application = Application(event_id=event.id, volunteer_id=current_user.id, status='Pending')
    db.session.add(application)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception('Application save failed for volunteer %s and event %s', current_user.id, event.id)
        flash('Your application could not be saved. Please try again.', 'danger')
        return redirect(url_for('volunteer_dashboard'))
    flash(f'Application sent for Ã¢â‚¬Å“{event.title}Ã¢â‚¬Â. The organizer will review it.', 'success')
    return redirect(url_for('volunteer_dashboard'))


@app.route('/organizer/events/<int:event_id>/applications')
@login_required
def organizer_event_applications(event_id):
    event = _organizer_event_or_403(event_id)
    applications = db.session.query(Application, User, VolunteerProfile).join(
        User, Application.volunteer_id == User.id
    ).outerjoin(VolunteerProfile, VolunteerProfile.user_id == User.id).filter(
        Application.event_id == event.id
    ).order_by(Application.applied_at.asc()).all()
    return render_template('organizer/applications.html', event=event, applications=applications)


@app.route('/organizer/events/<int:event_id>/recommendations')
@login_required
def organizer_event_recommendations(event_id):
    event = _organizer_event_or_403(event_id)
    required = [skill.strip().lower() for skill in (event.required_skills or '').replace(';', ',').split(',') if skill.strip()]
    invitations = {
        invitation.volunteer_id: invitation
        for invitation in EventInvitation.query.filter_by(event_id=event.id).all()
    }
    recommendations = []
    eligible_rank = 0
    for candidate in _volunteer_rankings(event):
        user, profile = candidate['user'], candidate['profile']
        if candidate['eligible']:
            eligible_rank += 1
        invitation = invitations.get(user.id)
        match = _skill_match(profile, event)
        reasons = []
        if match['matched']:
            reasons.append('Skills match: ' + ', '.join(match['matched']))
        reasons.append('Availability matched' if candidate['score']['available'] else 'Availability not confirmed')
        if candidate['conflict']:
            reasons.append('Conflicts with another assignment')
        if not reasons:
            reasons.append('Profile has no matching skills or experience/availability details')
        recommendations.append({
            'user': user,
            'profile': profile,
            'match': match,
            'score': candidate['score']['score'],
            'components': candidate['score']['components'],
            'eligible': candidate['eligible'],
            'rank': invitation.rank if invitation else (
                eligible_rank if candidate['eligible'] else None
            ),
            'invitation_status': invitation.status if invitation else 'Not selected',
            'reason': '. '.join(reasons),
        })
    return render_template(
        'organizer/recommendations.html',
        event=event,
        recommendations=recommendations,
        has_requirements=bool(required),
        weights=app.config.get('MATCH_WEIGHTS'),
    )

@app.route('/organizer/events/<int:event_id>/attendance')
@login_required
def organizer_event_attendance(event_id):
    event = _organizer_event_or_403(event_id)
    rows = db.session.query(Assignment, User, Attendance).join(
        User, Assignment.volunteer_id == User.id
    ).outerjoin(Attendance, Attendance.assignment_id == Assignment.id).filter(
        Assignment.event_id == event.id,
        Assignment.confirmed != -1,
    ).all()
    return render_template(
        'organizer/attendance.html',
        event=event,
        rows=rows,
        metrics=_attendance_metrics(event),
        audit_rows=_attendance_audit_rows(event.id),
        geofence_configured=_event_geofence(event) is not None,
        is_admin=False,
    )

@app.route('/organizer/attendance/<int:assignment_id>/<status>', methods=['POST'])
@login_required
def organizer_record_attendance(assignment_id, status):
    if not _user_has_role(current_user, 'Organizer') or status not in ('Present', 'Absent'):
        abort(403)
    assignment = db.get_or_404(Assignment, assignment_id)
    event = _organizer_event_or_403(assignment.event_id)
    if assignment.confirmed != 1:
        flash('Only confirmed volunteer assignments can have attendance recorded.', 'warning')
        return redirect(url_for('organizer_event_attendance', event_id=event.id))
    if event.date and event.date > _india_now_naive():
        flash('Attendance can be recorded on or after the event date.', 'warning')
        return redirect(url_for('organizer_event_attendance', event_id=event.id))
    try:
        _record_attendance(
            assignment,
            status,
            current_user.id,
            action='organizer_manual',
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('Attendance was recorded by another request. Refresh the page to see it.', 'info')
    except Exception:
        db.session.rollback()
        app.logger.exception('Attendance save failed for assignment %s', assignment.id)
        flash('Attendance could not be saved. Please try again.', 'danger')
    else:
        flash(f'Attendance marked {status.lower()}.', 'success')
    return redirect(url_for('organizer_event_attendance', event_id=event.id))


@app.route('/admin/events/<int:event_id>/attendance')
@login_required
def admin_event_attendance(event_id):
    if current_user.role != 'Admin':
        abort(403)
    event = db.get_or_404(Event, event_id)
    rows = db.session.query(Assignment, User, Attendance).join(
        User, Assignment.volunteer_id == User.id
    ).outerjoin(Attendance, Attendance.assignment_id == Assignment.id).filter(
        Assignment.event_id == event.id,
        Assignment.confirmed != -1,
    ).all()
    return render_template(
        'organizer/attendance.html',
        event=event,
        rows=rows,
        metrics=_attendance_metrics(event),
        audit_rows=_attendance_audit_rows(event.id),
        geofence_configured=_event_geofence(event) is not None,
        is_admin=True,
    )


@app.route('/admin/attendance/<int:assignment_id>/<status>', methods=['POST'])
@login_required
def admin_correct_attendance(assignment_id, status):
    if current_user.role != 'Admin' or status not in ('Present', 'Absent'):
        abort(403)
    assignment = db.get_or_404(Assignment, assignment_id)
    if assignment.confirmed != 1:
        abort(409, description='Only confirmed assignments can be corrected.')
    try:
        _record_attendance(
            assignment,
            status,
            current_user.id,
            action='admin_correction',
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('Attendance changed in another request. Refresh and retry the correction.', 'warning')
    except Exception:
        db.session.rollback()
        app.logger.exception(
            'Administrator attendance correction failed assignment_id=%s',
            assignment.id,
        )
        flash('Attendance could not be corrected. Please try again.', 'danger')
    else:
        flash('Attendance corrected. The change was added to the audit history.', 'success')
    return redirect(url_for('admin_event_attendance', event_id=assignment.event_id))


@app.route('/organizer/applications/<int:application_id>/<action>', methods=['POST'])
@login_required
def organizer_review_application(application_id, action):
    if not _user_has_role(current_user, 'Organizer') or action not in ('accept', 'reject'):
        abort(403)
    application = db.get_or_404(Application, application_id)
    event = _organizer_event_or_403(application.event_id)
    flash(
        'Volunteer selection is automatic; applications do not require individual organizer approval.',
        'info',
    )
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route('/volunteer/assignments/<int:assignment_id>/confirm', methods=['POST'])
@login_required
def volunteer_confirm_assignment(assignment_id):
    if current_user.role != 'Volunteer':
        abort(403)
    assignment = db.get_or_404(Assignment, assignment_id)
    if assignment.volunteer_id != current_user.id:
        abort(403)
    if assignment.confirmed == -1:
        abort(409)
    if assignment.confirmed:
        flash('Your assignment is already confirmed.', 'info')
    else:
        event = _lock_event(assignment.event_id)
        if not event or event.status != 'Active':
            abort(409)
        assignment = Assignment.query.filter_by(
            id=assignment_id
        ).with_for_update().populate_existing().first()
        if not assignment or assignment.volunteer_id != current_user.id:
            abort(409)
        confirmed = Assignment.query.filter_by(
            event_id=event.id, confirmed=1
        ).count()
        if confirmed >= max(0, event.volunteer_count or 0):
            abort(409)
        assignment.confirmed = 1
        invitation = EventInvitation.query.filter_by(assignment_id=assignment.id).first()
        if invitation and invitation.status == 'Sent':
            invitation.status = 'Accepted'
            invitation.responded_at = _now_naive()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('Assignment confirmation failed for volunteer %s', current_user.id)
            flash('Your confirmation could not be saved. Please try again.', 'danger')
        else:
            _update_event_completion_and_notify(event.id)
            flash('Assignment confirmed. Thank you for volunteering!', 'success')
    return redirect(url_for('volunteer_dashboard'))


@app.route('/organizer/events/<int:event_id>/assignments/prepare', methods=['POST'])
@login_required
def organizer_prepare_assignments(event_id):
    event = _organizer_event_or_403(event_id)
    sent, failed = _start_event_invitation_process(event)
    _flash_invitation_action_result(event, sent, failed)
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route('/organizer/events/<int:event_id>/assignments')
@login_required
def organizer_assignment_review(event_id):
    event = _organizer_event_or_403(event_id)
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route('/organizer/events/<int:event_id>/assignments/finalize', methods=['POST'])
@login_required
def organizer_finalize_assignments(event_id):
    event = _organizer_event_or_403(event_id)
    sent, failed = _start_event_invitation_process(event)
    _flash_invitation_action_result(event, sent, failed)
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route('/organizer/events/<int:event_id>/invitations/send', methods=['POST'])
@login_required
def organizer_send_invitations(event_id):
    event = _organizer_event_or_403(event_id)
    invitations_before = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    sent, failed = _start_event_invitation_process(event)
    invitations_after = EventInvitation.query.filter_by(
        event_id=event.id
    ).count()
    _flash_invitation_action_result(
        event,
        sent,
        failed,
        invitation_rows_created=max(0, invitations_after - invitations_before),
    )
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route(
    '/organizer/events/<int:event_id>/invitations/<int:invitation_id>/resend',
    methods=['POST'],
)
@login_required
def organizer_resend_invitation(event_id, invitation_id):
    event = _organizer_event_or_403(event_id)
    event = _lock_event(event.id)
    if not event:
        abort(404)
    invitation = EventInvitation.query.filter_by(
        id=invitation_id, event_id=event.id
    ).with_for_update().populate_existing().first()
    if not invitation:
        abort(404)

    if event.status != 'Active':
        flash('An invitation can only be resent for an active event.', 'warning')
        return redirect(url_for('organizer_event_invitations', event_id=event.id))
    now = _now_naive()
    retry_failed_delivery = (
        invitation.status == 'DeliveryFailed'
        and invitation.delivery_status in ('Retry pending', 'Failed')
        and invitation.sent_at is None
        and invitation.expires_at is None
        and invitation.responded_at is None
    )
    resend_unconfirmed_copy = (
        invitation.status == 'Sent'
        and invitation.delivery_status in ('Sent', 'Resend failed')
        and invitation.sent_at is not None
        and invitation.expires_at is not None
        and invitation.expires_at > now
        and invitation.responded_at is None
    )
    if not retry_failed_delivery and not resend_unconfirmed_copy:
        flash(
            'Only a failed undelivered email or an outstanding unconfirmed invitation '
            'can be resent. Accepted or expired invitations are not changed.',
            'warning',
        )
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    assignment = db.session.get(Assignment, invitation.assignment_id)
    if (
        not assignment
        or assignment.event_id != event.id
        or assignment.volunteer_id != invitation.volunteer_id
        or (
            assignment.confirmed != 0
            and not (
                retry_failed_delivery
                and assignment.confirmed == -1
            )
        )
    ):
        flash(
            'This invitation no longer has an active pending assignment and cannot be resent.',
            'warning',
        )
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    capacity = max(0, event.volunteer_count or 0)
    confirmed_count = Assignment.query.filter_by(
        event_id=event.id, confirmed=1
    ).count()
    active_assignment_count = Assignment.query.filter(
        Assignment.event_id == event.id,
        Assignment.confirmed != -1,
    ).count()
    if confirmed_count >= capacity or (
        assignment.confirmed == -1
        and active_assignment_count >= capacity
    ):
        flash(
            'No unfilled volunteer position is available for this resend.',
            'warning',
        )
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    candidate = next((
        item for item in _volunteer_rankings(event)
        if item['user'].id == invitation.volunteer_id
    ), None)
    if not candidate or not candidate['eligible']:
        flash(
            'The volunteer is no longer eligible for this event. '
            'The invitation was not resent.',
            'warning',
        )
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    token = _invitation_token(invitation)
    if resend_unconfirmed_copy:
        original_sent_at = invitation.sent_at
        original_expires_at = invitation.expires_at
        invitation.delivery_attempts = (invitation.delivery_attempts or 0) + 1
        invitation.delivery_status = 'Resending'
        invitation.last_delivery_error = None
        db.session.commit()
        app.logger.info(
            'Organizer requested unconfirmed invitation copy event_id=%s invitation_id=%s',
            event.id,
            invitation.id,
        )
        delivered = _send_invitation(
            invitation,
            token,
            expiration_at=original_expires_at,
        )
        delivery_error = invitation.last_delivery_error
        event = _lock_event(event_id)
        if not event:
            abort(404)
        invitation = EventInvitation.query.filter_by(
            id=invitation_id, event_id=event_id
        ).with_for_update().populate_existing().first()
        if (
            not invitation
            or invitation.status not in ('Sent', 'Expired')
            or invitation.sent_at != original_sent_at
            or invitation.expires_at != original_expires_at
        ):
            db.session.rollback()
            flash(
                'The invitation was accepted, expired, or otherwise changed during the resend. '
                'Its response deadline was not extended.',
                'warning',
            )
        else:
            invitation.delivery_status = 'Sent' if delivered else 'Resend failed'
            invitation.last_delivery_error = None if delivered else (
                delivery_error or 'SMTP delivery failed.'
            )
            db.session.commit()
            if invitation.status == 'Expired':
                flash(
                    'The original invitation expired during the resend. Its deadline was not extended.',
                    'warning',
                )
            elif delivered:
                flash(
                    'The SMTP server accepted another copy. Inbox delivery is not confirmed, '
                    'and the original invitation deadline was not extended.',
                    'success',
                )
            else:
                flash(
                    f'The resend failed: {invitation.last_delivery_error} '
                    'The original invitation deadline was not changed.',
                    'warning',
                )
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    assignment.confirmed = 0
    invitation.status = 'Dispatching'
    invitation.dispatch_started_at = _now_naive()
    invitation.next_attempt_at = None
    invitation.delivery_status = 'Pending'
    db.session.commit()
    app.logger.info(
        'Organizer requested safe invitation resend event_id=%s invitation_id=%s',
        event.id,
        invitation.id,
    )
    sent, _failed = _deliver_invitation_batch([(invitation.id, token)])
    invitation = db.session.get(EventInvitation, invitation.id)
    if sent:
        flash(
            'The SMTP server accepted the resend. Inbox delivery is not confirmed; '
            'the failed invitation now has an 8-hour response window from this successful submission.',
            'success',
        )
    else:
        detail = invitation.last_delivery_error or 'SMTP delivery failed.'
        flash(
            f'The resend failed: {detail} The existing invitation and assignment were retained; '
            'check the retry status below.',
            'warning',
        )
    return redirect(url_for('organizer_event_invitations', event_id=event.id))


@app.route('/organizer/events/<int:event_id>/invitations')
@login_required
def organizer_event_invitations(event_id):
    event = _organizer_event_or_403(event_id)
    invitations = db.session.query(EventInvitation, User).join(
        User, EventInvitation.volunteer_id == User.id
    ).filter(EventInvitation.event_id == event.id).order_by(
        EventInvitation.rank, EventInvitation.id
    ).all()
    invitation_rows = []
    email_diagnostics = {}
    for invitation, user in invitations:
        email_diagnostics[invitation.id] = _invitation_mail_diagnostic(user)
        breakdown = {}
        if invitation.score_breakdown:
            try:
                breakdown = json.loads(invitation.score_breakdown)
            except json.JSONDecodeError:
                app.logger.error(
                    'Invalid score breakdown for invitation %s', invitation.id
                )
        invitation_rows.append((invitation, user, breakdown))
    metrics = _attendance_metrics(event)
    queued_count = sum(
        invitation.status == 'Queued' for invitation, _ in invitations
    )
    pending_count = sum(
        invitation.status in ('Sent', 'Dispatching')
        or (
            invitation.status == 'DeliveryFailed'
            and invitation.next_attempt_at is not None
        )
        for invitation, _ in invitations
    )
    return render_template(
        'organizer/invitations.html', event=event, invitations=invitation_rows,
        email_diagnostics=email_diagnostics,
        metrics=metrics,
        queued_count=queued_count,
        now=_now_naive(),
        no_backup_candidates=(
            event.status == 'Active'
            and metrics['confirmed'] < metrics['required']
            and queued_count == 0
            and pending_count == 0
        ),
    )


@app.route('/invitations/<token>', methods=['GET', 'POST'])
def invitation_response(token):
    invitation = EventInvitation.query.filter_by(
        token_hash=_token_digest(token)
    ).first()
    if invitation is None:
        abort(404)
    event = _lock_event(invitation.event_id)
    invitation = EventInvitation.query.filter_by(
        token_hash=_token_digest(token)
    ).with_for_update().populate_existing().first()
    if invitation is None:
        abort(404)
    if invitation.status != 'Sent':
        return render_template(
            'volunteer/invitation_response.html', invitation=invitation,
            event=event, unavailable=True,
        ), 410
    if not event or event.status != 'Active':
        invitation.status = 'Cancelled'
        if invitation.assignment_id:
            assignment = db.session.get(Assignment, invitation.assignment_id)
            if assignment and assignment.confirmed == 0:
                assignment.confirmed = -1
        db.session.commit()
        return render_template('volunteer/invitation_response.html', invitation=invitation, event=event, unavailable=True), 410
    now = _now_naive()
    if invitation.expires_at and invitation.expires_at <= now:
        invitation.status = 'Expired'
        invitation.responded_at = now
        if invitation.assignment_id:
            assignment = db.session.get(Assignment, invitation.assignment_id)
            if assignment:
                assignment.confirmed = -1
        dispatch_queue = _promote_queued_invitations(event)
        db.session.commit()
        _deliver_invitation_batch(dispatch_queue)
        _update_event_completion_and_notify(event.id)
        return render_template(
            'volunteer/invitation_response.html', invitation=invitation,
            event=event, unavailable=True,
        ), 410
    if request.method == 'POST':
        action = request.form.get('response')
        if action not in ('accept', 'decline'):
            abort(400)
        assignment = db.session.get(Assignment, invitation.assignment_id) if invitation.assignment_id else None
        if action == 'accept':
            if assignment is None:
                abort(409)
            confirmed = Assignment.query.filter_by(
                event_id=event.id, confirmed=1
            ).count()
            if assignment.confirmed != 1 and confirmed >= max(0, event.volunteer_count or 0):
                abort(409)
            assignment.confirmed = 1
            invitation.status = 'Accepted'
            flash('Invitation accepted. Your place is confirmed.', 'success')
        else:
            invitation.status = 'Declined'
            if assignment:
                assignment.confirmed = -1
            flash('Invitation declined. The organizer will be notified.', 'info')
        invitation.responded_at = now
        dispatch_queue = _promote_queued_invitations(event) if action == 'decline' else []
        db.session.commit()
        _send_organizer_response_notice(event, invitation, action)
        _deliver_invitation_batch(dispatch_queue)
        _update_event_completion_and_notify(event.id)
        return render_template(
            'volunteer/invitation_response.html',
            invitation=invitation,
            event=event,
            unavailable=False,
            completed=True,
            response_action=action,
        )
    return render_template(
        'volunteer/invitation_response.html', invitation=invitation,
        event=event, unavailable=False,
    )


@app.route('/organizer/events/<int:event_id>/qr', methods=['GET'])
@login_required
def organizer_event_qr(event_id):
    event = _organizer_event_or_403(event_id)
    event = _lock_event(event.id)
    if _event_geofence(event) is None:
        abort(
            409,
            description=(
                'Configure a valid event GPS location and attendance radius '
                'before generating an attendance QR code.'
            ),
        )
    if event.status != 'Active':
        abort(409, description='Attendance QR codes are only available for active events.')
    public_base = app.config.get('PUBLIC_BASE_URL')
    if not _valid_invitation_base_url(public_base):
        abort(503, description='Configure a reachable HTTPS PUBLIC_BASE_URL before generating attendance QR codes.')
    now = _india_now_naive()
    expiry = (event.end_time or event.date or now) + timedelta(days=2)
    if expiry <= now:
        abort(409, description='Attendance QR codes are only available for upcoming events or recently ended events.')
    active_tokens = EventQrToken.query.filter(
        EventQrToken.event_id == event.id,
        EventQrToken.revoked_at.is_(None),
        EventQrToken.expires_at > now,
    ).with_for_update().all()
    for active_token in active_tokens:
        active_token.revoked_at = now
    token = secrets.token_urlsafe(32)
    qr_record = EventQrToken(
        event_id=event.id,
        token_hash=_token_digest(token),
        expires_at=expiry,
        created_at=now,
    )
    db.session.add(qr_record)
    db.session.commit()
    checkin_url = urljoin(
        public_base.rstrip('/') + '/',
        url_for('qr_checkin', event_id=event.id, token=token).lstrip('/'),
    )
    image = qrcode.make(checkin_url)
    output = BytesIO()
    image.save(output, format='PNG')
    output.seek(0)
    response = send_file(output, mimetype='image/png', download_name=f'event-{event.id}-check-in.png')
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/events/<int:event_id>/check-in/<token>', methods=['GET', 'POST'])
@login_required
def qr_checkin(event_id, token):
    if not _user_has_role(current_user, 'Volunteer'):
        if request.method == 'POST':
            return jsonify(ok=False, message='Only volunteer accounts can use event attendance QR codes.'), 403
        abort(403, description='Only volunteer accounts can check in.')
    event = db.session.get(Event, event_id)
    if event is None:
        if request.method == 'POST':
            return jsonify(ok=False, message='This event QR code is invalid or expired.'), 404
        abort(404)
    qr_record = EventQrToken.query.filter_by(
        event_id=event_id, token_hash=_token_digest(token)
    ).first()
    if not qr_record or qr_record.revoked_at or qr_record.expires_at <= _india_now_naive():
        if request.method == 'POST':
            return jsonify(ok=False, message='This event QR code is invalid, expired, or revoked.'), 410
        abort(404)
    assignment = Assignment.query.filter_by(
        event_id=event_id, volunteer_id=current_user.id, confirmed=1
    ).with_for_update().first()
    if not assignment:
        if request.method == 'POST':
            return jsonify(ok=False, message='A confirmed assignment for this event is required.'), 403
        abort(403, description='A confirmed assignment is required to check in.')
    if request.method == 'POST':
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(
                ok=False,
                message='Current GPS coordinates are required to verify attendance.',
            ), 400
        latitude = _validated_coordinate(payload.get('latitude'), -90, 90)
        longitude = _validated_coordinate(payload.get('longitude'), -180, 180)
        if latitude is None or longitude is None:
            return jsonify(
                ok=False,
                message='Valid current GPS coordinates are required to verify attendance.',
            ), 400

        geofence = _event_geofence(event)
        if geofence is None:
            return jsonify(
                ok=False,
                message='This event has no valid GPS location and attendance radius configured.',
            ), 409
        event_latitude, event_longitude, radius = geofence
        distance = _haversine_distance_meters(
            event_latitude, event_longitude, latitude, longitude
        )
        rounded_distance = round(distance, 1)
        if distance > radius:
            return jsonify(
                ok=False,
                message='You are outside the permitted attendance area.',
                distance_meters=rounded_distance,
                radius_meters=radius,
            ), 403

        requested_action = payload.get('action')
        if requested_action not in (None, 'check_in', 'check_out'):
            return jsonify(ok=False, message='The attendance action is invalid.'), 400
        existing = Attendance.query.filter_by(
            assignment_id=assignment.id
        ).with_for_update().first()
        has_qr_checkin = bool(
            existing and (
                existing.check_in_at
                or AttendanceAudit.query.filter_by(
                    assignment_id=assignment.id,
                    action='event_qr',
                ).first()
            )
        )
        if requested_action is None:
            if existing is None:
                action = 'check_in'
            elif has_qr_checkin and existing.check_out_at is None:
                action = 'check_out'
            else:
                return jsonify(
                    ok=False,
                    message='Attendance has already been recorded for this event.',
                    distance_meters=rounded_distance,
                ), 409
        else:
            action = requested_action

        if action == 'check_in' and existing is not None:
            return jsonify(
                ok=False,
                message='Check-in has already been recorded for this event.',
                distance_meters=rounded_distance,
            ), 409
        if action == 'check_out':
            if existing is None or not has_qr_checkin:
                return jsonify(
                    ok=False,
                    message='A verified check-in is required before check-out.',
                    distance_meters=rounded_distance,
                ), 409
            if existing.status != 'Present':
                return jsonify(
                    ok=False,
                    message='Check-out requires a Present attendance status.',
                    distance_meters=rounded_distance,
                ), 409
            if existing.check_out_at is not None:
                return jsonify(
                    ok=False,
                    message='Check-out has already been recorded for this event.',
                    distance_meters=rounded_distance,
                ), 409

        try:
            if action == 'check_in':
                record = _record_attendance(
                    assignment,
                    'Present',
                    current_user.id,
                    action='event_qr',
                )
                record.check_in_at = record.recorded_at
                action_at = record.check_in_at
                next_action = 'check_out'
                message = 'Attendance accepted. Check-in recorded.'
            else:
                action_at = _utc_now_naive()
                if existing.check_in_at is None:
                    existing.check_in_at = existing.recorded_at
                existing.check_out_at = action_at
                db.session.add(AttendanceAudit(
                    attendance_id=existing.id,
                    assignment_id=assignment.id,
                    event_id=event.id,
                    volunteer_id=current_user.id,
                    changed_by=current_user.id,
                    action='event_qr_checkout',
                    previous_status=existing.status,
                    new_status=existing.status,
                    created_at=action_at,
                ))
                record = existing
                next_action = None
                message = 'Attendance accepted. Check-out recorded.'
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(
                ok=False,
                message='Attendance was already recorded by another request.',
            ), 409
        except Exception:
            db.session.rollback()
            app.logger.exception(
                'Event QR attendance save failed event_id=%s volunteer_id=%s',
                event.id,
                current_user.id,
            )
            return jsonify(
                ok=False,
                message='Attendance could not be saved. Please try again.',
            ), 500

        return jsonify(
            ok=True,
            message=message,
            action=action,
            next_action=next_action,
            distance_meters=rounded_distance,
            radius_meters=radius,
            recorded_at=_india_iso(action_at),
        )

    existing = Attendance.query.filter_by(
        assignment_id=assignment.id
    ).first()
    has_qr_checkin = bool(
        existing and (
            existing.check_in_at
            or AttendanceAudit.query.filter_by(
                assignment_id=assignment.id,
                action='event_qr',
            ).first()
        )
    )
    attendance_action = None
    if existing is None:
        attendance_action = 'check_in'
    elif has_qr_checkin and existing.check_out_at is None:
        attendance_action = 'check_out'
    return render_template(
        'volunteer/qr_checkin.html',
        event=event,
        attendance_action=attendance_action,
        already_checked_in=existing is not None and attendance_action is None,
        geofence_configured=_event_geofence(event) is not None,
        expires_at=qr_record.expires_at,
    )


@app.route('/organizer/events/<int:event_id>/attendance/scan-volunteer')
@login_required
def organizer_attendance_scanner(event_id):
    if not _user_has_role(current_user, 'Organizer'):
        abort(403)
    event = _organizer_event_or_403(event_id)
    return render_template('organizer/scan_volunteer_qr.html', event=event)


@app.route('/organizer/events/<int:event_id>/attendance/scan', methods=['POST'])
@login_required
def organizer_scan_volunteer_qr(event_id):
    if not _user_has_role(current_user, 'Organizer'):
        abort(403)
    event = _organizer_event_or_403(event_id)
    payload = request.get_json(silent=True) or {}
    token = payload.get('token')
    if not isinstance(token, str) or not token or len(token) > 256:
        return jsonify(ok=False, message='The volunteer QR code is invalid.'), 400
    now = _india_now_naive()
    qr_record = VolunteerQrToken.query.filter_by(
        token_hash=_token_digest(token),
        revoked_at=None,
    ).with_for_update().first()
    if not qr_record:
        return jsonify(ok=False, message='The volunteer QR code is invalid or revoked.'), 404
    if qr_record.expires_at <= now:
        return jsonify(ok=False, message='The volunteer QR code has expired.'), 410
    assignment = Assignment.query.filter_by(
        event_id=event.id,
        volunteer_id=qr_record.volunteer_id,
        confirmed=1,
    ).with_for_update().first()
    if not assignment:
        return jsonify(
            ok=False,
            message='This volunteer does not have a confirmed assignment for this event.',
        ), 403
    if Attendance.query.filter_by(assignment_id=assignment.id).with_for_update().first():
        return jsonify(ok=False, message='Attendance has already been recorded.'), 409
    try:
        record = _record_attendance(
            assignment,
            'Present',
            current_user.id,
            action='volunteer_qr',
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(ok=False, message='Attendance has already been recorded.'), 409
    except Exception:
        db.session.rollback()
        app.logger.exception(
            'Volunteer QR attendance save failed event_id=%s assignment_id=%s',
            event.id,
            assignment.id,
        )
        return jsonify(ok=False, message='Attendance could not be saved. Please try again.'), 500
    volunteer = db.session.get(User, qr_record.volunteer_id)
    return jsonify(
        ok=True,
        message='Volunteer attendance successful.',
        volunteer_name=volunteer.name if volunteer else 'Volunteer',
        recorded_at=_india_iso(record.recorded_at),
    )


@app.route('/organizer/events/<int:event_id>/reports')
@login_required
def organizer_event_report(event_id):
    event = _organizer_event_or_403(event_id)
    return render_template(
        'organizer/report.html', event=event, metrics=_attendance_metrics(event),
    )


@app.route('/organizer/events/<int:event_id>/reports.csv')
@login_required
def organizer_event_report_csv(event_id):
    event = _organizer_event_or_403(event_id)
    metrics = _attendance_metrics(event)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Event', 'Required', 'Assigned', 'Confirmed', 'Vacant', 'Present', 'Absent', 'Attendance percentage'])
    writer.writerow([
        event.title, metrics['required'], metrics['assigned'], metrics['confirmed'],
        metrics['vacant'], metrics['present'], metrics['absent'],
        metrics['attendance_percentage'],
    ])
    writer.writerow([])
    writer.writerow([
        'Task', 'Required', 'Assigned', 'Confirmed', 'Vacant',
        'Present', 'Absent', 'Attendance percentage',
    ])
    for task in metrics['task_rows']:
        writer.writerow([
            task['task'], task['required'], task['assigned'], task['confirmed'],
            task['vacant'], task['present'], task['absent'],
            task['attendance_percentage'],
        ])
    return Response(
        output.getvalue(), mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=event-{event.id}-attendance.csv'},
    )


@app.route('/volunteer/events/<int:event_id>/photo-verification', methods=['POST'])
@login_required
def volunteer_submit_photo_verification(event_id):
    if current_user.role != 'Volunteer':
        abort(403)
    event = db.get_or_404(Event, event_id)
    assignment = Assignment.query.filter_by(
        event_id=event.id, volunteer_id=current_user.id
    ).first()
    photo = VolunteerPhoto.query.filter_by(user_id=current_user.id).first()
    if not assignment or assignment.confirmed != 1 or not photo or not photo.verification_consent:
        abort(403)
    pending = PhotoVerification.query.filter_by(
        event_id=event.id, volunteer_id=current_user.id, status='Pending'
    ).first()
    if pending:
        flash('A photo verification request is already awaiting review.', 'info')
        return redirect(url_for('volunteer_assignments'))
    try:
        live_path = _private_upload('live_photo')
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('volunteer_assignments'))
    if not live_path:
        flash('Choose a live photo to submit for manual verification.', 'warning')
        return redirect(url_for('volunteer_assignments'))
    db.session.add(PhotoVerification(
        event_id=event.id,
        volunteer_id=current_user.id,
        live_photo_path=live_path,
    ))
    db.session.commit()
    flash('Photo submitted for organizer manual review. No automated face matching is performed.', 'success')
    return redirect(url_for('volunteer_assignments'))


@app.route('/organizer/events/<int:event_id>/photo-verifications')
@login_required
def organizer_photo_verifications(event_id):
    event = _organizer_event_or_403(event_id)
    reviews = db.session.query(PhotoVerification, User).join(
        User, PhotoVerification.volunteer_id == User.id
    ).filter(PhotoVerification.event_id == event.id).order_by(PhotoVerification.created_at.desc()).all()
    volunteer_ids = {user.id for _, user in reviews}
    volunteer_photos = {
        photo.user_id: photo for photo in VolunteerPhoto.query.filter(
            VolunteerPhoto.user_id.in_(volunteer_ids)
        ).all()
    } if volunteer_ids else {}
    return render_template(
        'organizer/photo_verifications.html', event=event, reviews=reviews,
        volunteer_photos=volunteer_photos,
    )


@app.route('/organizer/photo-verifications/<int:verification_id>/<action>', methods=['POST'])
@login_required
def organizer_review_photo(verification_id, action):
    if not _user_has_role(current_user, 'Organizer') or action not in ('Verified', 'Reviewed', 'Uncertain', 'Rejected'):
        abort(403)
    review = db.get_or_404(PhotoVerification, verification_id)
    _organizer_event_or_403(review.event_id)
    if review.status != 'Pending':
        flash('This photo has already been reviewed.', 'info')
    else:
        review.status = action
        review.reviewed_by = current_user.id
        review.reviewed_at = _now_naive()
        db.session.commit()
        flash(
            'Volunteer identity verified.' if action in ('Verified', 'Reviewed')
            else 'Manual photo review saved.',
            'success',
        )
    return redirect(url_for('organizer_photo_verifications', event_id=review.event_id))



@app.route('/private-photos/<path:filename>')
@login_required
def private_photo(filename):
    allowed = current_user.role == 'Admin'
    profile_photo = VolunteerPhoto.query.filter_by(photo_path=filename).first()
    verification = PhotoVerification.query.filter_by(live_photo_path=filename).first()
    if profile_photo and profile_photo.user_id == current_user.id:
        allowed = True
    if verification and verification.volunteer_id == current_user.id:
        allowed = True
    if _user_has_role(current_user, 'Organizer'):
        authorized_profile = None
        if profile_photo:
            authorized_profile = db.session.query(PhotoVerification.id).join(
                Event, PhotoVerification.event_id == Event.id
            ).filter(
                PhotoVerification.volunteer_id == profile_photo.user_id,
                Event.organizer_id == current_user.id,
            ).first()
        allowed = bool(
            (verification and Event.query.filter_by(
                id=verification.event_id, organizer_id=current_user.id
            ).first())
            or authorized_profile
        )
    if not allowed or os.path.basename(filename) != filename:
        abort(404)
    response = send_file(os.path.join(app.config['UPLOAD_FOLDER'], filename), mimetype='image/jpeg')
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/health')
def health():
    """Health check endpoint - verifies MySQL connection with SELECT 1."""
    try:
        db.session.execute(db.text('SELECT 1'))
        return {'status': 'healthy', 'database': 'connected'}, 200
    except Exception:
        app.logger.exception('Health check could not connect to the database')
        return {'status': 'unhealthy', 'database': 'disconnected', 'error': 'Database unavailable'}, 500

@app.route('/profile')
@login_required
def profile():
    """User profile viewing and editing."""
    if current_user.role == 'Volunteer':
        profile = VolunteerProfile.query.filter_by(user_id=current_user.id).first()
    elif _user_has_role(current_user, 'Organizer'):
        profile = OrganizerProfile.query.filter_by(user_id=current_user.id).first()
    else:
        profile = None
    photo = VolunteerPhoto.query.filter_by(user_id=current_user.id).first() if current_user.role == 'Volunteer' else None
    return render_template('profile.html', user=current_user, profile=profile, photo=photo)

@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def profile_edit():
    """Edit user profile."""
    if current_user.role == 'Volunteer':
        profile = VolunteerProfile.query.filter_by(user_id=current_user.id).first()
    elif _user_has_role(current_user, 'Organizer'):
        profile = OrganizerProfile.query.filter_by(user_id=current_user.id).first()
    else:
        profile = None
    photo = VolunteerPhoto.query.filter_by(user_id=current_user.id).first() if current_user.role == 'Volunteer' else None

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        if not name or len(name) > 100 or len(phone) > 20:
            flash('Enter a name (100 characters or fewer) and a phone number of at most 20 characters.', 'danger')
            return render_template('profile_edit.html', user=current_user, profile=profile, photo=photo)
        current_user.name = name
        current_user.phone = phone or None

        if current_user.role == 'Volunteer' and profile:
            profile.address = request.form.get('address', '').strip()[:200]
            profile.skills = request.form.get('skills', '').strip()[:5000]
            profile.experience = request.form.get('experience', '').strip()[:5000]
            profile.availability = request.form.get('availability', '').strip()[:100]
            photo = VolunteerPhoto.query.filter_by(user_id=current_user.id).first()
            try:
                new_photo_path = _private_upload()
            except ValueError as exc:
                flash(str(exc), 'danger')
                return render_template('profile_edit.html', user=current_user, profile=profile, photo=photo)
            if new_photo_path:
                if photo is None:
                    photo = VolunteerPhoto(user_id=current_user.id, photo_path=new_photo_path)
                    db.session.add(photo)
                else:
                    photo.photo_path = new_photo_path
            consent_requested = request.form.get('photo_verification_consent') == 'yes'
            if consent_requested and photo is None:
                flash('Upload a profile photo before consenting to photo verification.', 'warning')
                return render_template('profile_edit.html', user=current_user, profile=profile, photo=photo)
            if photo:
                photo.verification_consent = consent_requested
        elif _user_has_role(current_user, 'Organizer') and profile:
            profile.organization_name = request.form.get('organization_name', '').strip()[:150]
            profile.organization_description = request.form.get('organization_description', '').strip()[:5000]

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('Profile update failed for user %s', current_user.id)
            flash('Your profile could not be saved. Please try again.', 'danger')
            return render_template('profile_edit.html', user=current_user, profile=profile, photo=photo)
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('profile'))

    return render_template('profile_edit.html', user=current_user, profile=profile, photo=photo)

# Organizer Event Management
@app.route('/organizer/events/create', methods=['GET', 'POST'])
@login_required
def organizer_create_event():
    """Create a new event."""
    if not _user_has_role(current_user, 'Organizer'):
        abort(403)

    form = EventForm()
    if form.validate_on_submit():
        try:
            task_specs = _parse_event_tasks(form.tasks.data, form.volunteer_count.data)
        except ValueError as exc:
            form.tasks.errors.append(str(exc))
            return render_template('organizer/create_event.html', form=form)
        event = Event(
            title=form.title.data,
            description=form.description.data,
            location=form.location.data,
            gps_latitude=form.gps_latitude.data,
            gps_longitude=form.gps_longitude.data,
            attendance_radius_m=int(form.attendance_radius_m.data),
            date=form.date.data,
            start_time=form.start_time.data,
            end_time=form.end_time.data,
            required_skills=form.required_skills.data or '',
            volunteer_count=form.volunteer_count.data,
            status='Active',
            organizer_id=current_user.id
        )
        db.session.add(event)
        try:
            db.session.flush()
            db.session.add_all([
                EventTask(
                    event_id=event.id,
                    name=task['name'],
                    required_skill=task['skill'],
                    positions=task['positions'],
                ) for task in task_specs
            ])
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('Could not save event for organizer %s', current_user.id)
            flash('The event could not be saved. Please check the details and try again.', 'danger')
            return render_template('organizer/create_event.html', form=form), 500
        try:
            sent, failed = _start_event_invitation_process(event)
        except Exception:
            db.session.rollback()
            app.logger.exception('Automatic volunteer selection failed for event %s', event.id)
            flash(
                f'Event "{event.title}" was created, but automatic invitations could not be prepared. '
                'Check the event invitation page and application logs.',
                'warning',
            )
            return redirect(url_for('organizer_event_invitations', event_id=event.id))
        flash(f'Event "{event.title}" created successfully.', 'success')
        _flash_invitation_action_result(event, sent, failed)
        return redirect(url_for('organizer_event_invitations', event_id=event.id))

    return render_template('organizer/create_event.html', form=form)


def _organizer_event_or_403(event_id):
    event = db.get_or_404(Event, event_id)
    if not _user_has_role(current_user, 'Organizer') or event.organizer_id != current_user.id:
        abort(403)
    return event


@app.route('/organizer/events/<int:event_id>/edit', methods=['GET', 'POST'])
@login_required
def organizer_edit_event(event_id):
    event = _organizer_event_or_403(event_id)
    form = EventForm(obj=event)
    current_tasks = EventTask.query.filter_by(event_id=event.id, is_active=True).order_by(EventTask.id).all()
    if request.method == 'GET':
        form.attendance_radius_m.data = str(event.attendance_radius_m or 100)
        form.tasks.data = '\n'.join(
            f'{task.name} | {task.required_skill or ""} | {task.positions}'
            for task in current_tasks
        )
    elif 'attendance_radius_m' not in request.form:
        form.attendance_radius_m.data = str(event.attendance_radius_m or 100)
    if form.validate_on_submit():
        try:
            task_specs = _parse_event_tasks(form.tasks.data, form.volunteer_count.data)
        except ValueError as exc:
            form.tasks.errors.append(str(exc))
            return render_template('organizer/create_event.html', form=form, event=event)
        for field in (
            'title', 'description', 'location', 'gps_latitude', 'gps_longitude',
            'date', 'start_time', 'end_time', 'required_skills', 'volunteer_count',
        ):
            setattr(event, field, getattr(form, field).data)
        event.attendance_radius_m = int(form.attendance_radius_m.data)
        for task in current_tasks:
            task.is_active = False
        db.session.add_all([
            EventTask(event_id=event.id, name=task['name'], required_skill=task['skill'], positions=task['positions'])
            for task in task_specs
        ])
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('Could not update event %s', event.id)
            flash('The event could not be updated. Please try again.', 'danger')
            return render_template('organizer/create_event.html', form=form, event=event), 500
        flash('Event updated successfully.', 'success')
        return redirect(url_for('organizer_events'))
    return render_template('organizer/create_event.html', form=form, event=event)


@app.route('/organizer/events/<int:event_id>/status', methods=['POST'])
@login_required
def organizer_update_event_status(event_id):
    event = _organizer_event_or_403(event_id)
    status = request.form.get('status', '')
    if status not in ('Active', 'Completed', 'Cancelled'):
        abort(400)
    previous_status = event.status
    event.status = status
    if status != 'Active':
        invitations = EventInvitation.query.filter(
            EventInvitation.event_id == event.id,
            EventInvitation.status.in_(('Sent', 'Queued', 'Dispatching', 'DeliveryFailed')),
        ).all()
        for invitation in invitations:
            invitation.status = 'Cancelled'
            invitation.next_attempt_at = None
            if invitation.assignment_id:
                assignment = db.session.get(Assignment, invitation.assignment_id)
                if assignment and assignment.confirmed == 0:
                    assignment.confirmed = -1
    db.session.commit()
    if status == 'Active' and previous_status != 'Active':
        sent, failed = _start_event_invitation_process(event)
        flash('Event activated.', 'success')
        _flash_invitation_action_result(event, sent, failed)
    else:
        flash('Event status updated.', 'success')
    return redirect(url_for('organizer_events'))


@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    if current_user.role != 'Admin':
        abort(403)
    settings = db.session.get(PlatformSettings, 1)
    form = SettingsForm(obj=settings) if settings else SettingsForm(platform_name='CVMS')
    if form.validate_on_submit():
        if settings is None:
            settings = PlatformSettings(id=1)
            db.session.add(settings)
        settings.platform_name = form.platform_name.data.strip()
        settings.support_email = (form.support_email.data or '').strip() or None
        settings.contact_phone = (form.contact_phone.data or '').strip() or None
        settings.about_text = (form.about_text.data or '').strip() or None
        settings.updated_by = current_user.id
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('Platform settings save failed for admin %s', current_user.id)
            flash('Settings could not be saved. Please try again.', 'danger')
        else:
            flash('Platform settings saved.', 'success')
            return redirect(url_for('admin_settings'))
    return render_template('admin/settings.html', form=form, settings=settings)

@app.route('/admin/events')
@login_required
def admin_events():
    if current_user.role != 'Admin':
        abort(403)
    status = request.args.get('status', '').strip()
    query = Event.query
    if status in ('Active', 'Completed', 'Cancelled'):
        query = query.filter_by(status=status)
    events = query.order_by(Event.date.desc()).all()
    owners = {user.id: user for user in User.query.filter(User.id.in_([event.organizer_id for event in events])).all()} if events else {}
    application_counts = {event.id: Application.query.filter_by(event_id=event.id).count() for event in events}
    return render_template('admin/events.html', events=events, owners=owners, application_counts=application_counts, status=status)

@app.route('/admin/reports')
@login_required
def admin_reports():
    if current_user.role != 'Admin':
        abort(403)
    stats = {
        'total_users': User.query.count(),
        'volunteers': User.query.filter_by(role='Volunteer').count(),
        'organizers': User.query.filter_by(role='Organizer').count(),
        'events': Event.query.count(),
        'applications': Application.query.count(),
        'assignments': Assignment.query.count(),
        'attendance_records': Attendance.query.count(),
    }
    status_counts = {status: Event.query.filter_by(status=status).count() for status in ('Active', 'Completed', 'Cancelled')}
    monthly = db.session.query(db.func.strftime('%Y-%m', Event.date), db.func.count(Event.id)).group_by(
        db.func.strftime('%Y-%m', Event.date)
    ).order_by(db.func.strftime('%Y-%m', Event.date)).all() if db.engine.dialect.name == 'sqlite' else db.session.query(
        db.func.date_format(Event.date, '%Y-%m'), db.func.count(Event.id)
    ).group_by(db.func.date_format(Event.date, '%Y-%m')).order_by(db.func.date_format(Event.date, '%Y-%m')).all()
    return render_template('admin/reports.html', stats=stats, status_counts=status_counts, monthly=monthly)

@app.route('/admin/reports/export.csv')
@login_required
def admin_reports_export():
    if current_user.role != 'Admin':
        abort(403)
    start_text, end_text = request.args.get('start', ''), request.args.get('end', '')
    query = Event.query
    try:
        if start_text:
            query = query.filter(Event.date >= datetime.combine(date.fromisoformat(start_text), datetime.min.time()))
        if end_text:
            query = query.filter(Event.date < datetime.combine(date.fromisoformat(end_text) + timedelta(days=1), datetime.min.time()))
    except ValueError:
        abort(400, description='Dates must use YYYY-MM-DD.')
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Event ID', 'Title', 'Date', 'Status', 'Organizer ID', 'Applications', 'Assignments'])
    for event in query.order_by(Event.date.asc()).all():
        writer.writerow([event.id, event.title, event.date.isoformat() if event.date else '', event.status, event.organizer_id,
                         Application.query.filter_by(event_id=event.id).count(), Assignment.query.filter_by(event_id=event.id).count()])
    return Response(output.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=cvms-events-report.csv'})

@app.route('/admin/users')
@login_required
def admin_users():
    """Admin user management - search, filter, view users."""
    if current_user.role != 'Admin':
        abort(403)

    search = request.args.get('search', '')
    role_filter = request.args.get('role', '')
    status_filter = request.args.get('status', '')

    query = User.query

    if search:
        query = query.filter(
            db.or_(
                User.name.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%')
            )
        )

    if role_filter:
        query = query.filter(User.role == role_filter)

    if status_filter == 'active':
        query = query.filter(User.is_active == 1)
    elif status_filter == 'inactive':
        query = query.filter(User.is_active == 0)

    users = query.order_by(User.created_at.desc()).all()

    return render_template('admin/users.html', users=users, search=search,
                           role_filter=role_filter, status_filter=status_filter)

@app.route('/admin/users/<int:user_id>/toggle', methods=['POST'])
@login_required
def admin_toggle_user(user_id):
    """Activate/deactivate a user account."""
    if current_user.role != 'Admin':
        abort(403)

    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash('You cannot deactivate your own account.', 'danger')
        return redirect(url_for('admin_users'))

    user.is_active = 1 - user.is_active
    db.session.commit()
    action = 'activated' if user.is_active else 'deactivated'
    flash(f'User {user.name} has been {action}.', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/users/<int:user_id>')
@login_required
def admin_user_detail(user_id):
    """View user details."""
    if current_user.role != 'Admin':
        abort(403)

    user = db.get_or_404(User, user_id)
    return render_template('admin/user_detail.html', user=user)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        admin_email = os.environ.get('INITIAL_ADMIN_EMAIL', 'admin@admin.com')
        if not User.query.filter_by(email=admin_email).first():
            admin_password = os.environ.get('INITIAL_ADMIN_PASSWORD')
            if not admin_password or len(admin_password) < 12:
                raise RuntimeError('Set INITIAL_ADMIN_PASSWORD before starting with a new database.')
            admin = User(name='Admin', email=admin_email, role='Admin')
            admin.set_password(admin_password)
            db.session.add(admin)
            db.session.commit()
    app.run(debug=os.environ.get('FLASK_DEBUG', '').lower() == 'true')
