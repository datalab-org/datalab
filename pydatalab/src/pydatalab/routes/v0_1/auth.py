"""This module implements functionality for authenticating users
via OAuth2 providers and JWT, and associating these identities
with their local accounts.

"""

import datetime
import os
import re
import secrets
from hashlib import sha512
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import jwt
from bson import ObjectId
from flask import Blueprint, Response, g, jsonify, redirect, request, session
from flask_dance.consumer import OAuth2ConsumerBlueprint, oauth_authorized, oauth_before_login
from flask_login import current_user, login_user, logout_user
from flask_login.utils import LocalProxy
from markupsafe import escape
from pymongo.errors import DuplicateKeyError
from werkzeug.exceptions import BadRequest, Conflict, Forbidden, NotFound, Unauthorized

from pydatalab.config import CONFIG
from pydatalab.errors import UserRegistrationForbidden
from pydatalab.feature_flags import FEATURE_FLAGS
from pydatalab.logger import LOGGER, mask_email, mask_emails_in_text
from pydatalab.login import get_by_id, require_opened_as_page
from pydatalab.models.people import AccountStatus, Identity, IdentityType, Person
from pydatalab.mongo import flask_mongo, insert_pydantic_model_fork_safe
from pydatalab.permissions import ApiKey, authenticate, exclude_api_key
from pydatalab.send_email import send_mail

__all__ = ("AUTH", "OAUTH", "OAUTH_PROXIES")

KEY_LENGTH: int = 32
LINK_EXPIRATION: datetime.timedelta = datetime.timedelta(hours=1)

TESTING_EMAIL_DOMAIN: str = "datalab.test"
"""The reserved domain (RFC 2606) for test users, which are the only users that can log in
with magic-link tokens minted outside of email (e.g., by invoke tasks), and only when
`CONFIG.TESTING` is enabled. As the domain cannot receive email, these accounts can never
belong to a real person."""
OAUTH_NEXT_SESSION_KEY_PREFIX = "oauth_next_"
OAUTH_NEXT_MAX_LENGTH = 2048
REMEMBER_ME_SESSION_KEY = "remember_me"
EMAIL_MAX_LENGTH = 254
"""The maximum length of an email address that can receive mail (RFC 5321)."""


def _oauth_next_session_key(provider_name: str) -> str:
    return f"{OAUTH_NEXT_SESSION_KEY_PREFIX}{provider_name}"


def _is_safe_oauth_next_path(next_path: str | None) -> bool:
    """Return whether an OAuth redirect target is a local UI path."""
    if (
        not next_path
        or len(next_path) > OAUTH_NEXT_MAX_LENGTH
        or not next_path.startswith("/")
        or next_path.startswith("//")
        or "\\" in next_path
        or not next_path.isprintable()
    ):
        return False

    parsed_path = urlsplit(next_path)
    return not parsed_path.scheme and not parsed_path.netloc


def _redirect_to_referer() -> Response:
    """Redirect back to the referring UI page when no `APP_URL` is configured.

    Any magic-link `token` is removed from the referer's query string, as the UI
    would otherwise immediately send the browser straight back to the API, causing
    a redirect loop (when the UI and API share an origin, browsers send the full
    URL, including the token, as the referer).

    """
    referer = request.headers.get("Referer")
    if referer:
        parsed = urlsplit(referer)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            query = urlencode(
                [
                    (key, value)
                    for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                    if key != "token"
                ]
            )
            return redirect(urlunsplit(parsed._replace(query=query)), 307)
    return redirect(CONFIG.ROOT_PATH or "/", 307)


def make_github_blueprint(
    client_id=None,
    client_secret=None,
    *,
    authorization_url_params=None,
    scope=None,
    redirect_url=None,
    redirect_to=None,
    login_url=None,
    authorized_url=None,
    session_class=None,
    storage=None,
    rule_kwargs=None,
):
    """
    Make a blueprint for authenticating with GitHub using OAuth 2. This requires
    a client ID and client secret from GitHub. You should either pass them to
    this constructor, or make sure that your Flask application config defines
    them, using the variables :envvar:`GITHUB_OAUTH_CLIENT_ID` and
    :envvar:`GITHUB_OAUTH_CLIENT_SECRET`.

    Args:
        client_id (str): The client ID for your application on GitHub.
        client_secret (str): The client secret for your application on GitHub
        scope (str, optional): comma-separated list of scopes for the OAuth token
        redirect_url (str): the URL to redirect to after the authentication
            dance is complete
        redirect_to (str): if ``redirect_url`` is not defined, the name of the
            view to redirect to after the authentication dance is complete.
            The actual URL will be determined by :func:`flask.url_for`
        login_url (str, optional): the URL path for the ``login`` view.
            Defaults to ``/github``
        authorized_url (str, optional): the URL path for the ``authorized`` view.
            Defaults to ``/github/authorized``.
        session_class (class, optional): The class to use for creating a
            Requests session. Defaults to
            :class:`~flask_dance.consumer.requests.OAuth2Session`.
        storage: A token storage class, or an instance of a token storage
                class, to use for this blueprint. Defaults to
                :class:`~flask_dance.consumer.storage.session.SessionStorage`.
        rule_kwargs (dict, optional): Additional arguments that should be passed when adding
            the login and authorized routes. Defaults to ``None``.

    :rtype: :class:`~flask_dance.consumer.OAuth2ConsumerBlueprint`
    :returns: A :doc:`blueprint <flask:blueprints>` to attach to your Flask app.
    """
    github_bp = OAuth2ConsumerBlueprint(
        "github",
        __name__,
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        base_url="https://api.github.com/",
        authorization_url="https://github.com/login/oauth/authorize",  # noqa: S105
        authorization_url_params=authorization_url_params,
        token_url="https://github.com/login/oauth/access_token",  # noqa: S106
        redirect_url=redirect_url,
        redirect_to=redirect_to,
        login_url=login_url,
        authorized_url=authorized_url,
        session_class=session_class,
        storage=storage,
        rule_kwargs=rule_kwargs,
    )
    github_bp.from_config["client_id"] = "GITHUB_OAUTH_CLIENT_ID"
    github_bp.from_config["client_secret"] = "GITHUB_OAUTH_CLIENT_SECRET"  # noqa: S105

    @github_bp.before_app_request
    def set_applocal_session():
        g.flask_dance_github = github_bp.session

    return github_bp


github = LocalProxy(lambda: g.flask_dance_github)


