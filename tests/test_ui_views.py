def _login_as(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = str(user.id)
        session['_fresh'] = True


def test_public_pages_render(client):
    assert client.get('/').status_code == 302
    assert client.get('/').headers['Location'].endswith('/login')
    assert client.get('/home').status_code == 200
    assert client.get('/login').status_code == 200
    assert client.get('/register').status_code == 200


def test_organizer_dashboard_and_event_form_render(client, organizer_user):
    _login_as(client, organizer_user)
    assert client.get('/organizer/dashboard').status_code == 200
    response = client.get('/organizer/events/create')
    assert response.status_code == 200
    assert b'Event details' in response.data
    assert b'title' in response.data


def test_volunteer_dashboard_renders_with_db_backed_counts(client, volunteer_user):
    _login_as(client, volunteer_user)
    response = client.get('/volunteer/dashboard')
    assert response.status_code == 200
    assert b'Available Events' in response.data
    assert b'Make a difference' in response.data or b'No active events' in response.data


def test_admin_dashboard_renders(client, admin_user):
    _login_as(client, admin_user)
    response = client.get('/admin/dashboard')
    assert response.status_code == 200
    assert b'Admin Dashboard' in response.data
