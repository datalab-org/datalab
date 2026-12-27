import pytest


@pytest.mark.dependency()
def test_directories_list(client, unauthenticated_client, unverified_client, deactivated_client):
    response = client.get("/list-remote-directories")
    assert response.json
    toplevel = response.json["data"][0]
    assert toplevel["type"] == "toplevel"
    assert toplevel["status"] == "updated"

    response = unauthenticated_client.get("/list-remote-directories")
    assert response.status_code == 401
    response = unverified_client.get("/list-remote-directories")
    assert response.status_code == 401
    response = deactivated_client.get("/list-remote-directories")
    assert response.status_code == 401

    response = client.get("/remotes")
    assert response.json
    toplevel = response.json["data"][0]
    assert toplevel["type"] == "toplevel"
    assert toplevel["status"] == "cached"

    response = unauthenticated_client.get("/remotes")
    assert response.status_code == 401
    response = unverified_client.get("/remotes")
    assert response.status_code == 401
    response = deactivated_client.get("/remotes")
    assert response.status_code == 401


@pytest.mark.dependency(depends=["test_directories_list"])
def test_single_directory(client):
    response = client.get("/remotes/example_data?invalidate_cache=1")
    assert response.json
    toplevel = response.json["data"]
    assert toplevel["type"] == "toplevel"
    # even though `invalidate_cache` is set to 1, the directory is cached
    # because it was just updated in the previous test and the min age is 1
    assert toplevel["status"] == "cached"

    response = client.get("/remotes/example/data?invalidate_cache=0")
    assert response.json
    toplevel = response.json["data"]
    assert toplevel["type"] == "toplevel"
    assert toplevel["status"] == "cached"


@pytest.mark.parametrize(
    "client_fixture", ["unauthenticated_client", "unverified_client", "deactivated_client"]
)
@pytest.mark.parametrize("remote", ["example_data", "example/data", "not_a_remote"])
def test_single_directory_requires_active_user(request, client_fixture, remote):
    """As with the full listing, only active users can list a single remote; other users
    should not be able to tell whether a remote with a given name exists."""
    response = request.getfixturevalue(client_fixture).get(f"/remotes/{remote}")
    assert response.status_code == 401
    assert "data" not in response.json