def make_google_blueprint(
    client_id=None,
    client_secret=None,
    *,
    scope=None,
    offline=False,
    reprompt_consent=False,
    reprompt_select_account=False,
    redirect_url=None,
    redirect_to=None,
    login_url=None,
    authorized_url=None,
    session_class=None,
    storage=None,
    hosted_domain=None,
    rule_kwargs=None,
):
    """
    Make a blueprint for authenticating with Google using OAuth 2. This requires
    a client ID and client secret from Google. You should either pass them to
    this constructor, or make sure that your Flask application config defines
    them, using the variables :envvar:`GOOGLE_OAUTH_CLIENT_ID` and
    :envvar:`GOOGLE_OAUTH_CLIENT_SECRET`.

    Args:
        client_id (str): The client ID for your application on Google
        client_secret (str): The client secret for your application on Google
        scope (str, optional): comma-separated list of scopes for the OAuth token.
            Defaults to the "https://www.googleapis.com/auth/userinfo.profile" scope.
        offline (bool): Whether to request `offline access
            <https://developers.google.com/accounts/docs/OAuth2WebServer#offline>`_
            for the OAuth token. Defaults to False
        reprompt_consent (bool): If True, force Google to re-prompt the user
            for their consent, even if the user has already given their
            consent. Defaults to False
        reprompt_select_account (bool): If True, force Google to re-prompt the select account page,
            even if there is a single logged-in user. Defaults to False
        redirect_url (str): the URL to redirect to after the authentication
            dance is complete
        redirect_to (str): if ``redirect_url`` is not defined, the name of the
            view to redirect to after the authentication dance is complete.
            The actual URL will be determined by :func:`flask.url_for`
        login_url (str, optional): the URL path for the ``login`` view.
            Defaults to ``/google``
        authorized_url (str, optional): the URL path for the ``authorized`` view.
            Defaults to ``/google/authorized``.
        session_class (class, optional): The class to use for creating a
            Requests session. Defaults to
            :class:`~flask_dance.consumer.requests.OAuth2Session`.
        storage: A token storage class, or an instance of a token storage
                class, to use for this blueprint. Defaults to
                :class:`~flask_dance.consumer.storage.session.SessionStorage`.
        hosted_domain (str, optional): The domain of the G Suite user. Used to indicate that the account selection UI
            should be optimized for accounts at this domain. Note that this only provides UI optimization, and requires
            response validation (see warning).
        rule_kwargs (dict, optional): Additional arguments that should be passed when adding
            the login and authorized routes. Defaults to ``None``.

    .. _google_hosted_domain_warning:
    .. warning::
       The ``hosted_domain`` argument **only provides UI optimization**. Don't rely on this argument to control
       who can access your application. You must verify that the ``hd`` claim of the response ID token matches the
       ``hosted_domain`` argument passed to ``make_google_blueprint``.

    :rtype: :class:`~flask_dance.consumer.OAuth2ConsumerBlueprint`
    :returns: A :doc:`blueprint <flask:blueprints>` to attach to your Flask app.
    """
    scope = scope or ["https://www.googleapis.com/auth/userinfo.profile"]
    authorization_url_params = {}
    prompt_params = []
    auto_refresh_url = None
    if offline:
        authorization_url_params["access_type"] = "offline"
        auto_refresh_url = "https://accounts.google.com/o/oauth2/token"
    if reprompt_consent:
        prompt_params.append("consent")
    if reprompt_select_account:
        prompt_params.append("select_account")
    if prompt_params:
        prompt_params = " ".join(prompt_params)
        authorization_url_params["prompt"] = prompt_params
    if hosted_domain:
        authorization_url_params["hd"] = hosted_domain
    google_bp = OAuth2ConsumerBlueprint(
        "google",
        __name__,
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        base_url="https://www.googleapis.com/",
        authorization_url="https://accounts.google.com/o/oauth2/auth",
        token_url="https://accounts.google.com/o/oauth2/token",  # noqa: S106
        auto_refresh_url=auto_refresh_url,
        redirect_url=redirect_url,
        redirect_to=redirect_to,
        login_url=login_url,
        authorized_url=authorized_url,
        authorization_url_params=authorization_url_params,
        session_class=session_class,
        storage=storage,
        rule_kwargs=rule_kwargs,
    )
    google_bp.from_config["client_id"] = "GOOGLE_OAUTH_CLIENT_ID"
    google_bp.from_config["client_secret"] = "GOOGLE_OAUTH_CLIENT_SECRET"  # noqa: S105

    @google_bp.before_app_request
    def set_applocal_session():
        g.flask_dance_google = google_bp.session

    return google_bp


google = LocalProxy(lambda: g.flask_dance_google)


def make_microsoft_blueprint(
    client_id=None,
    client_secret=None,
    *,
    scope=None,
    redirect_url=None,
    redirect_to=None,
    login_url=None,
    authorized_url=None,
    session_class=None,
    storage=None,
    rule_kwargs=None,
):
    """
    Make a blueprint for authenticating with Microsoft using OAuth 2. This requires
    a client ID and client secret from Microsoft. You should either pass them to
    this constructor, or make sure that your Flask application config defines
    them, using the variables :envvar:`MICROSOFT_OAUTH_CLIENT_ID` and
    :envvar:`MICROSOFT_OAUTH_CLIENT_SECRET`.

    Args:
        client_id (str): The client ID for your application on Microsoft.
        client_secret (str): The client secret for your application on Microsoft.
        scope (str, optional): comma-separated list of scopes for the OAuth token.
            Defaults to ``["openid", "email", "profile"]``.
        redirect_url (str): the URL to redirect to after the authentication
            dance is complete.
        redirect_to (str): if ``redirect_url`` is not defined, the name of the
            view to redirect to after the authentication dance is complete.
            The actual URL will be determined by :func:`flask.url_for`
        login_url (str, optional): the URL path for the ``login`` view.
            Defaults to ``/microsoft``
        authorized_url (str, optional): the URL path for the ``authorized`` view.
            Defaults to ``/microsoft/authorized``.
        session_class (class, optional): The class to use for creating a
            Requests session. Defaults to
            :class:`~flask_dance.consumer.requests.OAuth2Session`.
        storage: A token storage class, or an instance of a token storage
                class, to use for this blueprint. Defaults to
                :class:`~flask_dance.consumer.storage.session.SessionStorage`.
        rule_kwargs (dict, optional): Additional arguments that should be passed when adding
            the login and authorized routes. Defaults to ``None``.

    :rtype: :class:`~flask_dance.consumer.OAuth2ConsumerBlueprint`
    :returns: A :doc:`blueprint <flask:blueprints>` to attach to your Flask app.
    """
    scope = scope or ["openid", "email", "profile"]

    microsoft_bp = OAuth2ConsumerBlueprint(
        "microsoft",
        __name__,
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        base_url="https://graph.microsoft.com/",
        authorization_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",  # noqa: S106
        redirect_url=redirect_url,
        redirect_to=redirect_to,
        login_url=login_url,
        authorized_url=authorized_url,
        session_class=session_class,
        storage=storage,
        rule_kwargs=rule_kwargs,
    )
    microsoft_bp.from_config["client_id"] = "MICROSOFT_OAUTH_CLIENT_ID"
    microsoft_bp.from_config["client_secret"] = "MICROSOFT_OAUTH_CLIENT_SECRET"  # noqa: S105

    @microsoft_bp.before_app_request
    def set_applocal_session():
        g.flask_dance_microsoft = microsoft_bp.session

    return microsoft_bp


