from flask import g


def test_login_page_shows_two_distinct_role_panels(client):
    response = client.get('/login')
    assert response.status_code == 200
    assert b'Volunteer sign in' in response.data
    assert b'Organizer sign in' in response.data
    assert b'value="Volunteer"' in response.data
    assert b'value="Organizer"' in response.data


def test_volunteer_and_organizer_panels_route_to_correct_dashboards(client, app, volunteer_user, organizer_user):
    with app.app_context():
        g.pop('_login_user', None)
        volunteer_response = client.post('/login', data={
            'account_type': 'Volunteer', 'email': volunteer_user.email, 'password': 'volunteer123'
        })
        assert volunteer_response.status_code == 302
        assert volunteer_response.location.endswith('/volunteer/dashboard')
        client.get('/logout')
        g.pop('_login_user', None)
        organizer_response = client.post('/login', data={
            'account_type': 'Organizer', 'email': organizer_user.email, 'password': 'organizer123'
        })
        assert organizer_response.status_code == 302
        assert organizer_response.location.endswith('/organizer/dashboard')


def test_role_panel_rejects_other_account_type(client, app, organizer_user):
    with app.app_context():
        g.pop('_login_user', None)
        response = client.post('/login', data={
            'account_type': 'Volunteer', 'email': organizer_user.email, 'password': 'organizer123'
        })
        assert response.status_code == 200
        assert b'Invalid volunteer email or password' in response.data
