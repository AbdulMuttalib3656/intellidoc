API = "/api/v1"


def test_setup_status_flips_after_bootstrap(client):
    assert client.get(f"{API}/auth/setup-status").json()["needs_setup"] is True
    r = client.post(
        f"{API}/auth/bootstrap-admin",
        json={"email": "boss@example.com", "full_name": "Boss", "password": "bosspass1"},
    )
    assert r.status_code == 201
    assert r.json()["role"] == "admin"
    assert client.get(f"{API}/auth/setup-status").json()["needs_setup"] is False


def test_bootstrap_only_works_once(client, admin):
    r = client.post(
        f"{API}/auth/bootstrap-admin",
        json={"email": "intruder@example.com", "full_name": "X", "password": "intruder1"},
    )
    assert r.status_code == 403


def test_login_wrong_password_and_unknown_email_look_the_same(client, admin):
    a = client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "nope12345"})
    b = client.post(f"{API}/auth/login", json={"email": "ghost@example.com", "password": "nope12345"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_weak_password_rejected(client, admin):
    r = client.post(
        f"{API}/admin/users",
        headers=admin,
        json={"email": "weak@example.com", "full_name": "Weak", "password": "allletters"},
    )
    assert r.status_code == 422
    assert "digit" in r.json()["detail"]


def test_refresh_token_cannot_be_used_as_access_token(client, admin):
    r = client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "adminpass1"})
    refresh = r.json()["refresh_token"]
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {refresh}"}).status_code == 401
    r2 = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200
    # and an access token can't be used to refresh
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": r2.json()["access_token"]}).status_code == 401


def test_password_change_revokes_old_tokens(client, make_user):
    headers = make_user("pat@example.com", "patpass11")
    old_refresh = client.post(f"{API}/auth/login", json={"email": "pat@example.com", "password": "patpass11"}).json()[
        "refresh_token"
    ]
    r = client.post(
        f"{API}/auth/change-password",
        headers=headers,
        json={"current_password": "patpass11", "new_password": "newpass22"},
    )
    assert r.status_code == 200
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    new_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get(f"{API}/auth/me", headers=new_headers).status_code == 200


def test_deactivated_user_is_locked_out_immediately(client, admin, make_user):
    headers = make_user("sam@example.com", "sampass11")
    me = client.get(f"{API}/auth/me", headers=headers).json()
    assert client.patch(f"{API}/admin/users/{me['id']}", headers=admin, json={"is_active": False}).status_code == 200
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "sam@example.com", "password": "sampass11"})
    assert r.status_code == 403


def test_last_admin_cannot_be_demoted(client, admin):
    me = client.get(f"{API}/auth/me", headers=admin).json()
    r = client.patch(f"{API}/admin/users/{me['id']}", headers=admin, json={"role": "user"})
    assert r.status_code == 400


def test_regular_user_cannot_reach_admin_routes(client, make_user):
    headers = make_user()
    assert client.get(f"{API}/admin/users", headers=headers).status_code == 403
    assert client.get(f"{API}/admin/stats", headers=headers).status_code == 403