microsoft = LocalProxy(lambda: g.flask_dance_microsoft)


def make_orcid_blueprint(
    client_id=None,
    client_secret=None,
    *,
    authorization_url_params=None,
    scope=None,
    redirect_url=None,
    redirect_to=None,
    login_url=None,
    authorized_url=None,
    session_class=None,
    storage=None,
    rule_kwargs=None,
    sandbox=False,
):
    """
    Make a blueprint for authenticating with ORCID (https://orcid.org)
    using OAuth2.

    This requires a client ID and client secret from ORCID. You should
    either pass them to this constructor, or make sure that your Flask
    application config defines them, using the variables
    :envvar:`ORCID_OAUTH_CLIENT_ID` and :envvar:`ORCID_OAUTH_CLIENT_SECRET`.

    The ORCID Sandbox API (https://sandbox.orcid.org) will be used if
    the ``sandbox`` argument is set to true.

    Args:
        client_id (str): The client ID for your application on ORCID.
        client_secret (str): The client secret for your application on ORCID
        scope (str, optional): comma-separated list of scopes for the OAuth token
        redirect_url (str): the URL to redirect to after the authentication
            dance is complete
        redirect_to (str): if ``redirect_url`` is not defined, the name of the
            view to redirect to after the authentication dance is complete.
            The actual URL will be determined by :func:`flask.url_for`
        login_url (str, optional): the URL path for the ``login`` view.
            Defaults to ``/orcid``
        authorized_url (str, optional): the URL path for the ``authorized`` view.
            Defaults to ``/orcid/authorized``.
        session_class (class, optional): The class to use for creating a
            Requests session. Defaults to
            :class:`~flask_dance.consumer.requests.OAuth2Session`.
        storage: A token storage class, or an instance of a token storage
                class, to use for this blueprint. Defaults to
                :class:`~flask_dance.consumer.storage.session.SessionStorage`.
        rule_kwargs (dict, optional): Additional arguments that should be passed when adding
            the login and authorized routes. Defaults to ``None``.
        sandbox (bool): Whether to use the ORCID sandbox instead of the production API.

    :rtype: :class:`~flask_dance.consumer.OAuth2ConsumerBlueprint`
    :returns: A :doc:`blueprint <flask:blueprints>` to attach to your Flask app.
    """

    base_url = "https://api.orcid.org"
    authorization_url = "https://orcid.org/oauth/authorize"
    token_url = "https://orcid.org/oauth/token"  # noqa: S105
    if sandbox:
        base_url = "https://api.sandbox.orcid.org"
        authorization_url = "https://sandbox.orcid.org/oauth/authorize"
        token_url = "https://sandbox.orcid.org/oauth/token"  # noqa: S105

    orcid_bp = OAuth2ConsumerBlueprint(
        "orcid",
        __name__,
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        base_url=base_url,
        authorization_url=authorization_url,
        authorization_url_params=authorization_url_params,
        token_url=token_url,
        redirect_url=redirect_url,
        redirect_to=redirect_to,
        login_url=login_url,
        authorized_url=authorized_url,
        session_class=session_class,
        storage=storage,
        rule_kwargs=rule_kwargs,
    )
    orcid_bp.from_config["client_id"] = "ORCID_OAUTH_CLIENT_ID"
    orcid_bp.from_config["client_secret"] = "ORCID_OAUTH_CLIENT_SECRET"  # noqa: S105

    @orcid_bp.before_app_request
    def set_applocal_session():
        g.flask_dance_orcid = orcid_bp.session

    return orcid_bp


orcid = LocalProxy(lambda: g.flask_dance_orcid)


def wrapped_login_user(*args, **kwargs):
    was_authenticated = current_user.is_authenticated
    login_user(*args, **kwargs)
    remember = bool(session.pop(REMEMBER_ME_SESSION_KEY, False))
    # Sessions end when the browser closes (e.g., on shared machines), unless the user
    # opted in to "remember me" at login, in which case they last for `CONFIG.SESSION_LIFETIME`.
    # This is set explicitly on each new login so it does not carry over from a previous session.
    if not was_authenticated:
        session.permanent = remember


EMAIL_BLUEPRINT = Blueprint("email", __name__)

AUTH = Blueprint("auth", __name__)

OAUTH: dict[IdentityType, Blueprint] = {
    IdentityType.ORCID: make_orcid_blueprint(
        scope="openid",
        authorization_url_params={"prompt": "login"},
        sandbox=os.environ.get("OAUTH_ORCID_SANDBOX", False),
    ),
    IdentityType.GITHUB: make_github_blueprint(
        authorization_url_params={"prompt": "select_account"},
        scope="read:org,read:user",
    ),
    IdentityType.EMAIL: EMAIL_BLUEPRINT,
    IdentityType.GOOGLE: make_google_blueprint(
        scope=["openid", "email", "https://www.googleapis.com/auth/userinfo.profile"],
        reprompt_select_account=True,
    ),
    IdentityType.MICROSOFT: make_microsoft_blueprint(
        scope=["openid", "email", "profile", "User.Read"],
    ),
}
"""A dictionary of Flask blueprints corresponding to the supported OAuth providers."""

OAUTH_PROXIES: dict[IdentityType, LocalProxy] = {
    IdentityType.ORCID: orcid,
    IdentityType.GITHUB: github,
    IdentityType.GOOGLE: google,
    IdentityType.MICROSOFT: microsoft,
}
"""A dictionary of proxy objects (c.f. Flask context locals) corresponding
to the supported OAuth2 providers, and can be used to make further authenticated
requests out to the providers.
"""


def _check_email_domain(email: str, allow_list: list[str] | None) -> bool:
    """Checks whether the provided email address is allowed to
    register an account based on the configured domain allow list.

    If the configured allow list is None, any email address is allowed to register.
    If it is an empty list, no email addresses are allowed to register.

    If the user already exists, they will be allowed to login either way.

    Each allowed domain matches email addresses at exactly that domain, or at any
    subdomain of it (e.g., `example.org` matches `example.org` and `sub.example.org`,
    but not `notexample.org`). Matching is case-insensitive. An entry with a leading
    dot (e.g., `.example.org`) matches only subdomains.

    Parameters:
        email: The email address to check.
        allow_list: The list of allowed domains.

    Returns:
        Whether the email address is allowed to register an account.

    """
    if allow_list is None:
        return True

    if not allow_list:
        return False

    domain = email.rsplit("@", 1)[-1].strip().lower().rstrip(".")
    if not domain:
        return False

    for allowed in allow_list:
        allowed = allowed.strip().lower().rstrip(".")
        if not allowed:
            continue
        # An entry with a leading dot (e.g., `.example.org`) only matches subdomains.
        if allowed.startswith("."):
            if domain.endswith(allowed):
                return True
        # Otherwise, match the domain itself or any subdomain of it, but only on a
        # whole-label boundary, so that `example.org` does not match `notexample.org`.
        elif domain == allowed or domain.endswith("." + allowed):
            return True

    return False


