<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
# Security Policy

*datalab* is typically used to store research data - much of it unpublished, some of it commercially or academically sensitive - on infrastructure operated by the research groups and consortia that use it.
This document describes how to report a vulnerability, what the software defends against, and which parts of the problem are left up to whoever deploys it.

## Reporting a vulnerability

**Please do not report security issues in public GitHub issues.**

Report privately via [GitHub's private vulnerability reporting](https://github.com/datalab-org/datalab/security/advisories/new).

Please include the affected version, a description of the issue, and ideally a proof of concept and an assessment of impact.

What to expect:

| Stage | Target |
| --- | --- |
| Acknowledgement of your report | 3 working days |
| Initial assessment and severity triage | 10 working days |
| Fix or documented mitigation for high-severity issues | 90 days from triage |

We will keep you updated as we work, credit you in the advisory unless you would
rather we didn't, and publish a GitHub Security Advisory when a fix is released, where appropriate.
Severity is assessed using a risk-based approach that considers how easy the vulnerability is to exploit, what data or systems are affected, how exposed the deployment is, and whether the vulnerability is already being exploited.
Critical vulnerabilities, or those known to be actively exploited, may require emergency mitigations, faster operator notification, and emergency releases.
If we conclude a report is not a vulnerability, we will explain why.
See [Trust boundaries and severity](#trust-boundaries-and-severity) for how we rate reports and what we consider out of scope.

### Rewards

We do not run a formal bug bounty programme.
At our discretion, we may offer a reward for reports of significant, previously unknown vulnerabilities that cross one of the trust boundaries described below.
Rewards are decided case by case, are not guaranteed, and are not offered for reports that are out of scope, duplicate a known issue, or were found by testing instances you do not operate.

*datalab* is maintained by a small academic-focused team (with commercial support
through [datalab industries ltd.](https://datalab.industries)), not a dedicated security
organisation.

We will not pursue or support legal action against researchers who act in good
faith: testing only against instances they own or have written permission to test,
avoiding access to other people's data, avoiding degradation of live services, and
giving us reasonable time to respond before disclosing publicly.

**Do not test against instances you do not operate**, including the public demo.
Most deployments hold real, unpublished research data belonging to third parties.

## Supported versions

Security fixes are typically issued for the **latest released minor version** only, though backports will be considered where there is a specific demand.
*datalab* is pre-1.0 and under active development; operators are expected to track releases reasonably closely.

## Trust model

### What the software enforces

- **Authenticated access.** Users authenticate via OAuth (Microsoft, Google, ORCID, GitHub), magic-link email, or API keys.
  Registration can be restricted by GitHub organisation membership or email domain, and accounts require admin activation by default. Accounts that are awaiting activation cannot read or write any data. Administrative users are encouraged to authenticate through an identity provider with MFA enabled.
- **Per-item and per-group permissions.** Every read and write is filtered by a permission query derived from the requesting user's identity, their group memberships, and any managed users.
  Items may inherit read access from collections they belong to; write access is never inherited.
  Inventory items (starting materials and equipment) are readable and editable by all users, unless restricted to one or more groups, in which case only members of those groups can access them.
  Deployments can set [`UNGROUPED_INVENTORY`][pydatalab.config.ServerConfig.UNGROUPED_INVENTORY] to warn users who create inventory items without a group, or to require one.
- **Hashed credentials at rest.** API keys and item access tokens are stored as hashes, never in plaintext.
- **A write audit trail.** Item edits are snapshotted as versions, attributed to the user who made them.
- **Account deletion.** Admins can irreversibly delete an account, which removes its connected identities, email addresses, API keys and management roles, and replaces its display name with a random pseudonym so that anything the user created remains intact and attributed.
  Deleted accounts can never be used to log in again, and any existing sessions are invalidated.
  Unverified accounts that nothing refers to will instead be expunged from the database entirely.

### What it does not defend against

- **Instance administrators.** An admin can read every item in the deployment via super-user mode.
  This is intentional but it means *the operator of a shared or consortium instance can see all members' data*.
  Consortia should establish who holds admin, and satisfy themselves about the governance around it, as an organisational control.
  Improved logging of administrative reads is [planned](#planned-work).
- **Plugins.** Plugins are Python packages loaded into the server process.
  They have full access to the database, the filesystem, and the network.
  **Installing a plugin is therefore deployment decision with the same weight as a code change**, and should be reviewed as one.
  There is no sandbox, and adding one is [non-trivial](#planned-work). Operators should use an approved list of plugins, keep plugin versions fixed, verify their source and maintainers, and track plugin changes and inventory.
- **Malicious authenticated users.** Users are treated as semi-trusted colleagues, but deployments should still account for risks such as stolen credentials, compromised endpoints, malicious insiders, and maliciously crafted files.
  Permissions constrain which data they reach, but a user who is authenticated and actively hostile has a large surface to work with, notably file uploads, which are parsed by a wide range of third-party scientific libraries which may be vulnerable to exploitation.
  In particular, an authenticated user can degrade the availability of a deployment (for example, by uploading very large or deliberately expensive-to-parse files); see [below](#trust-boundaries-and-severity) for how this is treated.
- **Social engineering.** *datalab* cannot prevent a user from being persuaded to share their credentials, API keys or data, or an administrator from being persuaded to activate an account or grant elevated permissions.
- **Infrastructure compromise.** Host, container runtime, database, and network security are the operator's responsibility.

### Trust boundaries and severity

Authenticated users are trusted not to deliberately disrupt the deployment, but they are **not** trusted with each other's data or with the server itself.
The permission model is a security boundary even between colleagues on the same instance: accounts can be phished, API keys leaked, and endpoints compromised, so "the attacker must be logged in" reduces the severity of a vulnerability but does not remove it.

We use the following as a starting point when triaging reports, adjusting for exploitability, the data affected, and whether default configuration is vulnerable:

| Attacker position | Examples | Typical severity |
| --- | --- | --- |
| **Unauthenticated**, with network access to the deployment | Account takeover, authentication bypass, reading or modifying any item without logging in | Critical or high |
| **Authenticated user crossing the permission model**, or reaching the server or another user's session | Reading or editing items they have no access to; acting as another user (e.g., via stored XSS or forged credentials); escalating to admin; reading server files or secrets; executing code on the server | High |
| **Requires a specific victim to act, or the attacker to anticipate them** | Pre-registering an account with an identity a known future user will use; tricking a user into a crafted link or upload where the deployment's registration and activation controls are in use | Medium or low, depending on configuration |
| **Authenticated user affecting availability only** | Decompression bombs, very large uploads, slow parsers, expensive queries | Low; mitigated primarily by operator resource limits (see [Operator responsibilities](#operator-responsibilities)) |

The following are generally **out of scope**:

- Actions by instance administrators, or anything that requires admin access to begin with.
- Behaviour of installed plugins, or vulnerabilities that require a malicious plugin to be installed.
- Social engineering of users, administrators or maintainers.
- Issues that only affect the attacker's own account or data (e.g., self-XSS).
- Missing security headers, banner/version disclosure, or similar best-practice findings without a demonstrated exploit.
- Denial of service through volume of traffic, rather than a specific flaw.
- Anything found by testing deployments you do not operate, including the public demo.

Reports in these categories are still welcome where they point at a cheap improvement, but they will not normally receive an advisory or a reward.

## What the project does upstream

Practices in place in this repository today:

**Dependency management**
- Dependabot covers four ecosystems monthly: Python (`uv`), npm, GitHub Actions, and the Docker base images.
- Security advisories are provided by GitHub and Dependabot, and are triaged by the maintainers. Critical advisories are addressed in patch releases as soon as possible.
- A scheduled workflow refreshes `uv.lock` pins monthly, so transitive dependencies don't drift and quietly retain known-vulnerable versions.
- Server dependencies are fully pinned via `uv.lock`; CI and container builds install from the lockfile.
- Aside from internal Python packages, no dependency newer than 5 days old is used in production. Security fixes may bypass this delay following maintainer review.
- JavaScript app dependencies are pinned to exact versions in `yarn.lock`; `yarn install --frozen-lockfile` is used in CI and container builds.

**Static analysis and CI**
- For server code, `ruff` runs with the [`flake8-bandit`](https://docs.astral.sh/ruff/rules/#flake8-bandit-s) (`S`) security ruleset enabled, alongside `mypy` type checking.
  Both are enforced in CI through `pre-commit` hooks.
- The full test suite runs against a matrix of supported Python versions on every pull request, with coverage reported.
- The webapp is built and linted with `eslint` and this build is tested in CI on every pull request.
- The web app is tested with a suite of Cypress end-to-end and component tests, run in the CI on every pull request.
- The web app build and the plugin-installation path are both exercised in CI.

**Application hardening**
- The Flask `SECRET_KEY` is checked for sufficient entropy at startup; the server refuses to run with a weak or absent key unless an explicit insecure-override environment variable is set.
- Cross-origin access is split by credential type: the public API is readable from any origin using an explicit `DATALAB-API-KEY` header, while cookie-authenticated sessions are restricted to configured first-party origins. As CORS alone does not stop a browser from *sending* a cross-site request, the session cookie is also `SameSite=Lax` by default, and state-changing requests that are not authenticated with an API key are rejected if their `Origin` is neither the API's own nor that of `APP_URL`.
- Uploaded filenames are sanitised before being written to disk.
- Uploaded files are served with `X-Content-Type-Options: nosniff` and, other than PDFs, `Content-Security-Policy: sandbox`, so that scripts in them cannot run with the session of the user who opens them. Reverse proxies must not remove or replace these headers.
- User-supplied SVG and Markdown are sanitised with DOMPurify before rendering.

**Release integrity**
- PyPI releases use [Trusted Publishing](https://docs.pypi.org/trusted-publishers/) via OIDC, so no long-lived publishing token exists to be stolen.
- Releases are built from tagged commits in GitHub Actions environments requiring approval.

## Operator responsibilities

*datalab* is self-hostable, and a correctly written application on a badly configured host is not secure.
The following are the deploying institution's responsibility:

- **Limiting who can become a user.** Because authenticated users have a much larger attack surface than anonymous visitors, the most effective control available to operators is restricting who can authenticate at all.
  In increasing order of strength:
    1. Restrict registration with [`GITHUB_ORG_ALLOW_LIST`][pydatalab.config.ServerConfig.GITHUB_ORG_ALLOW_LIST] and/or [`EMAIL_DOMAIN_ALLOW_LIST`][pydatalab.config.ServerConfig.EMAIL_DOMAIN_ALLOW_LIST], leave [`AUTO_ACTIVATE_ACCOUNTS`][pydatalab.config.ServerConfig.AUTO_ACTIVATE_ACCOUNTS] disabled so that an admin activates each account, and use [`LOGIN_ONLY_AUTH_METHODS`][pydatalab.config.ServerConfig.LOGIN_ONLY_AUTH_METHODS] to stop weaker methods (such as email) being used to register.
    2. Prefer an institutional identity provider with MFA enforced, particularly for admins.
    3. For deployments holding commercially sensitive or otherwise high-value data, consider placing the deployment behind a VPN or an IP allowlist at the reverse proxy, so that it is not reachable from the public internet at all.
- **Resource limits.** Set [`MAX_CONTENT_LENGTH`][pydatalab.config.ServerConfig.MAX_CONTENT_LENGTH] and the reverse proxy's request size limit appropriately, and apply memory, CPU and disk limits to the API container, so that a single upload or parse cannot exhaust the host.
- **Transport security.** Terminate TLS at a reverse proxy and set `BEHIND_REVERSE_PROXY`.
  Never expose the API directly over plain HTTP.
- **Database access.** MongoDB should be reachable only from the API container.
  Enable authentication on the database if it is reachable from anywhere else.
- **Origin configuration.** Set `APP_URL` to the web app's URL so that cookie-authenticated requests are restricted to it.
  If the web app and API are served from different sites (registrable domains), browsers will not send the `SameSite=Lax` session cookie to the API; such deployments must set `SESSION_COOKIE_SAMESITE=None` and serve both over HTTPS.
- **Secrets.** Supply `PYDATALAB_SECRET_KEY` and any OAuth secrets from the environment or a secrets manager, never from a file in version control.
- **Storage encryption.** Enable full-disk encryption on the host volume, and encrypt backup artifacts.
Note the limits of this: it protects against a stolen disk or a leaked snapshot, and not at all against compromise of a running server, since the database decrypts transparently for anyone who can connect.
- **Backups.** Configure and, importantly, **periodically test restoring** them, ideally following the 3-2-1 rule.
*datalab* provides a native way of creating scheduled snapshots, though this should likely be complemented with an incremental backup process (e.g., borg).
Personal data removed by deleting an account will persist in backups until they expire, so retention periods should be set deliberately and reflected in the deployment's privacy notice.
- **Remote filesystems.** Configuring [`REMOTE_FILESYSTEMS`][pydatalab.config.ServerConfig.REMOTE_FILESYSTEMS] makes the server's own access to those filesystems (including any SSH key and account it uses) available, indirectly, to every active user.
  We recommend enabling it only on deployments that are not reachable from the public internet and whose users are all trusted with that access.
  Where it is used, scope each filesystem to the narrowest possible directory, using a dedicated account with read-only access and an SSH key that grants nothing else.
  This feature is likely to be completely reworked or removed in a future release.
- **Plugins.** Review and pin them; treat additions as deployment changes.
- **Updates.** Track releases and subscribe to this repository's security advisories. Draft advisories will be disseminated early in the #deployment channel on the datalab-org Slack (see README for invite link) before being published on GitHub.

There are a series of Ansible roles made available by datalab industries ltd. in [`datalab-ansible-terraform`](https://github.com/datalab-industries/datalab-ansible-terraform) that cover several of these cases automatically.
For example, certificate provisioning, backup scheduling and retention, monitoring and log ingestion are handled by the playbooks.
See the deployment repository's own `SECURITY.md` for the infrastructure-side half of this policy.

## Planned work

Improvements we intend to make. They are listed here so operators can see what is
coming and what is not yet true; **several are only meaningful in combination with a
particular deployment**, and none should be assumed present in a running instance.

- **A separate audit log stream.** Security-relevant events (administrative reads, authentication, permission elevation) currently go to the general application log, which rotates with everything else.
  Emitting them on a dedicated logger would let operators retain them for longer and ship them to separate storage.
  *The retention and destination remain a deployment choice — the software can only make the events cleanly separable.*
- **Process isolation for block execution.** Running block parsing in a worker with no database credentials and no network egress.
- **A rework of the existing permissions system.** To enable increased flexiblility and to support more complex use cases, including the ability to delegate permissions to other users or groups across projects.

If any of these are blocking an adoption decision, please open an issue or get in
touch; knowing which matter to real deployments helps us prioritise future development.
