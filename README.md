\# Community Volunteer Management System (CVMS)



A web-based platform designed to connect volunteers with community events through intelligent volunteer matching, automated invitations, QR code attendance, and GPS-based verification.



\## Project Overview



The Community Volunteer Management System (CVMS) simplifies volunteer registration, event creation, volunteer selection, communication, and attendance management.



The system provides separate dashboards and functionalities for Administrators, Organizers, and Volunteers.



\## Technologies Used



\- \*\*Frontend:\*\* HTML, CSS, JavaScript, Bootstrap

\- \*\*Backend:\*\* Python, Flask

\- \*\*Database:\*\* MySQL

\- \*\*Authentication:\*\* Flask-Login

\- \*\*Forms and Validation:\*\* Flask-WTF, WTForms

\- \*\*Security:\*\* Werkzeug password hashing, CSRF protection

\- \*\*Version Control:\*\* Git and GitHub



\## User Roles



\### 1. Administrator

\- Manage users and system activities.

\- Manage organizers and volunteers.

\- Monitor events and system operations.



\### 2. Organizer

\- Register and manage an organizer account.

\- Create and manage community events.

\- Specify the number of volunteers required.

\- Send volunteer invitations.

\- Monitor attendance and event reports.



\### 3. Volunteer

\- Register and maintain a volunteer profile.

\- View available opportunities.

\- Receive and respond to event invitations.

\- Participate in assigned events.

\- Check in and check out using QR attendance.



\## Main Features



\- Separate registration and login for volunteers and organizers.

\- Role-based dashboards.

\- Event creation and management.

\- Intelligent volunteer matching and ranking.

\- Automated email invitations.

\- Invitation expiration and backup volunteer workflow.

\- QR code-based attendance.

\- GPS-based location verification.

\- Attendance check-in and check-out.

\- Optional photo verification with volunteer consent.

\- Attendance reports and CSV export.

\- Secure authentication and access control.



\## Volunteer Matching Algorithm



The system uses a weighted matching score:



\*\*Matching Score = (S × 0.40) + (E × 0.25) + (A × 0.20) + (V × 0.15)\*\*



Where:



\- S = Skills matching (40%)

\- E = Experience matching (25%)

\- A = Availability matching (20%)

\- V = Previous attendance performance (15%)



Eligible volunteers are ranked according to their matching scores.



\## Attendance Management



The system supports QR-based attendance with GPS verification.



\- QR tokens are securely stored as hashes.

\- QR codes have expiration and replacement controls.

\- Volunteers must have a confirmed assignment to use event attendance scanning.

\- GPS verification checks whether the volunteer is within the configured event attendance radius.

\- Check-in and check-out records support attendance tracking.



\## Project Structure



\- `app.py` – Main Flask application.

\- `config.py` – Application configuration.

\- `forms.py` – Form definitions and validation.

\- `database.py` – Database-related operations, if included in the project.

\- `templates/` – HTML templates.

\- `static/` – CSS, JavaScript, and static assets.

\- `tests/` – Automated tests.

\- `scripts/` – Supporting scripts.

\- `SMART\_VOLUNTEER\_SYSTEM.md` – Additional system documentation.

\- `migrate\_\*.py` – Database migration scripts.



\## Installation and Setup



\### 1. Clone the repository



```bash

git clone https://github.com/vinayviju/Community-Volunteer-Management-System-.git

```



\### 2. Open the project folder



```bash

cd Community-Volunteer-Management-System-

```



\### 3. Create a virtual environment



```bash

python -m venv venv

```



Activate it on Windows:



```bash

venv\\Scripts\\activate

```



\### 4. Install dependencies



```bash

pip install -r requirements.txt

```



\### 5. Configure the environment



Create and configure your `.env` file with the required database, application security, and email settings.



Do not upload passwords, secret keys, or private configuration files to GitHub.



\### 6. Initialize the database



Configure MySQL and run the database initialization or migration scripts required by your project.



\### 7. Run the application



```bash

python app.py

```



Open your browser:



```text

http://127.0.0.1:5000

```



\## Testing



Run the automated tests using:



```bash

pytest

```



\## Future Enhancements



\- Mobile application integration.

\- Advanced volunteer analytics.

\- Improved event recommendation.

\- More notification options.

\- Enhanced reporting and dashboards.



\## Repository



GitHub: https://github.com/vinayviju/Community-Volunteer-Management-System-



\## Conclusion



The Community Volunteer Management System provides a centralized platform for managing community volunteering activities. It improves volunteer selection, event coordination, communication, and attendance tracking through automation and location-based verification.