def _loggable_identifier(identifier: str, identity_type: str | IdentityType) -> str:
    """Returns the identifier of an identity as it may be logged, i.e., with email
    addresses masked."""
    if identity_type == IdentityType.EMAIL:
        return mask_email(identifier)
    return identifier


def _is_login_only(identity_type: str | IdentityType) -> bool:
    """Whether the given identity type is configured to only allow logging in to (or
    connecting to) existing accounts, rather than registering new ones."""
    return IdentityType(identity_type) in (CONFIG.LOGIN_ONLY_AUTH_METHODS or [])


def find_user_with_identity(
    identifier: str,
    identity_type: str | IdentityType,
    verify: bool = False,
    verified_only: bool = False,
) -> Person | None:
    """Look up the given identity in the users database.

    Parameters:
        identifier: The identifier of the identity to look up.
        identity_type: The type of the identity to look up.
        verify: Whether to mark the identity as verified if it is found.
        verified_only: Whether to ignore identities that have not been verified,
            e.g., contact emails that a user has added to their profile but whose
            ownership has not been proven.

    """
    identity_match: dict = {"identifier": identifier, "identity_type": identity_type}
    if verified_only:
        identity_match["verified"] = True
    user = flask_mongo.db.users.find_one({"identities": {"$elemMatch": identity_match}})
    if user:
        person = Person(**user)
        identity_indices: list[int] = [
            ind
            for ind, _ in enumerate(person.identities)
            if (_.identity_type == identity_type and _.identifier == identifier)
        ]
        if len(identity_indices) != 1:
            raise BadRequest("Unexpected error: multiple or no identities matched the OAuth token.")

        identity_index = identity_indices[0]

        if verify and not person.identities[identity_index].verified:
            flask_mongo.db.users.update_one(
                {"_id": ObjectId(person.immutable_id)},
                {"$set": {f"identities.{identity_index}.verified": True}},
            )

        return person

    return None


def _release_unverified_email_claims(email: str, keep_user_id: str | None = None) -> None:
    """Remove unverified email identities for the given address from all accounts
    (other than `keep_user_id`, if provided).

    Adding a contact email to a profile stores it as an unverified identity, without
    any proof that the user owns the address. Such a claim must never grant access to
    the account holding it, nor block the real owner of the address from using it, so
    it is released whenever ownership of the address is proven elsewhere.

    """
    query: dict = {
        "identities": {
            "$elemMatch": {
                "identity_type": IdentityType.EMAIL,
                "identifier": email,
                "verified": {"$ne": True},
            }
        }
    }
    if keep_user_id is not None:
        query["_id"] = {"$ne": ObjectId(keep_user_id)}

    for user in flask_mongo.db.users.find(query, {"_id": 1, "contact_email": 1}):
        LOGGER.warning(
            "Releasing unverified email identity %s from user %s",
            mask_email(email),
            str(user["_id"]),
        )
        update: dict = {
            "$pull": {
                "identities": {
                    "identity_type": IdentityType.EMAIL,
                    "identifier": email,
                    "verified": {"$ne": True},
                }
            }
        }
        if user.get("contact_email") == email:
            update["$set"] = {"contact_email": None}
        flask_mongo.db.users.update_one({"_id": user["_id"]}, update)


def find_create_or_modify_user(
    identifier: str,
    identity_type: str | IdentityType,
    identity_name: str,
    display_name: str | None = None,
    verified: bool = False,
    create_account: bool | AccountStatus = False,
    verified_only: bool = False,
) -> None:
    """Search for a user account with the given identifier and identity type, creating
    or connecting one if it does not exist.

        1. Find any user with the given identity, if found, return it.
        2. If no user exists, check if there is currently a user logged in:
            - If so, attach the identity to the current user.
            - If not, create an entry in the user database with this identity.
        3. Log in as the user for this session.

    Parameters:
        verified_only: Whether to only match accounts on which this identity has
            already been verified, so that an unverified claim on the identity (e.g., a
            contact email added to another profile) can never be used to log in to the
            account holding it.

    """

    def attach_identity_to_user(
        user_id: str,
        identity: Identity,
        use_display_name: bool = False,
        use_contact_email: bool = False,
    ) -> None:
        """Associates an OAuth ID with a user entry in the database.

        This function is currently brittle and would need to be updated
        if the corresponding `Person` schema changes due to the hard-coded
        field names.

        Parameters:
            user_id: The database ID of the user as a string.
            identity: The identity to associate.
            use_display_name: Whether to set the user's top-level display name with a
                display name provided by this identity.
            use_contact_email: Whether to set the user's top-level contact email with
                an email address provided by this identity.

        Raises:
            RuntimeError: If the update was unsuccessful.

        """
        update = {"$push": {"identities": identity.model_dump()}}
        if use_display_name and identity and identity.display_name:
            update["$set"] = {"display_name": identity.display_name}

        if use_contact_email and identity.identity_type is IdentityType.EMAIL and identity.verified:
            update["$set"] = {"contact_email": identity.identifier}

        result = flask_mongo.db.users.update_one(
            {"_id": ObjectId(user_id)},
            update,
        )

        if result.matched_count != 1:
            raise BadRequest(
                f"Attempted to modify user {user_id} but performed {result.matched_count} updates. Results:\n{result.raw_result}"
            )

    user = find_user_with_identity(
        identifier, identity_type, verify=True, verified_only=verified_only
    )

    # If no user was found in the database with the OAuth ID, make or modify one:
    if not user:
        identity = Identity(
            identifier=identifier,
            identity_type=identity_type,
            name=identity_name,
            display_name=display_name,
            verified=verified,
        )

        # If there is currently a user logged in who has gone through OAuth with a new identity,
        # then update the user database with the identity
        if current_user.is_authenticated:
            attach_identity_to_user(
                current_user.id,
                identity,
                use_display_name=True if current_user.display_name is None else False,
                use_contact_email=True if current_user.contact_email is None else False,
            )
            current_user.refresh()
            user = current_user.person

        # If there is no current authenticated user, make one with the current OAuth identity
        else:
            if not create_account or _is_login_only(identity_type):
                raise UserRegistrationForbidden

            if isinstance(create_account, bool):
                account_status = AccountStatus.UNVERIFIED
            else:
                account_status = create_account

            user = Person.new_user_from_identity(
                identity, use_display_name=True, account_status=account_status
            )
            LOGGER.debug(
                "Inserting new %s user with %s identity %s into database",
                user.account_status,
                identity_type,
                _loggable_identifier(identifier, identity_type),
            )
            try:
                inserted_id = insert_pydantic_model_fork_safe(user, "users")
            except DuplicateKeyError:
                # Another account has claimed this identity since it was looked up
                # (e.g., an unverified contact email added concurrently); never log in to
                # that account, and ask the user to retry, which releases such claims
                LOGGER.warning(
                    "Could not create account for %s identity %s as it is held by another account",
                    identity_type,
                    _loggable_identifier(identifier, identity_type),
                )
                raise Conflict(
                    "This identity is currently claimed by another account; please try signing in again."
                )
            login_user = get_by_id(inserted_id)
            if login_user is None:
                raise RuntimeError("Failed to insert user into database")

            user = login_user.person

            # Send email notification to admins
            _send_admin_email_notification(user)

    if user is not None and user.account_status == AccountStatus.DEACTIVATED:
        _send_admin_email_notification(user)

    # Log the user into the session with this identity
    if user is not None:
        login_user = get_by_id(user.immutable_id)
        wrapped_login_user(login_user)


