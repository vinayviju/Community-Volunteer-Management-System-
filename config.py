import os
import secrets
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'mysql+pymysql://root@localhost/volunteer_management'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    UPLOAD_FOLDER = os.environ.get(
        'PRIVATE_UPLOAD_FOLDER',
        os.path.join(os.path.dirname(__file__), 'instance', 'private_uploads'),
    )
    SMTP_HOST = os.environ.get('SMTP_HOST')
    SMTP_PORT = int(os.environ.get('SMTP_PORT', '587'))
    SMTP_USERNAME = os.environ.get('SMTP_USERNAME')
    SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD')
    SMTP_SENDER = os.environ.get('SMTP_SENDER')
    SMTP_USE_TLS = os.environ.get('SMTP_USE_TLS', 'true').lower() == 'true'
    PUBLIC_BASE_URL = (os.environ.get('PUBLIC_BASE_URL') or '').strip() or None
    ALLOW_LOCAL_INVITATION_URLS = os.environ.get('ALLOW_LOCAL_INVITATION_URLS', 'false').lower() == 'true'
    MATCH_WEIGHTS = {
        'skill': 0.40,
        'experience': 0.25,
        'availability': 0.20,
        'verified_evidence': 0.15,
    }
