from getpass import getpass
from app import app, db, User

with app.app_context():
    admin = User.query.filter_by(email="admin@admin.com").first()

    if not admin:
        print("Admin account not found.")
    else:
        password = getpass("Enter new admin password (minimum 12 characters): ")
        confirm = getpass("Confirm new password: ")

        if len(password) < 12:
            print("Password must contain at least 12 characters.")
        elif password != confirm:
            print("Passwords do not match.")
        else:
            admin.set_password(password)
            db.session.commit()
            print("Existing admin password updated successfully.")