def _validate_magic_link_request(email: str, referrer: str) -> None:
    if CONFIG.DISABLE_MAGIC_LINK_AUTH:
        raise Forbidden("Magic-link authentication is disabled for this datalab instance.")

    if not email:
        raise BadRequest("No email provided")

    # This is reachable without authentication, so the length is checked first and the pattern
    # can only split an address in one way (at each `@` and `.`) to avoid excessive backtracking
    if (
        not isinstance(email, str)
        or len(email) > EMAIL_MAX_LENGTH
        or not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", email)
    ):
        raise BadRequest("Invalid email provided.")

    if not referrer:
        raise BadRequest("Referrer address not provided, please contact the datalab administrator")

    if not CONFIG.APP_URL:
        raise Forbidden(
            "Magic-link authentication is unavailable as this datalab instance has no `APP_URL` configured."
        )

    # The emailed link is always built from `APP_URL`, never from the client-supplied referrer,
    # so a mismatch is not dangerous in itself, but may indicate an attempt to exploit
    # GHSA-g5xr-w7m6-97wv (magic links sent to arbitrary hosts) or a misconfigured `APP_URL`.
    if urlsplit(str(referrer)).netloc.lower() != urlsplit(CONFIG.APP_URL).netloc.lower():
        LOGGER.warning(
            "Magic-link request for %s with referrer %r that does not match APP_URL, from %s (User-Agent %r)",
            mask_email(email),
            referrer,
            request.headers.get("X-Forwarded-For", request.remote_addr),
            request.headers.get("User-Agent"),
        )


def _generate_and_store_token(
    email: str,
    intent: str = "register",
    remember: bool = False,
    channel: str = "email",
    user_id: str | None = None,
) -> str:
    """Generate a JWT for the user with a short expiration and store it in the session.

    The session itself persists beyond the JWT expiration. The `exp` key is a standard
    part of JWT that PyJWT treats as an expiration time and will correctly encode the datetime.

    Args:
        email: The user's email address to include in the token.
        intent: The intent of the magic link, e.g., "register" "verify", or "login".
        remember: Whether the session created by the magic link should persist
            beyond the browser session.
        channel: How the token is delivered to the user: "email", or "cli" for tokens
            minted directly by invoke tasks, which can only be redeemed by test users
            when `CONFIG.TESTING` is enabled.
        user_id: For "verify" tokens, the ID of the account that requested the
            verification; the token can then only verify the email on that account.

    Returns:
        The generated JWT token string.

    """
    payload = {
        "exp": datetime.datetime.now(datetime.timezone.utc) + LINK_EXPIRATION,
        "email": email,
        "intent": intent,
        "remember": remember,
        "channel": channel,
    }
    if user_id is not None:
        payload["user_id"] = str(user_id)

    token = jwt.encode(
        payload,
        CONFIG.SECRET_KEY,
        algorithm="HS256",
    )

    flask_mongo.db.magic_links.insert_one(
        {
            "jwt": token,
            "channel": channel,
            "email": email,
            "created_at": datetime.datetime.now(datetime.timezone.utc),
        }
    )

    return token


def _check_user_registration_allowed(email: str) -> None:
    user = find_user_with_identity(email, IdentityType.EMAIL, verify=False, verified_only=True)

    if not user:
        if _is_login_only(IdentityType.EMAIL):
            LOGGER.warning("Did not allow %s to register an account via email", mask_email(email))
            raise Forbidden(
                f"No account found for {email}, and email cannot be used to register new accounts on this datalab instance. Please register via another method, or contact the administrator if you believe this is an error."
            )
        allowed = _check_email_domain(email, CONFIG.EMAIL_DOMAIN_ALLOW_LIST)
        if not allowed:
            LOGGER.warning("Did not allow %s to register an account", mask_email(email))
            raise Forbidden(
                f"Email address {email} is not allowed to register an account. Please contact the administrator if you believe this is an error."
            )


def _send_admin_email_notification(user: Person) -> None:
    """Sends an email notification to the admin email address when an unverified user
    attempts to register an account.

    """
    if not FEATURE_FLAGS.email_notifications:
        LOGGER.info("Email notifications are disabled; not sending unverified user notification.")
        return

    admins = flask_mongo.db.users.aggregate(
        [
            {
                "$lookup": {
                    "from": "roles",
                    "localField": "_id",
                    "foreignField": "_id",
                    "as": "role",
                }
            },
            {"$unwind": "$role"},
            {"$match": {"role.role": "admin"}},
        ]
    )

    admin_emails = [a["contact_email"] for a in admins if a.get("contact_email")]

    # Get contact emails of admin users via lookup in the roles and users collections
    if user.account_status == AccountStatus.UNVERIFIED:
        subject = "User Registration Notification"
        subject += f": {CONFIG.APP_URL}" if CONFIG.APP_URL else ""
        body = (
            f"A new user with display name {user.display_name} attempted to register an account on {CONFIG.APP_URL}.\n\n"
            "Please review the registration in your admin panel and verify the user if appropriate."
        )

    elif user.account_status == AccountStatus.DEACTIVATED:
        subject = "Deactivated User Login Notification"
        subject += f": {CONFIG.APP_URL}" if CONFIG.APP_URL else ""
        body = (
            f"A deactivated user with display name {user.display_name} has logged in to the datalab instance at {CONFIG.APP_URL}.\n\n"
            "Deactivated accounts are read-only: this user can still access their own data, but cannot make any changes. "
            "No action is required unless you wish to reactivate this user."
        )

    elif user.account_status == AccountStatus.ACTIVE:
        subject = "New User Created"
        subject += f": {CONFIG.APP_URL}" if CONFIG.APP_URL else ""
        body = (
            f"A new user with display name {user.display_name} has registered on the datalab instance at {CONFIG.APP_URL}.\n\n"
            "No action is required unless you wish to deactivate this user."
        )

    else:
        LOGGER.critical(
            "Unknown user status %s for new user %s", user.account_status, user.immutable_id
        )
        return

    try:
        for email in admin_emails:
            send_mail(email, subject, body)
    except Exception as exc:
        LOGGER.warning(
            "Failed to send unverified user notification email: %s", mask_emails_in_text(exc)
        )


def _unrequested_link_notice() -> str:
    """Returns a closing line for link emails asking recipients to report links that
    they did not request to the deployment's administrator.

    """
    contact = "the administrator of this datalab instance"
    maintainer = CONFIG.DEPLOYMENT_METADATA.maintainer if CONFIG.DEPLOYMENT_METADATA else None
    if maintainer and maintainer.contact_email:
        contact += f" ({maintainer.contact_email})"
    return f"If you did not request this link, please do not click it, and let {contact} know."


def _send_magic_link_email(email: str, token: str, purpose: str = "authorize") -> None:
    """Email a magic link containing `token` to `email`.

    The link always points at the configured `APP_URL`: it must never be built from
    any client-supplied value (e.g., a referrer or `Host` header), otherwise anyone could
    request a link for a victim's email address that sends the token to a host they control.

    """
    if not CONFIG.APP_URL:
        raise RuntimeError("Cannot send magic link emails without `APP_URL` configured.")

    app_url = CONFIG.APP_URL.rstrip("/")
    link = f"{app_url}?token={token}"
    instance_url = re.sub(r"^https?://", "", app_url)

    if purpose == "authorize":
        user = find_user_with_identity(email, IdentityType.EMAIL, verify=False, verified_only=True)
        if user is not None:
            subject = "datalab Sign-in Magic Link"
            body = f"Click the link below to sign-in to the datalab instance at {instance_url}:\n\n{link}\n\nThis link is single-use and will expire in 1 hour.\n\n{_unrequested_link_notice()}"
        else:
            subject = "datalab Registration Magic Link"
            body = f"Click the link below to register for the datalab instance at {instance_url}:\n\n{link}\n\nThis link is single-use and will expire in 1 hour.\n\n{_unrequested_link_notice()}"

    elif purpose == "verify":
        subject = "datalab Email Address Verification"
        body = f"Click the link below to verify your email address for your account on the datalab instance at {instance_url}, while signed in to that account:\n\n{link}\n\nThis link is single-use and will expire in 1 hour.\n\n{_unrequested_link_notice()}"

    else:
        LOGGER.critical("Unknown purpose %s for magic link email", purpose)
        raise RuntimeError("Unknown error occurred")

    try:
        send_mail(email, subject, body)
    except Exception as exc:
        LOGGER.warning(
            "Failed to send email to %s: %s", mask_email(email), mask_emails_in_text(exc)
        )
        raise RuntimeError("Email not sent successfully.")


@EMAIL_BLUEPRINT.route("/magic-link", methods=["POST"])
def generate_and_share_magic_link():
    """Generates a JWT-based magic link with which a user can log in, stores it
    in the database and sends it to the verified email address.

    """

    request_json = request.get_json()
    email = request_json.get("email")
    referrer = request_json.get("referrer")

    _validate_magic_link_request(email, referrer)
    _check_user_registration_allowed(email)
    remember = request_json.get("remember") is True
    token = _generate_and_store_token(email, intent="register", remember=remember)
    _send_magic_link_email(email, token)

    return jsonify({"status": "success", "message": "Email sent successfully."}), 200


def _verify_contact_email(email: str, user_id: str | None) -> None:
    """Mark the unverified email identity `email` on the account `user_id` as verified,
    provided the current session is logged in to that account.

    """
    if not user_id:
        raise BadRequest(
            "This verification link is no longer valid; please re-enter your contact email to receive a new one."
        )

    if not current_user.is_authenticated or current_user.id != user_id:
        raise Forbidden(
            "Please sign in to the account that requested this verification, then follow the link again."
        )

    result = flask_mongo.db.users.update_one(
        {
            "_id": ObjectId(user_id),
            "identities": {
                "$elemMatch": {
                    "identity_type": IdentityType.EMAIL,
                    "identifier": email,
                    "verified": {"$ne": True},
                }
            },
        },
        {"$set": {"identities.$.verified": True}},
    )
    already_verified = flask_mongo.db.users.find_one(
        {
            "_id": ObjectId(user_id),
            "identities": {
                "$elemMatch": {
                    "identity_type": IdentityType.EMAIL,
                    "identifier": email,
                    "verified": True,
                }
            },
        },
        {"_id": 1},
    )
    if result.matched_count != 1 and not already_verified:
        raise BadRequest(
            "This email address is no longer pending verification on your account; please re-enter it to receive a new link."
        )

    _release_unverified_email_claims(email, keep_user_id=user_id)
    current_user.refresh()


def _confirm_switch_user_page(email: str) -> tuple[str, dict[str, str]]:
    """Returns a page (and its headers) that asks the current user whether to sign in as the
    owner of `email` instead. The form is submitted to the URL of the login link itself.

    """
    stay_url = CONFIG.APP_URL or CONFIG.ROOT_PATH or "/"
    html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Switch account?</title></head>
<body style="font-family: sans-serif; max-width: 40em; margin: 4em auto; padding: 0 1em">
<h2>Switch account?</h2>
<p>You are signed in as <strong>{escape(current_user.display_name or "another user")}</strong>.
This link will sign you out, and sign you in as <strong>{escape(email)}</strong>.</p>
<p>If you did not request this link, stay signed in to your current account.</p>
<p><a href="{escape(stay_url)}">Stay signed in</a></p>
<form method="post">
<p><button type="submit">Switch to {escape(email)}</button></p>
</form>
</body>
</html>
"""
    headers = {
        "Content-Security-Policy": (
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
        ),
        "Cache-Control": "no-store",
    }
    return html, headers


@EMAIL_BLUEPRINT.route("/email", methods=["GET", "POST"])
def email_logged_in():
    """Endpoint for handling magic link authentication.

    - Checks the passed token for as valid JWT in the `magic_links` collection
    - If found, checks if the user with the decoded email exists in the user
    collection.
    - If not found, make the user account and verify their email address,
    - If another user is already logged in, ask them to confirm the switch first; the
    confirmation page repeats the request as a `POST`.
    - Authenticate the user for this session.

    """
    if CONFIG.DISABLE_MAGIC_LINK_AUTH:
        raise Forbidden("Magic-link authentication is disabled for this datalab instance.")

    require_opened_as_page("Login links must be opened directly in the browser.")

    args = request.args
    token = args.get("token")
    if not token:
        raise BadRequest("Token not provided")

    if not flask_mongo.db.magic_links.find_one({"jwt": token}):
        raise BadRequest("Token not found, please request a new one.")

    try:
        data = jwt.decode(
            token,
            CONFIG.SECRET_KEY,
            algorithms=["HS256"],
            options={"require": ["exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise BadRequest("Token expired, please request a new one.") from None
    except jwt.InvalidTokenError:
        raise BadRequest("Token is not valid, please request a new one.") from None

    email = data["email"]
    if not email:
        raise BadRequest("No email found; please request a new token.")

    # Tokens issued before the `channel` claim was added were all sent by email
    channel = data.get("channel", "email")
    if channel != "email":
        if not CONFIG.TESTING or not email.endswith(f"@{TESTING_EMAIL_DOMAIN}"):
            LOGGER.warning("Rejected %r login token for %s", channel, mask_email(email))
            raise Forbidden(
                f"Login tokens not sent by email are only accepted for @{TESTING_EMAIL_DOMAIN} "
                "users when the server is in testing mode."
            )
    LOGGER.info("Magic-link login for %s via %r token", mask_email(email), channel)

    # Verification links only confirm ownership of a contact email for the account that
    # requested it, and only from a session already logged in to that account; they never
    # log anyone in, so that following one cannot land the owner of the email in someone
    # else's account
    if data.get("intent") == "verify":
        _verify_contact_email(email, data.get("user_id"))
        if CONFIG.APP_URL:
            return redirect(CONFIG.APP_URL, 307)
        return _redirect_to_referer()

    # Anyone can share a link that logs in to their own account, so never switch accounts
    # without asking. Cross-origin `POST` requests are rejected for the whole app.
    if current_user.is_authenticated and request.method != "POST":
        link_user = find_user_with_identity(email, IdentityType.EMAIL, verified_only=True)
        if link_user is None or str(link_user.immutable_id) != current_user.id:
            return _confirm_switch_user_page(email)

    # A magic link always logs in as the owner of the email; log out any current user
    # so that the email is never attached to their account as a new identity
    if current_user.is_authenticated:
        logout_user()

    if data.get("remember"):
        session[REMEMBER_ME_SESSION_KEY] = True
    else:
        session.pop(REMEMBER_ME_SESSION_KEY, None)

    # If the email domain list is explicitly configured to None, this allows any
    # email address to make an active account, otherwise the email domain must match
    # the list of allowed domains and the admin must verify the user

    create_account = False

    # The domain allow list only applies to registration of new accounts; existing
    # users can always log in
    # Only verified email identities count as existing accounts; unverified contact emails
    # are claims that have not been proven and must not grant access to the account
    if data.get("intent") == "register" and not find_user_with_identity(
        email, IdentityType.EMAIL, verified_only=True
    ):
        if not _check_email_domain(email, CONFIG.EMAIL_DOMAIN_ALLOW_LIST):
            raise UserRegistrationForbidden

        create_account = AccountStatus.UNVERIFIED
        if CONFIG.EMAIL_DOMAIN_ALLOW_LIST is None and (
            CONFIG.EMAIL_AUTO_ACTIVATE_ACCOUNTS or CONFIG.AUTO_ACTIVATE_ACCOUNTS
        ):
            create_account = AccountStatus.ACTIVE

    # The owner of the email has now proven it, so release any unverified claims on it
    # by other accounts before looking up the account to log in to
    _release_unverified_email_claims(email)

    # Only log in to an account on which the email is already verified: an unverified
    # claim made concurrently with (i.e., after) the release above must not be verified
    # by, or grant access to, the owner of the email
    find_create_or_modify_user(
        email,
        IdentityType.EMAIL,
        email,
        display_name=email,
        verified=True,
        create_account=create_account,
        verified_only=True,
    )

    if request.method == "POST":
        # The next page must be loaded with `GET`, and the referer is the confirmation page
        return redirect(CONFIG.APP_URL or CONFIG.ROOT_PATH or "/", 303)
    if CONFIG.APP_URL:
        return redirect(CONFIG.APP_URL, 307)
    return _redirect_to_referer()


@oauth_authorized.connect_via(OAUTH[IdentityType.GITHUB])
def github_logged_in(blueprint, token):
    """This Flask signal hooks into any attempt to use the GitHub blueprint, and will
    make a user account with this identity if not already present in the database.

    Makes one authorized request to the GitHub API to get the user's GitHub ID,
    username and display name, without storing the OAuth token.

    """
    if not token:
        return False

    resp = blueprint.session.get("/user")
    if not resp.ok:
        return False

    github_info = resp.json()
    github_user_id = str(github_info["id"])
    username = str(github_info["login"])
    name = str(github_info["name"] if github_info["name"] is not None else github_info["login"])

    create_account: bool | AccountStatus = False
    # Use the read:org scope to check if the user is a member of at least one of the allowed orgs
    if CONFIG.GITHUB_ORG_ALLOW_LIST:
        for org in CONFIG.GITHUB_ORG_ALLOW_LIST:
            if blueprint.session.get(f"/orgs/{org}/members/{username}").ok:
                # If this person has a GH account on the org allow list, activate their account
                create_account = AccountStatus.ACTIVE
                break

    elif CONFIG.GITHUB_ORG_ALLOW_LIST is None:
        create_account = True

    if create_account and CONFIG.AUTO_ACTIVATE_ACCOUNTS:
        create_account = AccountStatus.ACTIVE

    find_create_or_modify_user(
        github_user_id,
        IdentityType.GITHUB,
        username,
        display_name=name,
        verified=True,
        create_account=create_account,
    )

    # Return false to prevent Flask-dance from trying to store the token elsewhere
    return False


@oauth_authorized.connect_via(OAUTH[IdentityType.GOOGLE])
def google_logged_in(blueprint, token):
    """This Flask signal hooks into any attempt to use the Google blueprint, and will
    make a user account with this identity if not already present in the database.

    Makes one authorized request to the Google API to get the user's Google ID,
    username and display name, without storing the OAuth token.

    """
    if not token:
        return False

    resp = blueprint.session.get("https://www.googleapis.com/oauth2/v2/userinfo")
    if not resp.ok:
        return False

    google_info = resp.json()
    google_user_id = str(google_info["id"])
    email = str(google_info.get("email", google_user_id))
    email_verified = google_info.get("verified_email") is True
    name = str(google_info.get("name", email))

    # The domain allow list only applies to registration of new accounts; existing users
    # can always log in, and `find_create_or_modify_user` will refuse to make new accounts
    # when `create_account` is False
    create_account: bool | AccountStatus = False
    # An unverified email does not prove membership of an allowed domain
    if CONFIG.EMAIL_DOMAIN_ALLOW_LIST is None or (
        email_verified and _check_email_domain(email, CONFIG.EMAIL_DOMAIN_ALLOW_LIST)
    ):
        create_account = AccountStatus.UNVERIFIED
        if CONFIG.AUTO_ACTIVATE_ACCOUNTS:
            create_account = AccountStatus.ACTIVE

    find_create_or_modify_user(
        google_user_id,
        IdentityType.GOOGLE,
        email,
        display_name=name,
        verified=True,
        create_account=create_account,
    )

    # Return false to prevent Flask-dance from trying to store the token elsewhere
    return False


@oauth_authorized.connect_via(OAUTH[IdentityType.MICROSOFT])
def microsoft_logged_in(blueprint, token):
    """This Flask signal hooks into any attempt to use the Microsoft blueprint, and will
    make a user account with this identity if not already present in the database.

    Makes one authorized request to the Microsoft Graph API to get the user's ID,
    username and display name, without storing the OAuth token.

    """
    if not token:
        return False

    resp = blueprint.session.get("https://graph.microsoft.com/v1.0/me")
    if not resp.ok:
        return False

    ms_info = resp.json()
    ms_user_id = str(ms_info["id"])
    # Microsoft can return email as "mail" or "userPrincipalName"
    email = str(ms_info.get("mail") or ms_info.get("userPrincipalName", ms_user_id))
    name = str(ms_info.get("displayName", email))

    # The domain allow list only applies to registration of new accounts; existing users
    # can always log in, and `find_create_or_modify_user` will refuse to make new accounts
    # when `create_account` is False
    create_account: bool | AccountStatus = False
    if _check_email_domain(email, CONFIG.EMAIL_DOMAIN_ALLOW_LIST):
        create_account = AccountStatus.UNVERIFIED
        if CONFIG.AUTO_ACTIVATE_ACCOUNTS:
            create_account = AccountStatus.ACTIVE

    find_create_or_modify_user(
        ms_user_id,
        IdentityType.MICROSOFT,
        email,
        display_name=name,
        verified=True,
        create_account=create_account,
    )

    # Return false to prevent Flask-dance from trying to store the token elsewhere
    return False


@oauth_authorized.connect_via(OAUTH[IdentityType.ORCID])
def orcid_logged_in(_, token):
    """This signal hooks into any attempt to use the ORCID blueprint, and will
    associate a user account with this identity if not already present in the database.

    The OAuth token is not stored alongside the user.

    """
    if not token:
        return False

    # New ORCID accounts must be activated by an admin unless configured otherwise
    create_account = AccountStatus.UNVERIFIED
    if CONFIG.AUTO_ACTIVATE_ACCOUNTS:
        create_account = AccountStatus.ACTIVE

    find_create_or_modify_user(
        token["orcid"],
        IdentityType.ORCID,
        token["orcid"],
        display_name=token.get("name", token["orcid"]),
        verified=True,
        create_account=create_account,
    )

    # Return false to prevent Flask-dance from trying to store the token elsewhere
    return False


@oauth_authorized.connect
def redirect_to_ui(blueprint, token):  # pylint: disable=unused-argument
    """Intercepts the default Flask-Dance and redirects to the referring page."""
    next_path = session.pop(_oauth_next_session_key(blueprint.name), None)
    if CONFIG.APP_URL:
        redirect_url = CONFIG.APP_URL
        if _is_safe_oauth_next_path(next_path):
            redirect_url = f"{CONFIG.APP_URL.rstrip('/')}{next_path}"
        return redirect(redirect_url, 307)
    return _redirect_to_referer()


@oauth_before_login.connect
def store_oauth_next_path(blueprint, url):  # pylint: disable=unused-argument
    """Store a safe UI path, and whether to remember the session, in the session
    before leaving for an OAuth provider."""
    session_key = _oauth_next_session_key(blueprint.name)
    session.pop(session_key, None)

    next_path = request.args.get("next")
    if _is_safe_oauth_next_path(next_path):
        session[session_key] = next_path

    session.pop(REMEMBER_ME_SESSION_KEY, None)
    if request.args.get("remember") == "1":
        session[REMEMBER_ME_SESSION_KEY] = True


@AUTH.route("/get-current-user/", methods=["GET"])
def get_authenticated_user_info():
    """Returns metadata associated with the currently authenticated user."""
    if current_user.is_authenticated:
        current_user_response = current_user.person.model_dump(mode="json")
        current_user_response["role"] = current_user.role.value
        return jsonify(current_user_response), 200

    raise Unauthorized("User must be authenticated.")


@AUTH.route("/api-keys", methods=["POST"])
@authenticate("User must be an authenticated user to request an API key.")
@exclude_api_key
def generate_user_api_key():
    """Returns metadata associated with the currently authenticated user."""

    request_json = request.get_json()

    if not request_json.get("name"):
        raise BadRequest("API key must have a name")
    new_key = secrets.token_urlsafe(KEY_LENGTH)
    access_key = ApiKey(
        name=request_json["name"],
        user=ObjectId(current_user.id),
        digest=new_key[:4] + "..." + new_key[-4:],
        hash=sha512(new_key.encode("utf-8")).hexdigest(),
        created_at=datetime.datetime.now(tz=datetime.timezone.utc),
        expires_at=None,
        version=1,
    )

    flask_mongo.db.api_keys.insert_one(access_key.model_dump())
    return jsonify({"key": new_key, "name": request_json["name"]}), 200


@AUTH.route("/api-keys", methods=["GET"])
@authenticate("User must be an authenticated user to request an API key.")
@exclude_api_key
def get_all_api_keys():
    """Returns all the api keys associated with the currently authenticated user."""
    all_api_keys = flask_mongo.db.api_keys.find(
        {"user": ObjectId(current_user.id), "type": "api_key"}, {"hash": 0, "user": 0}
    )
    # find potential legacy keys
    legacy_key = flask_mongo.db.api_keys.find_one(
        {
            "_id": ObjectId(current_user.id),
            "name": {"$exists": False},
            "digest": {"$exists": False},
            "user": {"$exists": False},
            "type": {"$exists": False},
        },
        {"hash": 0},
    )
    all_keys = list(all_api_keys)
    if legacy_key:
        legacy_key["digest"] = "Unknown"
        legacy_key["name"] = "Legacy key"
        all_keys.insert(0, legacy_key)

    return jsonify({"api_keys": all_keys}), 200


@AUTH.route("/api-keys/<api_id>", methods=["DELETE"])
@authenticate("User must be an authenticated user to revoke an API key.")
@exclude_api_key
def delete_api_key(api_id):
    """Deletes the api key associated with the given id. (After checking the user owns the key)"""
    doc = flask_mongo.db.api_keys.find_one(
        {"_id": ObjectId(api_id), "user": ObjectId(current_user.id), "type": "api_key"},
        {"user": 1},
    )
    if (not doc) and ObjectId(api_id) == ObjectId(current_user.id):
        # Deal with potential legacy key
        doc = flask_mongo.db.api_keys.find_one(
            {
                "_id": ObjectId(api_id),
                "user": {"$exists": False},
                "digest": {"$exists": False},
                "name": {"$exists": False},
                "type": {"$exists": False},
            },
        )
    if not doc:
        raise NotFound(description="API key not found.")
    result = flask_mongo.db.api_keys.delete_one({"_id": ObjectId(api_id)})

    if result.deleted_count == 1:
        return Response("", status=204)
    else:
        raise BadRequest(description="Problem deleting the key")
