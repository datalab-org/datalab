# Changelog

> [!NOTE]
> From the v0.8.0 series onwards, alpha releases are listed here as versions in their own right.
> Earlier release candidates and other pre-releases are not included; there may be more recent changes
> described in the [release notes on GitHub](https://github.com/datalab-org/datalab/releases).

## v0.8.0 (unreleased)

> [!IMPORTANT]
> **v0.8.0 is in pre-release**
> This summary covers the whole v0.8.0 series so far, and will become the v0.8.0 release notes; the alpha releases are listed below as their own versions.
> Deployments that prefer stable releases should stay on the 0.7.x series, which continues to receive security fixes in the meantime.

<!-- TODO before v0.8.0: add the remaining feature PRs to the highlights, set the release date, and add the changes since the last pre-release. -->

v0.8.0 is the largest release of *datalab* so far, and most of it is foundational.
We have paid down years of technical debt: the server now runs on pydantic 2 and Python 3.11, blocks are stored in their own collection rather than inside the items that hold them, the web app is built with vite, served by nginx and configured at runtime, and optional functionality (the chat, XPS and in situ blocks) has moved out of the core and into plugins.

That groundwork is what made the headline feature of this release possible: **custom item types**.
Plugins can now register entirely new kinds of item alongside the built-in samples, cells, starting materials and equipment, each with its own schema, namespace and web interface, and block plugins can ship their own Vue components and npm dependencies.
Deployments choose exactly which item and block types their users see with new allow lists.
See the [plugin documentation](https://docs.datalab-org.io/en/latest/plugins/) to get started; custom item types are still in preview, and their interfaces may change before v0.8.0 is released ([#1767](https://github.com/datalab-org/datalab/issues/1767)).

#### Highlights

**Foundations**

- Pydantic 2 throughout the server ([#1820](https://github.com/datalab-org/datalab/pull/1820)), and Python 3.10 support dropped ([#2027](https://github.com/datalab-org/datalab/pull/2027)).
- Blocks stored in a separate, versioned collection ([#2069](https://github.com/datalab-org/datalab/pull/2069)).
- The web app is built with vite instead of vue-cli ([#2287](https://github.com/datalab-org/datalab/pull/2287)), served by nginx instead of `serve` ([#2253](https://github.com/datalab-org/datalab/pull/2253)), and configured at runtime rather than at build time ([#2261](https://github.com/datalab-org/datalab/pull/2261)), with TypeScript and old JS dependencies pruned ([#2187](https://github.com/datalab-org/datalab/pull/2187)).
- The chat, XPS and in situ blocks moved out of the core into plugins ([#2216](https://github.com/datalab-org/datalab/pull/2216), [#2233](https://github.com/datalab-org/datalab/pull/2233)).
- Authentication testing redesigned so that `TESTING` mode no longer bypasses auth ([#2121](https://github.com/datalab-org/datalab/pull/2121)), and much faster, sharded end-to-end tests ([#2272](https://github.com/datalab-org/datalab/pull/2272)).

**Custom item types and plugins**

- Custom item models registered by plugins ([#1821](https://github.com/datalab-org/datalab/pull/1821)), with custom Vue UIs, dynamic schema registration and unit handling ([#2073](https://github.com/datalab-org/datalab/pull/2073)), namespaces ([#2154](https://github.com/datalab-org/datalab/pull/2154)) and an item type allow list ([#2213](https://github.com/datalab-org/datalab/pull/2213)).
- Block plugins can provide custom Vue components and npm dependencies ([#2192](https://github.com/datalab-org/datalab/pull/2192)), and deployments can restrict the available blocks with `BLOCK_TYPE_ALLOW_LIST` ([#2212](https://github.com/datalab-org/datalab/pull/2212)).
- Items of any type can be copied ([#2195](https://github.com/datalab-org/datalab/pull/2195)), summarised in tables ([#2156](https://github.com/datalab-org/datalab/pull/2156)) and shown in the item graph ([#2282](https://github.com/datalab-org/datalab/pull/2282)).

**For users**

- Tags for all items ([#2045](https://github.com/datalab-org/datalab/pull/2045)) and locations, optionally from a pre-defined list ([#2002](https://github.com/datalab-org/datalab/pull/2002), [#2099](https://github.com/datalab-org/datalab/pull/2099)).
- Inventories of equipment and starting materials separated by group ([#1566](https://github.com/datalab-org/datalab/pull/1566)).
- Redesigned account settings ([#2104](https://github.com/datalab-org/datalab/pull/2104)), a customisable login page with "remember me" sessions ([#1911](https://github.com/datalab-org/datalab/pull/1911), [#2134](https://github.com/datalab-org/datalab/pull/2134)), a refactored data table ([#1914](https://github.com/datalab-org/datalab/pull/1914)) and editor improvements ([#2053](https://github.com/datalab-org/datalab/pull/2053)).
- A new about page with time-resolved deployment statistics ([#2105](https://github.com/datalab-org/datalab/pull/2105)), and broad performance improvements in the app ([#2260](https://github.com/datalab-org/datalab/pull/2260)).

**For administrators**

- Admin tools for deleting and expunging user accounts ([#2158](https://github.com/datalab-org/datalab/pull/2158)).
- `LOGIN_ONLY_AUTH_METHODS`, to allow sign-in but not registration with particular methods ([#2281](https://github.com/datalab-org/datalab/pull/2281)), and an option to hide collections ([#2113](https://github.com/datalab-org/datalab/pull/2113)).
- A preflight check for the `.eln` export directory ([#2257](https://github.com/datalab-org/datalab/pull/2257)).
- A [JOSS paper](https://github.com/datalab-org/datalab/pull/2170), with a new preferred citation for *datalab*.

#### Upgrading from 0.7.x

- The server requires Python 3.11.
- Plugins written against pydantic 1 may need updating; see the [plugin documentation](https://docs.datalab-org.io/en/latest/plugins/).
- The chat, XPS and in situ blocks are no longer bundled with the server: install them as plugins via `plugins.toml` if you use them.
- No database migration is needed: existing blocks stay where they are, and only new blocks are written to the separate `blocks` collection.
- The app container now reads its `VUE_APP_*` settings when it starts, checking them against a schema, so changing them no longer requires rebuilding the image.
- The login page is now always enabled, and its configuration option has been removed ([#2129](https://github.com/datalab-org/datalab/pull/2129)).
- `TESTING` mode no longer disables authentication.
- Magic-link sign-in now requires `APP_URL` to be set to the address of your web app (see the [config docs](https://docs.datalab-org.io/en/latest/config/)).

#### Security

The v0.8.0 alphas include all of the security fixes backported to 0.7.x, and in particular those from the audits released in v0.8.0-alpha.6 and v0.7.13: one critical advisory ([GHSA-g5xr-w7m6-97wv](https://github.com/datalab-org/datalab/security/advisories/GHSA-g5xr-w7m6-97wv)) and seven high or moderate advisories ([GHSA-r7qw-3wq4-jx6v](https://github.com/datalab-org/datalab/security/advisories/GHSA-r7qw-3wq4-jx6v), [GHSA-c349-vj7h-rcj5](https://github.com/datalab-org/datalab/security/advisories/GHSA-c349-vj7h-rcj5), [GHSA-3m58-298f-37m8](https://github.com/datalab-org/datalab/security/advisories/GHSA-3m58-298f-37m8), [GHSA-9x9v-wmhm-3cch](https://github.com/datalab-org/datalab/security/advisories/GHSA-9x9v-wmhm-3cch), [GHSA-c862-ff68-q4mc](https://github.com/datalab-org/datalab/security/advisories/GHSA-c862-ff68-q4mc), [GHSA-rh23-7qgc-2qvv](https://github.com/datalab-org/datalab/security/advisories/GHSA-rh23-7qgc-2qvv), [GHSA-58pv-2qmh-g7hj](https://github.com/datalab-org/datalab/security/advisories/GHSA-58pv-2qmh-g7hj)), described in the v0.7.13 entry below.
Earlier alphas fixed an XSS bug in chemical formulae and display names ([GHSA-9cgv-hvcw-jxgx](https://github.com/datalab-org/datalab/security/advisories/GHSA-9cgv-hvcw-jxgx)) and updated dependencies and containers against several CVEs.
*datalab* also now has a [security policy](https://github.com/datalab-org/datalab/blob/main/SECURITY.md) describing how to report vulnerabilities and where deployers can watch for early warnings ([#2018](https://github.com/datalab-org/datalab/pull/2018), [#2297](https://github.com/datalab-org/datalab/pull/2297), [#2316](https://github.com/datalab-org/datalab/pull/2316)).

## v0.8.0-alpha.6 (December 2026)

This is a real bumper release of security fixes following independent audits and our own new LLM-driven auditing. Naturally, we strongly encourage deployments to update to this or another supported version (e.g., 0.7.13). Given these changes, there will likely be one more alpha release of v0.8.0 (hopefully this time with features!) before a release candidate and eventual stable release.

Firstly, a huge thanks to @immanuwell and @Judel777 for their responsible disclosures. You can read the full advisories at https://github.com/datalab-org/datalab/security/advisories?state=published, with some brief summaries to follow. No evidence has been found of any of the vulnerabilities being exploited, and the fixes have been implemented on a private embargo branch and deployed for the last week. Known deployments were notified during this period and kept abreast of anything we suggested that they patched early. We have reviewed our security policy as part of this release and will now be more proactive with auditing of old code; the places that deployers need to watch for early warnings (e.g., the Slack channel) have been added to the policy.

On top of all this, we also moved our build system (finally) to vite, which should significantly improve build performance!

#### Advisory summary

Only one advisory reached critical severity ([GHSA-g5xr-w7m6-97wv](https://github.com/datalab-org/datalab/security/advisories/GHSA-g5xr-w7m6-97wv)). Reported by @immanuwell (and independently by @Judel777 and our LLM-based system), attackers could take over magic link logins by setting up a malicious web server (at e.g., bad_server.com) and requesting a magic login link for a known user whilst overriding the `referrer` field -- normally this would still require the victim to click the magic link, but email link scanners such as Outlook would also hit the link and allow the attacker to read the token in their server logs. This referrer functionality has been removed entirely, and now magic link emails will only send to the configured *datalab* URL for that instance. All managed deployments were audited and no evidence of this kind of attack in the wild was found.

The remaining advisories, all reported by @Judel777 (concurrently with our new LLM system), required an active user account to exploit:

- **Item creation** ([GHSA-r7qw-3wq4-jx6v](https://github.com/datalab-org/datalab/security/advisories/GHSA-r7qw-3wq4-jx6v), high): the create-item route did not strip blocks, files and other unexpected data, allowing users to claim other users' files and inject malicious data.
- **XSS**: user-uploaded HTML files are now served sandboxed ([GHSA-c349-vj7h-rcj5](https://github.com/datalab-org/datalab/security/advisories/GHSA-c349-vj7h-rcj5), high), and block IDs and plot callback identifiers are now sanitised ([GHSA-3m58-298f-37m8](https://github.com/datalab-org/datalab/security/advisories/GHSA-3m58-298f-37m8)).
- **Contact email verification** ([GHSA-9x9v-wmhm-3cch](https://github.com/datalab-org/datalab/security/advisories/GHSA-9x9v-wmhm-3cch)): a user could add someone else's email as their unverified contact address, so that when that person first signed in with a magic link they would be logged in to the attacker's account.
- **Remote filesystems**: access is now confined to the configured roots to prevent path traversal ([GHSA-c862-ff68-q4mc](https://github.com/datalab-org/datalab/security/advisories/GHSA-c862-ff68-q4mc)), and shell usage has been removed to prevent command execution via SSH imports ([GHSA-rh23-7qgc-2qvv](https://github.com/datalab-org/datalab/security/advisories/GHSA-rh23-7qgc-2qvv)), with warnings added to the documentation.
- **Permissions** ([GHSA-58pv-2qmh-g7hj](https://github.com/datalab-org/datalab/security/advisories/GHSA-58pv-2qmh-g7hj)): a collaborator with creator access could remove all creators (including the owner) from an item or collection, making it, and a collection's member items, readable by any signed-in user.

We also removed defunct endpoints for deleting files that lacked proper permission checks, and stopped email domain allow lists from matching on substrings.

### What's Changed

* Fix race condition in batch sample e2e tests by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2285
* Fix typo that was causing rendering issue in config docs by @ml-evs in https://github.com/datalab-org/datalab/pull/2286
* Migrate to from vue-cli to vite by @ml-evs in https://github.com/datalab-org/datalab/pull/2287
* Add Slack and security advisory info to security document by @ml-evs in https://github.com/datalab-org/datalab/pull/2297
* Prevent runtime container secrets from being included in Docker images by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2306
* Bump the docker-base-images group across 2 directories with 3 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/2307
* Add notes around rewards and trust boundary to security document by @ml-evs in https://github.com/datalab-org/datalab/pull/2316
* Prevent known/leaked 'related' item_ids from being exported to eln file by @ml-evs in https://github.com/datalab-org/datalab/pull/2317
* Tighten contact email verification rules and prevent hijacking via magic links by @ml-evs in https://github.com/datalab-org/datalab/pull/2320
* Strip blocks, files and other unexpected data from create sample route by @ml-evs in https://github.com/datalab-org/datalab/pull/2323
* Tweak dependabot config to allow more JS PRs by @ml-evs in https://github.com/datalab-org/datalab/pull/2326
* Bump the js-development group in /webapp with 5 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/2328
* Prevent email domain allow lists matching on substrings by @ml-evs in https://github.com/datalab-org/datalab/pull/2330
* Sanitise user-uploaded HTML files by `Content-Security-Policy: sandbox` by @ml-evs in https://github.com/datalab-org/datalab/pull/2334
* Use classic scrollbars in Firefox 161 to prevent cypress issues and remove Firefox CI pin by @ml-evs in https://github.com/datalab-org/datalab/pull/2337
* Prevent user/tests from adding block before item has finished loading by @ml-evs in https://github.com/datalab-org/datalab/pull/2336
* Bump dompurify from 3.4.17 to 3.5.0 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/2332
* Bump cross-spawn from 7.0.6 to 7.1.2 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/2331
* Confine remote filesystem access to configured roots and remove shell usage by @ml-evs in https://github.com/datalab-org/datalab/pull/2338
* Fix guard checking for removal of all creators by @ml-evs in https://github.com/datalab-org/datalab/pull/2342
* Clean up old defunct `/delete-file` endpoint by @ml-evs in https://github.com/datalab-org/datalab/pull/2341
* Sanitise block ids, callback JS identifiers and apply new regex by @ml-evs in https://github.com/datalab-org/datalab/pull/2345
* Prevent referrer from being arbitrarily overridden in magic link by @ml-evs in https://github.com/datalab-org/datalab/pull/2347

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.8.0-alpha.5...v0.8.0-alpha.6

## v0.8.0-alpha.5 (November 2026)

Runtime app configuration, namespaces and allow lists for custom item types, a data block allow list, `LOGIN_ONLY_AUTH_METHODS`, and app performance improvements.

### What's Changed

* Replace build time app config with a runtime JS file by @ml-evs in https://github.com/datalab-org/datalab/pull/2261
* Tweak plugin installer method for editable plugins by @ml-evs in https://github.com/datalab-org/datalab/pull/2228
* Copy all fields when creating an item from any existing item type by @jbouquiaux in https://github.com/datalab-org/datalab/pull/2195
* Populate summary fields for all models and use them in items route by @ml-evs in https://github.com/datalab-org/datalab/pull/2156
* Bump Python deps by @ml-evs in https://github.com/datalab-org/datalab/pull/2268
* Collected JS deps updates by @ml-evs in https://github.com/datalab-org/datalab/pull/2271
* Significant e2e test improvements (sharding, caching, coverage) by @ml-evs in https://github.com/datalab-org/datalab/pull/2272
* Add configurable data block allow list `BLOCK_TYPE_ALLOW_LIST` by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2212
* Require write access for item's save_version by @gpetretto in https://github.com/datalab-org/datalab/pull/2186
* "Namespace" for custom item types by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2154
* Configurable item type allowlist by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2213
* Add tests for Bokeh 2.4 callbacks by @ml-evs in https://github.com/datalab-org/datalab/pull/2225
* Add `LOGIN_ONLY_AUTH_METHODS` to prevent e.g., emails from being used to register new accounts by @ml-evs in https://github.com/datalab-org/datalab/pull/2281
* Selection of app performance increases (caching, fix unecessary mounts, debouncing) by @ml-evs in https://github.com/datalab-org/datalab/pull/2260
* Option to hide collections in webapp by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2113
* Item graph performance improvements and better support for custom item types by @ml-evs in https://github.com/datalab-org/datalab/pull/2282
* Prevent creators and tags from wrapping table rows onto two lines by @ml-evs in https://github.com/datalab-org/datalab/pull/2284

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.8.0-alpha.4...v0.8.0-alpha.5

## v0.8.0-alpha.4 (October 2026)

Container hardening (nginx in place of `serve`, debloated images), and fixes for saving items into collections and for app configuration.

### What's Changed

* Fix for inability to save items into collections from edit page by @ml-evs in https://github.com/datalab-org/datalab/pull/2238
* Harden Docker containers with extra ca-certificates install after base image by @ml-evs in https://github.com/datalab-org/datalab/pull/2239
* Bump Pillow, werkzeug and virtualenv to solve vulns by @ml-evs in https://github.com/datalab-org/datalab/pull/2240
* Improve handling of URL strings in app entrypoint builder and fix for build-time `VUE_APP_LOGO_WIDTH` by @ml-evs in https://github.com/datalab-org/datalab/pull/2252
* Replace `serve` with nginx and debloat production app image by @ml-evs in https://github.com/datalab-org/datalab/pull/2253
* Add a preflight check for existence/writability of the eln-export dir by @ml-evs in https://github.com/datalab-org/datalab/pull/2257
* Improve approach for redirecting magic link to referrer in case where `APP_URL` is not configured by @ml-evs in https://github.com/datalab-org/datalab/pull/2258
* Try out logo and restructure docs/README by @ml-evs in https://github.com/datalab-org/datalab/pull/2209

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.8.0-alpha.3...v0.8.0-alpha.4

## v0.8.0-alpha.3 (October 2026)

This alpha release mitigates several recent CVEs (in particular CVE-2026-111943) by updating dependencies, containers and CI processes.
Beyond this, it also adds new functionality for managing users, allows block plugins to contribute custom Vue components and adds a JOSS paper with new preferred citation.

Deployments on a previous 0.8.0 alpha version are strongly recommended to upgrade, taking additional appropriate action to patch any servers used.

### What's Changed

* Collected dependabot PRs by @ml-evs in https://github.com/datalab-org/datalab/pull/2179
* Prune old JS dependencies and remove TS by @ml-evs in https://github.com/datalab-org/datalab/pull/2187
* Bump node version in yarn updater, collected security and uv updates by @ml-evs in https://github.com/datalab-org/datalab/pull/2190
* Show computed block fields in block metadata viewer & cycle block by @ml-evs in https://github.com/datalab-org/datalab/pull/2202
* Add admin endpoints and UI for deleting and expunging user accounts by @ml-evs in https://github.com/datalab-org/datalab/pull/2158
* Add ability for block plugins to provide custom vue components and npm deps by @ml-evs in https://github.com/datalab-org/datalab/pull/2192
* Remove core plugins (chat, XPS, in situ) by @ml-evs in https://github.com/datalab-org/datalab/pull/2216
* allow .ASC (which are really just .xy or .xye) files in the XRD block by @jdbocarsly in https://github.com/datalab-org/datalab/pull/2220
* Update yarn resolutions (xmldom, prosemirror) by @ml-evs in https://github.com/datalab-org/datalab/pull/2222
* Bump galvani mirror to fix EIS parsing bug by @ml-evs in https://github.com/datalab-org/datalab/pull/2221
* Add JOSS paper by @ml-evs in https://github.com/datalab-org/datalab/pull/2170
* Remove unecessary chat plugin example by @ml-evs in https://github.com/datalab-org/datalab/pull/2226
* Override MongoDB version in CI to support recent Linux kernels by @ml-evs in https://github.com/datalab-org/datalab/pull/2232
* Complete the removal of the chat block by @ml-evs in https://github.com/datalab-org/datalab/pull/2233
* Bump docker node to 22.23.x and fix yarn.lock by @ml-evs in https://github.com/datalab-org/datalab/pull/2234
* Fix positioning of login dropdown by @gpetretto in https://github.com/datalab-org/datalab/pull/2230
* Always use latest uv version in CI and bump certifi by @ml-evs in https://github.com/datalab-org/datalab/pull/2236

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.8.0-alpha.2...v0.8.0-alpha.3

## v0.8.0-alpha.2 (October 2026)

Relative to the last alpha release, this alpha.2 adds several UI improvements and security fixes, in particular:

- Allowing inventories to be locked down per group
- A new deployment stats page with time-series resolved graphs
- XSS fixes for chemical formulae and user display names (see advisory [GHSA-9cgv-hvcw-jxgx](https://github.com/datalab-org/datalab/security/advisories/GHSA-9cgv-hvcw-jxgx) for more info))

### What's Changed

* Add group-based inventory separation for equipment and starting materials by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1566
* Use invoke tasks within cypress tests to create test users by @ml-evs in https://github.com/datalab-org/datalab/pull/2146
* Fixed login page when URL or LOGO is empty. by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2135
* Fix for account settings modal getting closed after dialog opens by @ml-evs in https://github.com/datalab-org/datalab/pull/2152
* Add note about required docker versions by @ml-evs in https://github.com/datalab-org/datalab/pull/2151
* Make table of contents scrollable by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/2140
* Fix attribution of log lines to their real source by @ml-evs in https://github.com/datalab-org/datalab/pull/2155
* Add tests for the EIS text parsers by @alioramuss in https://github.com/datalab-org/datalab/pull/2098
* Fixed position of the "actions" menu when items are selected by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1958
* Fix `VUE_APP_WEBSITE_TITLE` default by @gpetretto in https://github.com/datalab-org/datalab/pull/2167
* Redesign deployment stats endpoint and about page by @ml-evs in https://github.com/datalab-org/datalab/pull/2105
* XSS fixes for chemical formulae and user display names by @ml-evs in https://github.com/datalab-org/datalab/pull/2172

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.8.0-alpha.1...v0.8.0-alpha.2

## v0.8.0-alpha.1 (September 2026)

This is the alpha release of the 0.8.x series, with a great deal of changes and new features! These will be described in more detail in future changelogs, but the headline breaking changes are:

- Support for custom item types as plugins, with custom UIs
- Switching to pydantic 2 (may require plugin updates -- watch for documentation)
- Dropping support for Python 3.10
- Several UI improvements (redesigned account settings, editor options,  refactored data tables, login pages, persistent sessions)
- Redesigned testing of authentication
- New locations API for better
- Ability to create and assign tags to all items
- Several bug fixes (all important ones backported to 0.7.x already)
- Many other dependency updates solving open vulnerabilities
- Blocks stored in separate database collection for better extensibility

### What's Changed

* Drop support for Python 3.10 by @ml-evs in https://github.com/datalab-org/datalab/pull/2027
* Fix multiselect column filtering in dynamic datatable by @ml-evs in https://github.com/datalab-org/datalab/pull/2032
* Attempt to fix race condition in e2e tests by @ml-evs in https://github.com/datalab-org/datalab/pull/2034
* Update to Pydantic v2 by @ml-evs in https://github.com/datalab-org/datalab/pull/1820
* Properly strip server-computed block data out of webapp requests by @ml-evs in https://github.com/datalab-org/datalab/pull/2044
* Preliminary support for custom item models by @ml-evs in https://github.com/datalab-org/datalab/pull/1821
* Add location to all items and `/locations` endpoint, configure pre-defined locations by @OMWalmsley in https://github.com/datalab-org/datalab/pull/2002
* Fix empty plots for echem block when the data is all rest cycles by @be-smith in https://github.com/datalab-org/datalab/pull/2000
* Usability improvements for tiptap by @ml-evs in https://github.com/datalab-org/datalab/pull/2053
* Move component test runner port to fix for macOS by @jdbocarsly in https://github.com/datalab-org/datalab/pull/2056
* Fix flaky SampleTable component test by @jdbocarsly in https://github.com/datalab-org/datalab/pull/2063
* Bump navani to 0.1.22 to fix Neware timestamp issue by @be-smith in https://github.com/datalab-org/datalab/pull/2074
* Bump Debian version to trixie in app docker build by @ml-evs in https://github.com/datalab-org/datalab/pull/2085
* Refactor DynamicDataTable by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1914
* Redesign account settings to improve usability by @ml-evs in https://github.com/datalab-org/datalab/pull/2104
* Add location field to all items, sourced from the /locations API by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/2099
* Remove defunct `trigger_async` causing `KeyError` when using in situ plugin by @jrneilson in https://github.com/datalab-org/datalab/pull/2095
* Skip pytest-memray on Windows so the dev group installs by @alioramuss in https://github.com/datalab-org/datalab/pull/2106
* Use `shutil.disk_usage` instead of `os.statvfs` for free space by @alioramuss in https://github.com/datalab-org/datalab/pull/2107
* Add a security policy by @ml-evs in https://github.com/datalab-org/datalab/pull/2018
* Collected dependabot updates by @ml-evs in https://github.com/datalab-org/datalab/pull/2112
* More collected dependabot updates by @ml-evs in https://github.com/datalab-org/datalab/pull/2118
* Enable customizable login page by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1911
* Install and serve Bokeh properly through yarn by @jdbocarsly in https://github.com/datalab-org/datalab/pull/2052
* Fixed dropdowns to close when clicking outside by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1963
* Separate blocks from items by @gpetretto in https://github.com/datalab-org/datalab/pull/2069
* Tagging system for items by @gpetretto in https://github.com/datalab-org/datalab/pull/2045
* Make login page the default and remove config option by @ml-evs in https://github.com/datalab-org/datalab/pull/2129
* Add remember me button to login page and reintroduce persistent sessions by @ml-evs in https://github.com/datalab-org/datalab/pull/2134
* Prevent "registration" magic links from attaching new email to existing user by @ml-evs in https://github.com/datalab-org/datalab/pull/2143
* Add ability to create test users with magic link logins by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/2062
* Update `TESTING` mode to not affect auth and add new email auth testing setting by @ml-evs in https://github.com/datalab-org/datalab/pull/2121
* Enable custom Vue UIs and dynamic registration of schema plugins, plus unit handling by @jbouquiaux in https://github.com/datalab-org/datalab/pull/2073

### New Contributors

* @jrneilson made their first contribution in https://github.com/datalab-org/datalab/pull/2095
* @alioramuss made their first contribution in https://github.com/datalab-org/datalab/pull/2106

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.5...v0.8.0-alpha.1

## v0.7.13 (December 2026)

This release backports a large batch of security fixes following independent audits and our own new LLM-driven auditing, with no new *datalab* functionality. All deployments still on the 0.7.x series are strongly encouraged to update to this release, or to [v0.8.0-alpha.6](https://github.com/datalab-org/datalab/releases/tag/v0.8.0-alpha.6), and rebuild their containers.

A huge thanks to @immanuwell and @Judel777 for their responsible disclosures. You can read the full advisories at https://github.com/datalab-org/datalab/security/advisories?state=published, with some brief summaries to follow (see the [v0.8.0-alpha.6 release notes](https://github.com/datalab-org/datalab/releases/tag/v0.8.0-alpha.6) for more context). No evidence has been found of any of the vulnerabilities being exploited, and the fixes have been implemented on a private embargo branch and deployed for the last week. Known deployments were notified during this period and kept abreast of anything we suggested that they patched early.

#### Advisory summary

Only one advisory reached critical severity ([GHSA-g5xr-w7m6-97wv](https://github.com/datalab-org/datalab/security/advisories/GHSA-g5xr-w7m6-97wv)). Reported by @immanuwell (and independently by @Judel777 and our LLM-based system), attackers could take over magic link logins by setting up a malicious web server (at e.g., bad_server.com) and requesting a magic login link for a known user whilst overriding the `referrer` field -- normally this would still require the victim to click the magic link, but email link scanners such as Outlook would also hit the link and allow the attacker to read the token in their server logs. This referrer functionality has been removed entirely, and now magic link emails will only send to the configured *datalab* URL for that instance. All managed deployments were audited and no evidence of this kind of attack in the wild was found.

The remaining advisories, all reported by @Judel777 (concurrently with our new LLM system), required an active user account to exploit:

- **Item creation** ([GHSA-r7qw-3wq4-jx6v](https://github.com/datalab-org/datalab/security/advisories/GHSA-r7qw-3wq4-jx6v), high): the create-item route did not strip blocks, files and other unexpected data, allowing users to claim other users' files and inject malicious data.
- **XSS**: user-uploaded HTML files are now served sandboxed ([GHSA-c349-vj7h-rcj5](https://github.com/datalab-org/datalab/security/advisories/GHSA-c349-vj7h-rcj5), high), and block IDs and plot callback identifiers are now sanitised ([GHSA-3m58-298f-37m8](https://github.com/datalab-org/datalab/security/advisories/GHSA-3m58-298f-37m8)).
- **Contact email verification** ([GHSA-9x9v-wmhm-3cch](https://github.com/datalab-org/datalab/security/advisories/GHSA-9x9v-wmhm-3cch)): a user could add someone else's email as their unverified contact address, so that when that person first signed in with a magic link they would be logged in to the attacker's account.
- **Remote filesystems**: access is now confined to the configured roots to prevent path traversal ([GHSA-c862-ff68-q4mc](https://github.com/datalab-org/datalab/security/advisories/GHSA-c862-ff68-q4mc)), and shell usage has been removed to prevent command execution via SSH imports ([GHSA-rh23-7qgc-2qvv](https://github.com/datalab-org/datalab/security/advisories/GHSA-rh23-7qgc-2qvv)), with warnings added to the documentation.
- **Permissions** ([GHSA-58pv-2qmh-g7hj](https://github.com/datalab-org/datalab/security/advisories/GHSA-58pv-2qmh-g7hj)): a collaborator with creator access could remove all creators (including the owner) from an item or collection, making it, and a collection's member items, readable by any signed-in user.

We also stopped leaked `related` item IDs from being exported to `.eln` files, and stopped email domain allow lists from matching on substrings.

### What's Changed

* Backport 'Prevent known/leaked 'related' item_ids from being exported to eln file' by @ml-evs in https://github.com/datalab-org/datalab/pull/2318
* Backport 'Tighten contact email verification rules and prevent hijacking via magic links' by @ml-evs in https://github.com/datalab-org/datalab/pull/2321
* Backport some latest CI changes to allow 0.7.x to continue by @ml-evs in https://github.com/datalab-org/datalab/pull/2322
* Backport 'Strip blocks, files and other unexpected data from create sample route' by @ml-evs in https://github.com/datalab-org/datalab/pull/2324
* Backport 'Sanitise user-uploaded HTML files by `Content-Security-Policy: sandbox`' by @ml-evs in https://github.com/datalab-org/datalab/pull/2335
* Backport 'Confine remote filesystem access to configured roots and remove shell usage' by @ml-evs in https://github.com/datalab-org/datalab/pull/2339
* Backport 'Fix guard checking for removal of all creators' by @ml-evs in https://github.com/datalab-org/datalab/pull/2343
* Backport 'Sanitise block ids, callback JS identifiers and apply new regex' by @ml-evs in https://github.com/datalab-org/datalab/pull/2346
* Backport 'Prevent referrer from being arbitrarily overridden in magic link' by @ml-evs in https://github.com/datalab-org/datalab/pull/2348
* Backport 'Prevent email domain allow lists matching on substrings' by @ml-evs in https://github.com/datalab-org/datalab/pull/2349

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.12...v0.7.13

## Unreleased

- Forward the explicit insecure-HTTP testing setting through Compose so trusted
  non-production tool previews can opt into plain-HTTP browser URLs.
- Add a standalone tool template and Hello example with an external process,
  host-installed provider, browser-authorized PKCE handoff, confidential
  backend exchange, and one subject-checked API request.
- Add a browser-authorized confidential-service launch handoff using distinct
  request and authorization codes, fixed RFC 7636 `S256` proof, atomic user and
  client binding, strict callback transport validation, and a generic core
  authorization bridge.

## v0.7.12 (October 2026)

This release backports dependency and image updates that address recent vulnerabilities, with no changes to *datalab* functionality.
The certifi CA bundle is bumped to 2026.10.19 (exempted from the usual one-week dependency cooldown so it can be picked up immediately), and the Docker and CI Node version moves to 22.23.
The server Docker image and CI now use the latest uv release rather than a pinned version.
CI also pins MongoDB to 8.0.20, as newer 8.x releases refuse to start on some recent Linux kernels ([SERVER-125742](https://jira.mongodb.org/browse/SERVER-125742)); the Docker Compose MongoDB image can be overridden in the same way with the `MONGO_IMAGE_TAG` environment variable.

Deployments are recommended to update to this or the [v0.8.0-alpha.3](https://github.com/datalab-org/datalab/releases/v0.8.0-alpha.3) alpha and rebuild their containers.

### What's Changed

* Backport CI and docker version pins to resolve recent CA vulns by @ml-evs in https://github.com/datalab-org/datalab/pull/2237

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.11...v0.7.12

## v0.7.11 (October 2026)

This release backports a fix for an XSS bug for moderate severity advisory [GHSA-9cgv-hvcw-jxgx](https://github.com/datalab-org/datalab/security/advisories/GHSA-9cgv-hvcw-jxgx).
More details can be found above, but deployments are recommended to update.

### What's Changed

* Backport of "XSS fixes for chemical formulae and user display names" by @ml-evs in https://github.com/datalab-org/datalab/pull/2174

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.10...v0.7.11

## v0.7.10 (September 2026)

This release backports a security fix for email (magic-link) authentication.
Previously, if a logged-in user followed a registration link for an email address without an account, that
address was added to their own account as a verified identity, allowing whoever controls the
address to subsequently log in as them.
Magic links now always log in as the owner of the email address, logging out any current user first (see [#2142](https://github.com/datalab-org/datalab/issues/2142)).

Deployments with email authentication enabled are advised to update.
The attack surface is small: it requires a logged-in user to be persuaded to follow a link crafted by the attacker, and, where `EMAIL_DOMAIN_ALLOW_LIST` is configured, the attacker must control an address in an allowed domain.
Deployments without email authentication are unaffected.

### What's Changed

* Backport of "Prevent "registration" magic links from attaching new email to existing user" by @ml-evs in https://github.com/datalab-org/datalab/pull/2144

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.9...v0.7.10

## v0.7.9 (September 2026)

This minor release backports a fix for the in situ plugin that was using a defunct option to the async processing API.

### What's Changed

* Backport "Remove defunct trigger_async causing KeyError when using in situ plugin" by @ml-evs in https://github.com/datalab-org/datalab/pull/2109

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.8...v0.7.9

## v0.7.8 (September 2026)

This minor release bumps the Debian version used in the app container and updates navani to fix a bug with Neware data import.

### What's Changed

* Backport navani bump to fix Neware timestamp issue by @ml-evs in https://github.com/datalab-org/datalab/pull/2081
* Backport 'Bump Debian version to trixie in app docker build' by @ml-evs in https://github.com/datalab-org/datalab/pull/2086

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.7...v0.7.8

## v0.7.7 (August 2026)

Another release with backported fixes and usability improvements, this time focusing on the TipTap WYSIWYG editor used in the ELN, enabling resizable images and fixing the markdown previewer, as well as a fix for the webapp over requesting data from blocks.

### What's Changed

* Backport tiptap improvements and block request fix by @ml-evs in https://github.com/datalab-org/datalab/pull/2060

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.6...v0.7.7

## v0.7.6 (August 2026)

This is a hotfix release for a UI bug that affected production deployments of 0.7.5. Our test harness has been adapted to run in production mode to catch these in future.

### What's Changed

* Backport table filtering and e2e test fixes to 0.7.x by @ml-evs in https://github.com/datalab-org/datalab/pull/2036

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.5...v0.7.6

## v0.7.5 (August 2026)

This is expected to be the final release in the 0.7.x series. It includes:

- Several dependency updates for both JS and Python.
- The option to enable stricter CORS rules in the API.
- Improvements to the diff display in the item versioning UI.
- An improved metadata viewer that all datablocks can use.
- An overhaul of the documentation pages, including a new [user guide](https://guide.datalab-org.io).

We expect to release an alpha of 0.8.x soon with an overhaul for Pydantic v2 and ask that all future developments are based on that.

### What's Changed

* Update and fix latest Python sub-deps by @github-actions[bot] in https://github.com/datalab-org/datalab/pull/1996
* Tweaks to suppress new warnings after JS updates, lock primevue by @ml-evs in https://github.com/datalab-org/datalab/pull/2003
* Add stricter CORS rules when `APP_URL` is configured by @ml-evs in https://github.com/datalab-org/datalab/pull/2017
* Improvements to item versioning UI by @ml-evs in https://github.com/datalab-org/datalab/pull/2011
* Bump nmrglue to 0.12 by @ml-evs in https://github.com/datalab-org/datalab/pull/2021
* Add `MetadataViewer` option on all blocks by @ml-evs in https://github.com/datalab-org/datalab/pull/2022
* Docs refresh and link out to new user guide by @ml-evs in https://github.com/datalab-org/datalab/pull/2013


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.4...v0.7.5

## v0.7.4 (August 2026)

This patch release adds a series of quality-of-life improvements, principally:

- The ability for users to register multiple named API keys; in the future these can be assigned to service accounts for instruments.
- Extended the `.raw` XRD reader to work on incomplete files, so that diffraction data can be observed as it is recorded.
- Improvements to the block lifecycle that enables block events to edit and preserve metadata.
- ELN file exports are now named `.eln.zip` for better downstream support in Windows/macOS.
- Updated Neware parsers (via [NewareNDA](https://github.com/d-cogswell/NewareNDA)) to support latest cyclers.

### What's Changed

* Fix ephemeral race condition in e2e test of batch sample table by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1962
* Set default .eln file extension to .zip by @ml-evs in https://github.com/datalab-org/datalab/pull/1972
* Fixed editing of roles (UI) by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1924
* Bump the python-production group across 1 directory with 9 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1956
* Extend GSAS-II vendored .raw reader to be able to read incomplete files by @ml-evs in https://github.com/datalab-org/datalab/pull/1974
* Remove unnecessary log volume mounts from docker compose by @ml-evs in https://github.com/datalab-org/datalab/pull/1980
* Add mongo image healthcheck and add API startup dependency by @ml-evs in https://github.com/datalab-org/datalab/pull/1985
* Tidy up and improve API logging by @ml-evs in https://github.com/datalab-org/datalab/pull/1984
* Make block hydration more consistent when using pydantic by @ml-evs in https://github.com/datalab-org/datalab/pull/1979
* Added ability to have multiple named API keys per user by @OMWalmsley in https://github.com/datalab-org/datalab/pull/1942
* Bump NewareNDA to support latest Neware formats and reintroduce uv autoupdater for subdeps by @ml-evs in https://github.com/datalab-org/datalab/pull/1990

### New Contributors

* @OMWalmsley made their first contribution in https://github.com/datalab-org/datalab/pull/1942

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.3...v0.7.4

## v0.7.3 (August 2026)

This patch release includes several bug fixes, usability fixes and developer experience improvements. Highlights include:

- Hierarchical location input for starting materials and samples
- Optimisations to the item graph for large collections
- Improved handling of last modified timestamps with respect to versioning of items
- Reintroduction of a Docker-based development stack
- More consistent permissions on datablock routes

> [!note]
> The previous release 0.7.2 was not pushed to PyPI due to an error with our release workflow. As 0.7.3 supersedes it, we will not release a separate backport unless otherwise requested.

### What's Changed

* Fix loose permissions when creating a sample by copying from another by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1922
* Add option to disable magic link authentication by @davidwaroquiers in https://github.com/datalab-org/datalab/pull/1917
* Fix tz-naive datetime for certain routes by @be-smith in https://github.com/datalab-org/datalab/pull/1927
* Add human-readable `last_modified` as a data table column by @ml-evs in https://github.com/datalab-org/datalab/pull/1910
* Fix user login query in case where user has been deleted by @gpetretto in https://github.com/datalab-org/datalab/pull/1921
* Add docker development environment and CI coverage by @jbouquiaux in https://github.com/datalab-org/datalab/pull/1928
* Item graph optimisations by @ml-evs in https://github.com/datalab-org/datalab/pull/1933
* Fix versioning from magic git tag in app docker by @ml-evs in https://github.com/datalab-org/datalab/pull/1949
* add LocationInput component for hierarchical location editing by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1838
* Remove all item graph caching from the store by @ml-evs in https://github.com/datalab-org/datalab/pull/1953
* Bump navani to 0.1.21 by @be-smith in https://github.com/datalab-org/datalab/pull/1952
* Allow non-creators but those with permission to "read" blocks by @be-smith in https://github.com/datalab-org/datalab/pull/1951
* Make XRD block natively multi-file by @ml-evs in https://github.com/datalab-org/datalab/pull/1868

### New Contributors

* @davidwaroquiers made their first contribution in https://github.com/datalab-org/datalab/pull/1922
* @gpetretto made their first contribution in https://github.com/datalab-org/datalab/pull/1921

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.2...v0.7.3

## v0.7.2 (July 2026)

Another predominantly bug fix and QoL release, closing a low risk but easy-to-exploit bug whereby an authenticated user could update the data blocks on another users's sample without explicitly having permissions, provided they had the full item and block IDs; although this is difficult for them to achieve, they may have them lying around after having permissions that were then removed. The fix entirely solves the issue and does not require any migration.

On a more pleasant note, the release also includes some niceties:

- An export progress bar for long running ELN exports.
- Installation documentation improvements.
- Improvements to group searching.

### What's Changed

* Improvements to ELN export: capture other file reprs and report progress to UI by @ml-evs in https://github.com/datalab-org/datalab/pull/1801
* Improvements to substance info display (rounding, toggle and styling) by @jdbocarsly in https://github.com/datalab-org/datalab/pull/1836
* Fixes events from bokeh route to fire by @be-smith in https://github.com/datalab-org/datalab/pull/1853
* remove 'only' from SampleTable e2e tests, ensuring all tests run by @jdbocarsly in https://github.com/datalab-org/datalab/pull/1830
* Add support for nmrglue < 0.12 with import guard on jeol reader by @ml-evs in https://github.com/datalab-org/datalab/pull/1855
* Remove mentions of Jest in documentation and add component test runner by @ml-evs in https://github.com/datalab-org/datalab/pull/1856
* Fix bug where only admins could be set as managers by @jdbocarsly in https://github.com/datalab-org/datalab/pull/1829
* Use native bokeh objects in callbacks rather than relying on `window.event` by @be-smith in https://github.com/datalab-org/datalab/pull/1835
* Fixes error in MS block where multiple channels aren't plotted as separate panels by @be-smith in https://github.com/datalab-org/datalab/pull/1883
* Improve install docs for node, Python and MongoDB by @ml-evs in https://github.com/datalab-org/datalab/pull/1903
* Add some notes and more rules to AGENTS.md by @ml-evs in https://github.com/datalab-org/datalab/pull/1871
* Fix group search + group row unclickable by @jbouquiaux in https://github.com/datalab-org/datalab/pull/1909
* Lower erroneously open permissions of block updates if IDs are known by @ml-evs in https://github.com/datalab-org/datalab/pull/1918

### New Contributors

* @jbouquiaux made their first contribution in https://github.com/datalab-org/datalab/pull/1909

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.1...v0.7.2

## v0.7.1 (June 2026)

Minor release with bug fixes and usability improvements relative to v0.7.0. Highlights include:

- better handling of item versioning with respect to scripted updates that may not actually change the item data,
- electrochemistry block now reprocesses properly in async mode when its source file is updated,
- item graph layout and UI optimisations to prevent complex graphs locking up the app,
- better mobile scaling for the edit page navbar
- improved sharing UI with clear distinction between read and write permissions

### What's Changed

* Add directly copyable text link under sharing QR codes by @ml-evs in https://github.com/datalab-org/datalab/pull/1777
* Only write a new version when item data actually changes by @be-smith in https://github.com/datalab-org/datalab/pull/1775
* Add a modal for sharing items with creators and groups by @ml-evs in https://github.com/datalab-org/datalab/pull/1779
* Better mobile support for navbar by @ml-evs in https://github.com/datalab-org/datalab/pull/1778
* Make use file hashes when user requests an existing file be updated by @ml-evs in https://github.com/datalab-org/datalab/pull/1744
* Enable echem block cache invalidation based on file upload timestamps by @ml-evs in https://github.com/datalab-org/datalab/pull/1780
* Add blocks as nodes to item graph and optimise rendering by @ml-evs in https://github.com/datalab-org/datalab/pull/1659
* Handle block cleanup when gridfs file has been dereferenced by @ml-evs in https://github.com/datalab-org/datalab/pull/1798
* Add an admin task for cleaning up old dereferenced files by @ml-evs in https://github.com/datalab-org/datalab/pull/1797
* Add user agent and creator retrieval for item versions by @ml-evs in https://github.com/datalab-org/datalab/pull/1785
* Assorted fixes for collections page (spurious unsaved warning, graph layout & loading) by @ml-evs in https://github.com/datalab-org/datalab/pull/1809


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.7.0...v0.7.1

## v0.7.0 (May 2026)

This is a major release with significant new functionality, refined over many months and pre-releases.
This release roughly coincides with the publication of our preprint on *datalab*, available from ChemRxiv:

> Matthew L. Evans, Joshua D. Bocarsly, Benjamin Charmes, Ben E. Smith, Gian-Marco Rignanese, David Waroquiers, Clare P. Grey, **datalab: Federated data management infrastructure for materials chemistry and beyond**, ChemRxiv (2026). DOI: [10.26434/chemrxiv.15001945/v1](https://doi.org/10.26434/chemrxiv.15001945/v1)

The headline changes are:

- Users can now be assigned to groups, and groups can be given read permissions over different items and collections
- [ELN file format exports](https://github.com/TheELNConsortium/TheELNFileFormat): collections, items and subgraphs of an item's relationships can now be exported in a single .eln zip file, with all attached data and metadata.
- Revision control of items: updating an item now triggers a version snapshot, which can be rolled back to at any time.
- New plugin build system for easier customisation of *datalab* instances.
- Item models:
    - Status fields for items (e.g., active, disposed, planned, ordered)
    - New substance fields and UI for recording hazards and chemical identifiers (CAS, SMILES, Inchi, InchiKey)
- Data block updates:
    - New measurement types:
        - Cyclic voltammetry,
        - XPS,
    - Support for new file formats:
        - [Battery Data Format (BDF)](https://battery-data-alliance.github.io/battery-data-format/) for time-series cycling data,
        - Bruker's .raw and .brml files for XRD,
        - Neware cycler Excel exports,
        - JEOL's NMR format,
        - BioLogic .mpr for EIS measurements,
        - .vgd files for XPS.
    - The NMR block now supports auto-phasing and processing of raw FID data.
- An experimental backend for processing block data asynchronously (see [Asynchronous Processing](blocks/index.md#asynchronous-processing-experimental)).

In addition, there are several new plugins available, many of which can be found on the GitHub [`datalab-plugins` topic](https://github.com/topics/datalab-plugin).

There is also a new tool called [`beholder`](https://github.com/datalab-industries/datalab-beholder) which can be configured to perform automated data capture, as well as several improvements to the cloud deployment rules at [datalab-ansible-terraform](https://github.com/datalab-industries/datalab-ansible-terraform).

### What's Changed

* Minor fix for email auth notifications with automatically activated accounts by @ml-evs in https://github.com/datalab-org/datalab/pull/1473
* Enable flake8-logging-rules (G) in ruff by @ml-evs in https://github.com/datalab-org/datalab/pull/1202
* Update funding info in README.md by @jdbocarsly in https://github.com/datalab-org/datalab/pull/1487
* Add error handling for file upload size limits by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1472
* Add status field for items and equipment by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/866
* Update About page with README acknowledgements by @ml-evs in https://github.com/datalab-org/datalab/pull/1490
* Remove defunct mongomock local testing config by @ml-evs in https://github.com/datalab-org/datalab/pull/1492
* Explicitly copy any private plugins into API docker build by @ml-evs in https://github.com/datalab-org/datalab/pull/1495
* Add button to save csv for differential echem by @ml-evs in https://github.com/datalab-org/datalab/pull/1498
* Fix NotificationDot positioning in user dropdown menu by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1484
* Fix copied items with blocks getting wrong IDs by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1475
* Add contribution graph visualization for user and community activity by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1461
* Add CRUD API for user groups by @ml-evs in https://github.com/datalab-org/datalab/pull/1493
* Add read-only group permissions model for items by @ml-evs in https://github.com/datalab-org/datalab/pull/1499
* UI for creating and administering user groups and item permissions by @ml-evs in https://github.com/datalab-org/datalab/pull/1500
* Fix XRD block legend display issues by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1489
* Add icon counters for blocks and files in collection items table by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1471
* Update Person model to better handle partial data by @ml-evs in https://github.com/datalab-org/datalab/pull/1501
* Add asynchronous collection export as .eln file (ELNFileFormat) by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1371
* Use item status-style badge for user role in admin dashboard by @ml-evs in https://github.com/datalab-org/datalab/pull/1502
* Add ELN export for items and item graphs by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1389
* Adding version control functionality to all item types (checkpoint, rollback, compare) by @be-smith in https://github.com/datalab-org/datalab/pull/1373
* CI test for plugin builds by @ml-evs in https://github.com/datalab-org/datalab/pull/1510
* Bump preact from 10.26.9 to 10.28.2 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1513
* Fixes for editing groups and creating samples and immediately sharing them by @ml-evs in https://github.com/datalab-org/datalab/pull/1515
* Fix function name in ELN item export by @ml-evs in https://github.com/datalab-org/datalab/pull/1517
* Add item status icon to ItemSelect and search by @ml-evs in https://github.com/datalab-org/datalab/pull/1531
* Update affiliations and about page links by @ml-evs in https://github.com/datalab-org/datalab/pull/1527
* Add formatted group name component by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1533
* Add group icon display in creators column by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1526
* Update copyright year by @ml-evs in https://github.com/datalab-org/datalab/pull/1534
* Add AGENTS.md description of working with the repo by @ml-evs in https://github.com/datalab-org/datalab/pull/1537
* Use slim Python 3.11 base image for API container by @ml-evs in https://github.com/datalab-org/datalab/pull/1538
* API Dockerfile: Run apt clean after installing mdb tools by @ml-evs in https://github.com/datalab-org/datalab/pull/1542
* Fix manager sharing issue by @ml-evs in https://github.com/datalab-org/datalab/pull/1544
* Add file-based suggestions to "add a block" menu and add bottom menu below blocks by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1482
* Unify single item and related item export UI by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1520
* Minor fix preventing duplicate email identities for users by @ml-evs in https://github.com/datalab-org/datalab/pull/1550
* Show locations where present in item select by @ml-evs in https://github.com/datalab-org/datalab/pull/1554
* Redirect non-authenticated users to About page by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1483
* Enable version history UI by @ml-evs in https://github.com/datalab-org/datalab/pull/1546
* Fix mongodump installation issue in server container by @ml-evs in https://github.com/datalab-org/datalab/pull/1561
* Add batch sharing menu option in data table and API by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1525
* Prevent repeated clicks on collection export button by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1549
* Table layout tweaks: partition button groups, increase width and combine table settings by @ml-evs in https://github.com/datalab-org/datalab/pull/1556
* Lock down `/info/stats` endpoint and make about section optional by @ml-evs in https://github.com/datalab-org/datalab/pull/1570
* Add 'sudo' mode for admins that allows them to restrict their admin powers by @ml-evs in https://github.com/datalab-org/datalab/pull/1548
* Add step that looks up any entry references when returning an item by @ml-evs in https://github.com/datalab-org/datalab/pull/1555
* Implement smarter regex search for users and collections by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1474
* Redirect requests for files from the app to the API by @ml-evs in https://github.com/datalab-org/datalab/pull/1589
* Add a column for plotting echem time-series data in hours by @ml-evs in https://github.com/datalab-org/datalab/pull/1596
* Add NMR compatibility with JEOL .jdx files by @isabelcooley in https://github.com/datalab-org/datalab/pull/1532
* Bump webpack from 5.95.0 to 5.105.0 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1587
* Bump markdown-it from 14.1.0 to 14.1.1 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1599
* Bump lodash from 4.17.21 to 4.17.23 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1545
* ELN file format export fixes by @ml-evs in https://github.com/datalab-org/datalab/pull/1600
* Add checksums to `File` for duplicate detection by @ml-evs in https://github.com/datalab-org/datalab/pull/1592
* Remove CODEOWNERS by @ml-evs in https://github.com/datalab-org/datalab/pull/1602
* Add metadata model, support for multiple experiments/nuclei and automatic frequency domain/autophasing in NMR block by @ml-evs in https://github.com/datalab-org/datalab/pull/1598
* Improve error handling for block updates by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1539
* Disable add item buttons when not logged in by @ml-evs in https://github.com/datalab-org/datalab/pull/1586
* Fix `/save-item` to preserve private collections by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1535
* Add support for Battery Data Format (BDF) and multi-file caching in echem block by @be-smith in https://github.com/datalab-org/datalab/pull/1604
* Bump navani v0.1.16 by @be-smith in https://github.com/datalab-org/datalab/pull/1621
* Bump the github-actions group across 1 directory with 3 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1571
* Update dependabot config (trial uv, use dependency groups) by @ml-evs in https://github.com/datalab-org/datalab/pull/1624
* More tweaks for dependabot by @ml-evs in https://github.com/datalab-org/datalab/pull/1632
* Bump the python-production group in /pydatalab with 12 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1635
* Incorporate in situ plugin updates by @ml-evs in https://github.com/datalab-org/datalab/pull/1623
* Fix email auth config behaviour: never auto-activate accounts unless config var is set by @ml-evs in https://github.com/datalab-org/datalab/pull/1645
* Allow blocks to announce multi-file support and use multifile component where supported by @ml-evs in https://github.com/datalab-org/datalab/pull/1647
* Bump pyjwt from 2.11.0 to 2.12.0 in /pydatalab by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1651
* Refactor about page into collapsible sections and add route to customise by @ml-evs in https://github.com/datalab-org/datalab/pull/1652
* Fix item graph rendering by @ml-evs in https://github.com/datalab-org/datalab/pull/1656
* Vendor GSAS-II Bruker raw reader and add Bruker BRML reader by @ml-evs in https://github.com/datalab-org/datalab/pull/1622
* Use BDF parquet files when caching parsed echem by @be-smith in https://github.com/datalab-org/datalab/pull/1663
* Add prototype asynchronous data block processing backend by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1491
* Collected Python updates from dependabot by @ml-evs in https://github.com/datalab-org/datalab/pull/1683
* Bump the github-actions group across 1 directory with 3 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1667
* Echem block: set capacity to null for rest steps for plotting purposes by @be-smith in https://github.com/datalab-org/datalab/pull/1682
* Add preprint to README and CITATION.cff by @ml-evs in https://github.com/datalab-org/datalab/pull/1684
* Compute gravatar hashes server side by @ml-evs in https://github.com/datalab-org/datalab/pull/1686
* EIS block improvements (support for Biologic formats and better plotting) by @be-smith in https://github.com/datalab-org/datalab/pull/1688
* Fix ability to filter by block type in the data table by @ml-evs in https://github.com/datalab-org/datalab/pull/1693
* Migrate admin tables to PrimeVue with bulk operations by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1581
* Return gravatar hashes instead of contact emails from more endpoints by @ml-evs in https://github.com/datalab-org/datalab/pull/1697
* Use SPA navigation between table and edit pages and lazy-load schemas by @ml-evs in https://github.com/datalab-org/datalab/pull/1687
* Add clickable link to QR code renderer by @ml-evs in https://github.com/datalab-org/datalab/pull/1698
* Add sharing API and UI for collections by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1564
* Add collections, supplier and location info to StartingMaterialTable by @be-smith in https://github.com/datalab-org/datalab/pull/1695
* Bump node from 20-bullseye to 22.22-bullseye-slim in /.docker/app by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1633
* Bump the js-production group across 1 directory with 27 updates by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1702
* Bump fast-uri from 3.0.3 to 3.1.2 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1713
* Bump lodash from 4.17.23 to 4.18.1 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1673
* Bump follow-redirects from 1.15.9 to 1.16.0 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1678
* Assorted deps and pre-commit updates by @ml-evs in https://github.com/datalab-org/datalab/pull/1715
* Fix row-click handler in data table and add test by @ml-evs in https://github.com/datalab-org/datalab/pull/1716
* Add cyclic voltammetry (CV) block by @be-smith in https://github.com/datalab-org/datalab/pull/1696
* Bump lodash-es from 4.17.21 to 4.18.1 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1718
* Bump @babel/plugin-transform-modules-systemjs from 7.25.9 to 7.29.4 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1717
* Fix scrolling in '@'-mention dropdown by @ml-evs in https://github.com/datalab-org/datalab/pull/1721
* Hotfix Current units for echem plotting by @ml-evs in https://github.com/datalab-org/datalab/pull/1723
* Add git to app docker build by @ml-evs in https://github.com/datalab-org/datalab/pull/1720
* Bump urllib3 from 2.5.0 to 2.7.0 in /pydatalab by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1724
* Bump mermaid from 11.14.0 to 11.15.0 in /webapp by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1722
* Adding "substance" information to samples by @ml-evs in https://github.com/datalab-org/datalab/pull/1536
* Only install packages older than 1w, and add XPS as core plugin by @ml-evs in https://github.com/datalab-org/datalab/pull/1730
* Downgrade primevue back to 4.1.x by @ml-evs in https://github.com/datalab-org/datalab/pull/1733
* CV/EIS: added error messages for empty files by @be-smith in https://github.com/datalab-org/datalab/pull/1735
* Add datalab-native plugin installer by @ml-evs in https://github.com/datalab-org/datalab/pull/1738
* Add substance information UI component by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1728
* Add draft roadmap and freshen up docs generally by @ml-evs in https://github.com/datalab-org/datalab/pull/1743
* Downsizing bdf.csv and bdf.parquet files by @be-smith in https://github.com/datalab-org/datalab/pull/1729
* Fix for CV block; pass filename to galvani as string by @ml-evs in https://github.com/datalab-org/datalab/pull/1756
* Update echem block to better handle bdf exports and caching by @be-smith in https://github.com/datalab-org/datalab/pull/1760
* Fix SMILES overflow in Substance Information card by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1769
* Add item reference lookup when patching rather than just retrieval by @ml-evs in https://github.com/datalab-org/datalab/pull/1755
* Attempt, once again, to optimise the CI  by @ml-evs in https://github.com/datalab-org/datalab/pull/1736
* Fixing duplication of parthood relationships for cells and samples  by @wuppersaver in https://github.com/datalab-org/datalab/pull/1727
* Add `invoke dev.serve` wrapper to flask run by @ml-evs in https://github.com/datalab-org/datalab/pull/1739
* Add Google and Microsoft OAuth authentication by @DianaAliabieva in https://github.com/datalab-org/datalab/pull/1706
* Fix for dev server unable to load .env by @ml-evs in https://github.com/datalab-org/datalab/pull/1770

### New Contributors

* @isabelcooley made their first contribution in https://github.com/datalab-org/datalab/pull/1532
* @wuppersaver made their first contribution in https://github.com/datalab-org/datalab/pull/1727

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.7...v0.7.0


## v0.6.7 (December 2025)

Another patch release with several UI usability improvements, with highlights including:

- Migration from TinyMCE to TipTap for all free text editors, which features mermaid diagram editing, cross-referencing and markdown support.
- QR codes can now be generated for samples that give public access to sample data to those that scan them.
- Multiple electrochemical cycling files can now be plotted alongside one another in "comparison mode" for the echem block.
- Clicking on the sample table will now open in the current tab by default, with modified click opening in a new tab.
- The media data block now supports SVG files for vector graphics and plots.
- Rule-based chemical formula formatting has been expanded to cover more cases.
- Admins can now assign managers to users through the UI alone, and will now receive email notifications when a user registers, plus users can now verify their contact email addresses via magic links.
- Email authentication no longer requires a global allow list of domains.

### What's Changed

* Migrate from TinyMCE to TipTap by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1349
* Fix modal scrolling for large content by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1446
* Add client-side auth helper for that delays requests until authorised by @ml-evs in https://github.com/datalab-org/datalab/pull/1449
* Add persistent per-item access tokens that can be used in QR codes by @ml-evs in https://github.com/datalab-org/datalab/pull/1220
* Switch access token generating scheme to `secrets.token_urlsafe(16)` by @ml-evs in https://github.com/datalab-org/datalab/pull/1452
* Add support for sanitized SVGs in media block by @ml-evs in https://github.com/datalab-org/datalab/pull/1464
* Reset DataTable page on refresh by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1460
* Enhanced chemical formula formatting by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1445
* Add minimum resizable column width based on header content by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1444
* Added manager to the admin dashboard by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1352
* Unify tooltip styling and add block version display by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1454
* Improvements to email-based authentication and notifications by @ml-evs in https://github.com/datalab-org/datalab/pull/1457
* Add comparison mode for the echem block by @be-smith in https://github.com/datalab-org/datalab/pull/1353
* Allow normal click to open items in same tab from table by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1468


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.6...v0.6.7

## v0.6.6 (November 2025)

This patch release includes several quality-of-life changes (asynchronous loading of item relationships, filtering by date in the sample table, chemical formula formatting, block plotting improvements), as well as new block options (*in situ* XRD, extensions to FTIR to Shimazdu output files), in preparation for the upcoming 0.7.0 release.

### What's Changed

* Make relationship graph loading asynchronous by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1388
* Add *in situ* XRD block that can handle temperature and electrochemical data by @be-smith in https://github.com/datalab-org/datalab/pull/1287
* Log more informative block errors by @jdbocarsly in https://github.com/datalab-org/datalab/pull/1393
* Server Dockerfile fixes for `arm64` architecture by @DianaAliabieva in https://github.com/datalab-org/datalab/pull/1407
* Clear items before inserting example data to avoid regex search matching a random ID by @ml-evs in https://github.com/datalab-org/datalab/pull/1416
* Add Cypress e2e tests with authenticated user login via magic links by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1379
* Minor improvements to the XRD-insitu block front end by @be-smith in https://github.com/datalab-org/datalab/pull/1412
* Added .csv option to echem block and bumped navani version number by @be-smith in https://github.com/datalab-org/datalab/pull/1397
* Fix dialog boxes font consistency by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1428
* Add calendar date filtering to Datatable by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1422
* Improving formatting of valid chemical formulae by @ml-evs in https://github.com/datalab-org/datalab/pull/1121
* Truncate dialog message when deleting many samples by @ml-evs in https://github.com/datalab-org/datalab/pull/1425
* Constrain which block fields can be set from web requests and saved in db by @ml-evs in https://github.com/datalab-org/datalab/pull/1421
* Update funding/contributor information in README.md by @ml-evs in https://github.com/datalab-org/datalab/pull/1438
* Add Shimazdu file loader for FTIR block by @be-smith in https://github.com/datalab-org/datalab/pull/1413
* Block plotting improvements: ability to hide points, larger plots, external legends by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1263


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.5...v0.6.6

## v0.6.5 (October 2025)

This patch releases includes several quality-of-life improvements and bug fixes,
including improvements to full-text search, file permissions and the
item relationship graph.

### What's Changed

* Improve regex item search: implicit word boundaries, chaining and literal matches by @ml-evs in https://github.com/datalab-org/datalab/pull/1338
* Adjust file permissions so block permission gives equivalent access by @ml-evs in https://github.com/datalab-org/datalab/pull/1376
* Remove name reset in CreateItemModal by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1369
* Item graph display too many items by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1367
* Allow item creation endpoints to use `PUT` by @ml-evs in https://github.com/datalab-org/datalab/pull/1387
* Adding file-size in the filelist by @DianaAliabieva in https://github.com/datalab-org/datalab/pull/1380
* Add support for PSTrace EIS output txt files by @ml-evs in https://github.com/datalab-org/datalab/pull/1383
* Fix collection creation modal error display for duplicate IDs by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1382

### New Contributors

* @DianaAliabieva made their first contribution in https://github.com/datalab-org/datalab/pull/1380

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.4...v0.6.5

## v0.6.4 (September 2025)

This patch release simply fixes a few UI bugs introduced in v0.6.3 (and earlier).
It also signifies the adoption of the Contributor Covenant Code of Conduct (v2).

### What's Changed

* Broken admin dashboard UI for user management by @ml-evs in https://github.com/datalab-org/datalab/pull/1361
* Inability to insert new items created via copying into a collection by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1356
* Long message dialog box formatting by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1346

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.3...v0.6.4

## v0.6.3 (September 2025)

This patch release primarily improves block serialization performance and extensibility, as well as improving error handling for both developers and users.

> [!WARNING]
> This release hardens the `SECRET_KEY` configuration to enforce setting a custom key with a minimum entropy; old keys may need to be rotated.

### What's Changed

* Major refactoring of block life cycle, with better possibilities for validation of block data before and after saving by @ml-evs in https://github.com/datalab-org/datalab/pull/1311
* Replace browser-native dialogs with custom datalab dialog service by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1212
* Resolve CVEs on mermaid.js and cross-spawn by @dependabot[bot] in https://github.com/datalab-org/datalab/pull/1317
* Hardened `SECRET_KEY` configuration by @ml-evs in https://github.com/datalab-org/datalab/pull/1324
* Improve performance and memory utilisation when serialising blocks by @ml-evs in https://github.com/datalab-org/datalab/pull/1329
* Improve performance of XRD block file reader by @ml-evs in https://github.com/datalab-org/datalab/pull/1331
* Enable electrochemistry block to read multiple files and stitch them together by @be-smith in https://github.com/datalab-org/datalab/pull/1307
* Fix issue with chat block rendering introduced in v0.6.2 by @ml-evs in https://github.com/datalab-org/datalab/pull/1340.
* Fix case sensitivity of TIF file handling in media block by @ml-evs in https://github.com/datalab-org/datalab/pull/1326.

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.2...v0.6.3

## v0.6.2 (August 2025)

This patch release adds a hotfix for broken media blocks when encoding TIF files (https://github.com/datalab-org/datalab/pull/1318).

#### What's Changed

* Fix serialisation of block data with nested file IDs in data model by @ml-evs in https://github.com/datalab-org/datalab/pull/1319

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.1...v0.6.2

## v0.6.1 (August 2025)

This patch release adds an API config option `CONFIG.ROOT_PATH` to allow
deployments to easily serve the API under a subpath (e.g., `\api`) on the
same subdomain as the app.
It also features a new validation model for block data, which should currently
have no user-facing effects, but will allow for more formal extensions of block
schemas in the future.

### What's Changed
* Add `DataBlockResponse` model to sanitize `blocks_obj` in API by @ml-evs in https://github.com/datalab-org/datalab/pull/1310
* Add `CONFIG.ROOT_PATH` option to deploy API from custom path by @ml-evs in https://github.com/datalab-org/datalab/pull/1315

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.6.0...v0.6.1

## v0.6.0 (August 2025)

This release includes significant new functionality and UI redesign, a  
fledgling plugin ecosystem, as well as several bug and quality-of-life
fixes, performance improvements and backwards-compatible API enhancements.

> [!WARNING]
> This release also bumps the supported MongoDB version all the way from v3 to v8. Whilst older MongoDB versions should still continue to work, version 8 will now be tested and used in the docker builds, so we recommend you upgrade. For existing databases this requires you to first dump the database using `mongodump` with the old MongoDB version, then upgrade to the new version and restore the database with `mongorestore`. If you unsure about this process then please ask us for help!

- Extra functionality for all data tables: column selection, persistent user
  preferences and improved filtering.
- Improved inventory management: native UI for hazard labels, CAS numbers and external barcodes,
  complementing the first release of the
  [`datalab-cheminventory-plugin`](https://github.com/datalab-industries/datalab-cheminventory-plugin)
  for two-way sync with [cheminventory.net](https://cheminventory.net).
- Starting materials can now also have synthesis information recorded for them.
- New blocks for UV-Vis data and *in situ* NMR data (developed in separate core
  plugin at
  [`datalab-app-plugin-insitu`](https://github.com/datalab-org/datalab-app-plugin-insitu)),
  as well as new file formats supported in the XRD (Rigaku's .rasx, variants of .xy), NMR (JCAMP-DX) blocks
  and media block (PDF documents).
- A fledgling plugin ecosystem with ways to easily add new blocks to a specific
  *datalab* instance ([docs](https://docs.datalab-org.io/en/v0.6.0/plugins/)), with [`datalab-server`](https://pypi.org/project/datalab-server) PyPI package for easier dependency management.
- Improved item search throughout the API, removing the need to search on
  whitespace or punctuation delimited words (e.g., ID matches will now begin after
  just 3 characters, rather than needing to type a full ID).
- More powerful UI block interactions via "events" that can be written purely Python ([docs](https://docs.datalab-org.io/en/v0.6.0/blocks/)).

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.5.2...v0.6.0

## v0.5.2 (March 2025)

This patch release makes several visual/interactivity improvements around
loading states in the UI, and adds two new blocks: FTIR and a tabular data
block for plotting data from within generic CSV/Excel files.

### What's Changed
* Fix docs link in mkdocs by @ml-evs in https://github.com/datalab-org/datalab/pull/1044
* Improve loading state for data-intensive blocks by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/1049
* Add support for reading excel-like spreadsheets in tabular data block by @ml-evs in https://github.com/datalab-org/datalab/pull/1052
* Add Login Splash Screen by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/907
* Added FTIR block and associated tests by @be-smith in https://github.com/datalab-org/datalab/pull/1061
* Update CITATION.cff by @ml-evs in https://github.com/datalab-org/datalab/pull/1069

### New Contributors
* @be-smith made their first contribution in https://github.com/datalab-org/datalab/pull/1061

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.5.1...v0.5.2

## v0.5.1 (January 2025)

This patch release simply pins the `uv` version used in builds to avoid future breakages.

### What's Changed

* Bump the github-actions group across 1 directory with 2 updates by @dependabot in https://github.com/datalab-org/datalab/pull/1031
* Update uv to 0.5.x now that dynamic versioning is supported by @ml-evs in https://github.com/datalab-org/datalab/pull/1032
* Pin uv by @ml-evs in https://github.com/datalab-org/datalab/pull/1039

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.5.0...v0.5.1

## v0.5.0 (December 2024)

This release is long overdue following the 8 pre-releases. The 0.5.x series now provides a stable base for us to begin some major overhauling of how we handle custom schemas and data blocks, both of which will form the basis of 0.6.x in the new year.

The Ansible playbooks at [datalab-ansible-terraform](https://github.com/datalab-industries/datalab-ansible-terraform) and the Python API package at [datalab-api](https://github.com/datalab-org/datalab-api) already both support this release.

Many thanks to all contributors: developers, user feedback and deployment managers!

> [!warning] Breaking changes
>
> * The Python server has been entirely repackaged with `uv` for much more streamlined dependency management (especially for external plugins). If you are using the docker deployments, then nothing should change for you, but developers may need to adjust their development setups following the [installation instructions](./INSTALL.md).

* The table component used to display all items has been entirely rewritten, and is now more visually responsive and can accommodate custom schemas/components.
* QR code generation and scanning for all items, optionally using the new [datalab pURL service](https://purl.datalab-org.io/) when configured with `VUE_APP_QR_CODE_RESOLVER_URL`.
* Following from the block info from the last release, the API now reports the schemas it is using at `/info/types`, ready for these to become more easily configurable at the deployment level. The edit page and item table are beginning to dynamically use this information.
* Improvements to the collections UI, allowing items to be added to collections more easily after creation.
* Ability to selectively share items with certain users; this will soon be expanded to user groups and projects (via collections) with configurable defaults.
* Several bug fixes to the UI, API (timezone consistency, tweaks to the LLM integration, better handling of permissions edge cases)
* Ease-of-use features and new configuration options for deployments.


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.4.4...v0.5.0


## v0.4.4 (August 2024)

This release primarily contains some bugfixes for the echem block, as well as tidying in preparation of the next release.

### What's Changed

* Removed unused css by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/826
* Remove final mentions of odbx.science by @ml-evs in https://github.com/datalab-org/datalab/pull/827
* Add routes for resolving items by refcode by @ml-evs in https://github.com/datalab-org/datalab/pull/807
* Fix block errors caused by seemingly defunct theme options in bokeh  by @ml-evs in https://github.com/datalab-org/datalab/pull/829
* Update to latest navani version, fixing Neware normalisation issues by @ml-evs in https://github.com/datalab-org/datalab/pull/836
* Reload echem data by default, unless disabled by @ml-evs in https://github.com/datalab-org/datalab/pull/840


**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.4.3...v0.4.4


## v0.4.3 (July 2024)

This release simply re-enables Firefox testing in the CI, and reorganises the associated cloud runs.

### What's Changed
* Re-enable Firefox e2e tests by @ml-evs in https://github.com/datalab-org/datalab/pull/711

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.4.2...v0.4.3


## v0.4.2 (July 2024)

This release adds an update to the batch item creation UI to include other item types, and includes a new preview of the tabular UI which can be accessed at the path `/next`, as well as several UI tweaks and fixes.

### What's Changed

* Rebrand repo to the group-agnostic gh organisation by @ml-evs in https://github.com/datalab-org/datalab/pull/809
* Change docker compose restart policy to "unless-stopped" by @ml-evs in https://github.com/datalab-org/datalab/pull/810
* Update INSTALL.md by @jdbocarsly in https://github.com/datalab-org/datalab/pull/816
* Fix logo link taking full screen width by @ml-evs in https://github.com/datalab-org/datalab/pull/821
* Improve sample table component by @BenjaminCharmes in https://github.com/datalab-org/datalab/pull/784
* Add simple component test for `ChemFormInput` by @ml-evs in https://github.com/datalab-org/datalab/pull/743
* Add ability to add batch of cells by @jdbocarsly in https://github.com/datalab-org/datalab/pull/797
* Add config options to automatically activate accounts from GitHub, email or any auth source by @ml-evs in https://github.com/datalab-org/datalab/pull/822
* Bump version number to 0.4.2 by @ml-evs in https://github.com/datalab-org/datalab/pull/824

**Full Changelog**: https://github.com/datalab-org/datalab/compare/v0.4.1...v0.4.2

## v0.4.1 (July 2024)

This minor release adds some quality-of-life fixes to the UI, a new cell format type "in situ (optical)" and tweaks to our development workflow.

### What's Changed

* Run vue3-recommended linting by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/756
* Corrected blockInfo computed property value by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/775
* Changes to pre-commit  by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/785
* Add 'optical' cellFormat by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/788
* Remove cheminventory import task (which is now in `datalab-api`) by @ml-evs in https://github.com/the-grey-group/datalab/pull/793
* Add gpt4o and other updated models by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/736
* Report runtime server config at `/info` and use this in UI by @ml-evs in https://github.com/the-grey-group/datalab/pull/801
* Development docker, pre-commit and eslint updates & refactoring by @ml-evs in https://github.com/the-grey-group/datalab/pull/805
* Disable `ChemicalFormula` component by @ml-evs in https://github.com/the-grey-group/datalab/pull/806

**Full Changelog**: https://github.com/the-grey-group/datalab/compare/v0.4.0...v0.4.1

## v0.4.0 (June 2024)

This release of *datalab* contains significant new functionality whilst broadly maintaining compatibility with the 0.3.x series.

It is also accompanied by the first release of the *datalab* Python API package (https://github.com/datalab-org/datalab-api), as well as the first release of the Ansible playbooks and Terraform rules (Azure only, for now) to automated *datalab* deployments (https://github.com/datalab-org/datalab-ansible-terraform).

Special thanks go to @vrajpatel9988 and especially @BenjaminCharmes who both made their first contributions to *datalab* in this release!

- User accounts: users can now update their name and contact info, as well as connect external accounts and regenerate API keys directly from the web UI. The ability to login via ORCID is now enabled by default (but must be configured at the instance level).
- Admin dashboard: adds the ability for admins to do user management from the UI directly.
- Electrochemistry block: support for Neware file formats, MPR files written by ECLab > 11.50 and cyclic voltammetry data.
- Equipment: A new entry type has been added to record the equipment in the lab used for certain operations
- Better default permissions on inventories: users can now create and edit inventory entries without requiring an admin.
- Automatic random IDs: The ability to generate random IDs for new samples was added, allowing *datalab* to be used as the source of IDs.
- Enhanced block-level documentation in the UI, and dynamic syncing of block-type metadata for improved extensibility.
- Added the admin ability to verify all user accounts before they can use *datalab*.
- General improvements to block error reporting and reactivity, as well as several bug fixes.


> [!note] Notes for upgrading to v0.4.0
>
> - Users now have an `"unverified"` status by default. For some deployments, this may require an admin to first self-verify their account directly with a database update (`"account_status" -> "active"`), after which they can verify all other users in the UI.
> - The data mount point of the `database` container in the default `./docker-compose.yml` has changed to use `/data/db` on the host system. Deployments using this configuration should be careful to backup and restore from their existing database, or continue to use the `docker volume` approach (feel free to raise an issue with any questions).
> - Similarly, the development set up has changed slightly and may need to be remade after upgrading.

### What's Changed
* Dynamically set production app container config in entrypoint by @ml-evs in https://github.com/the-grey-group/datalab/pull/605
* Visual style improvements, test updates and improved block UI by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/608
* Refactor mail config settings by @ml-evs in https://github.com/the-grey-group/datalab/pull/614
* Add Neware support and fix MPR issue by @ml-evs in https://github.com/the-grey-group/datalab/pull/617
* Hotfix for block errors and warnings UI that arise over multiple renderings by @ml-evs in https://github.com/the-grey-group/datalab/pull/615
* Use newly released galvani and NewareNDA packages by @ml-evs in https://github.com/the-grey-group/datalab/pull/625
* Update xrdml parser so it works with v2.0 by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/631
* Restrict relationship types in UI synthesis and constituents tables by @ml-evs in https://github.com/the-grey-group/datalab/pull/630
* Update copyright year in LICENSE by @ml-evs in https://github.com/the-grey-group/datalab/pull/622
* Allow browser context menu in tinymce fields by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/635
* Allow any authenticated user to generate an API key by @ml-evs in https://github.com/the-grey-group/datalab/pull/641
* Serve the identifier prefix in the `/info` response by @ml-evs in https://github.com/the-grey-group/datalab/pull/638
* Return user role from `/get-current-user` endpoint by @ml-evs in https://github.com/the-grey-group/datalab/pull/644
* Created component for editing account settings by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/627
* User registration: default display name to GitHub username when no profile name is set by @ml-evs in https://github.com/the-grey-group/datalab/pull/655
* Fix typo where CI tests were never run in chrome by @ml-evs in https://github.com/the-grey-group/datalab/pull/656
* Temporarily disable Firefox tests by @ml-evs in https://github.com/the-grey-group/datalab/pull/659
* Bump webpack-dev-middleware from 5.3.3 to 5.3.4 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/660
* Bump follow-redirects from 1.15.4 to 1.15.6 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/647
* Allow echem block to plot non-cyclic data by @ml-evs in https://github.com/the-grey-group/datalab/pull/665
* Add optional functionality to add starting materials from within the webapp by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/642
* Added validation for the user update route/UI by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/646
* Improve block warning/error reactivity in the UI by @ml-evs in https://github.com/the-grey-group/datalab/pull/666
* Add ability to generate .csv files within block callbacks by @ml-evs in https://github.com/the-grey-group/datalab/pull/621
* Debug flaky e2e tests by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/670
* Add option to generate ID automatically when creating items  by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/668
* Add default config for `VUE_APP_EDITABLE_INVENTORY` by @ml-evs in https://github.com/the-grey-group/datalab/pull/673
* Add codecov upload to CI by @ml-evs in https://github.com/the-grey-group/datalab/pull/677
* Disable codecov PR annotations by @ml-evs in https://github.com/the-grey-group/datalab/pull/681
* Add "equipment" item type by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/531
* Convert Whinchat to use langchain  by @vrajpatel9988 in https://github.com/the-grey-group/datalab/pull/661
* Bump langchain-core from 0.1.33 to 0.1.35 in /pydatalab by @dependabot in https://github.com/the-grey-group/datalab/pull/686
* Bump prettier, pre-commit hooks and some other deps by @ml-evs in https://github.com/the-grey-group/datalab/pull/685
* Allow starting materials and equipment to be edited by normal users by @ml-evs in https://github.com/the-grey-group/datalab/pull/672
* Bump pymongo from 4.6.2 to 4.6.3 in /pydatalab by @dependabot in https://github.com/the-grey-group/datalab/pull/689
* Use mocked API keys in API tests to fake different authentication scenarios  by @ml-evs in https://github.com/the-grey-group/datalab/pull/676
* Significant refactor of deployment docs  by @ml-evs in https://github.com/the-grey-group/datalab/pull/690
* Enable ORCID connection by default by @ml-evs in https://github.com/the-grey-group/datalab/pull/693
* Only fix PRs with pre-commit CI when asked by @ml-evs in https://github.com/the-grey-group/datalab/pull/697
* Upgrade cypress and other testing deps to allow Firefox testing by @ml-evs in https://github.com/the-grey-group/datalab/pull/699
* Update README with links to Python API by @ml-evs in https://github.com/the-grey-group/datalab/pull/701
* Add public deployment badge in README by @ml-evs in https://github.com/the-grey-group/datalab/pull/702
* Separate each browser test into separate run and temporarily disable Firefox by @ml-evs in https://github.com/the-grey-group/datalab/pull/703
* Add admin dashboard with user management controls by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/674
* Added a way to refresh API Key from Account Settings UI by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/700
* Recreate user index with new settings if already existing by @ml-evs in https://github.com/the-grey-group/datalab/pull/707
* Fix for saving collection blocks and error handling for excessively large blocks by @ml-evs in https://github.com/the-grey-group/datalab/pull/709
* Add `account_status` field (active, unverified or deactivated) to People model by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/687
* Update deployment instructions wrt. new datalab-ansible-terraform repo by @ml-evs in https://github.com/the-grey-group/datalab/pull/712
* Add UI for email registration/login by @ml-evs in https://github.com/the-grey-group/datalab/pull/528
* Serve data about available block types in API by @ml-evs in https://github.com/the-grey-group/datalab/pull/667
* Add upper pin to rosettasciio by @ml-evs in https://github.com/the-grey-group/datalab/pull/720
* Update tests for current user by @ml-evs in https://github.com/the-grey-group/datalab/pull/723
* Add ability to select between different chat models in the whinchat by @vrajpatel9988 in https://github.com/the-grey-group/datalab/pull/680
* Bump Flask and Werkzeug to the latest releases on the v3 series by @ml-evs in https://github.com/the-grey-group/datalab/pull/722
* Added `HelpBubble` component to display inline documentation in the UI by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/706
* Fix API key help message by @ml-evs in https://github.com/the-grey-group/datalab/pull/725
* Fix README badges by @ml-evs in https://github.com/the-grey-group/datalab/pull/730
* [pre-commit.ci] pre-commit autoupdate by @pre-commit-ci in https://github.com/the-grey-group/datalab/pull/728
* Revert pre-commit autoupdate for prettier by @ml-evs in https://github.com/the-grey-group/datalab/pull/734
* Populating dynamic block-level documentation as UI tooltips by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/719
* Make account status on registration be configurable by provider by @ml-evs in https://github.com/the-grey-group/datalab/pull/733
* Add notification-dot for user with unverified account_status by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/724
* Consider account status during auth and refactor API around blueprints by @ml-evs in https://github.com/the-grey-group/datalab/pull/727
* Add gravatar instructions and tweak account settings modal by @ml-evs in https://github.com/the-grey-group/datalab/pull/744
* Add block help to block title by @ml-evs in https://github.com/the-grey-group/datalab/pull/737
* Fix NMR block layout issue by @ml-evs in https://github.com/the-grey-group/datalab/pull/745
* Fix issue with landing page and tweak default docker-compose deployment by @ml-evs in https://github.com/the-grey-group/datalab/pull/746
* Improve admin dashboard styling and functionality by @BenjaminCharmes in https://github.com/the-grey-group/datalab/pull/748
* Add `API_URL` as a `meta` tag in HTML header of all UI responses by @ml-evs in https://github.com/the-grey-group/datalab/pull/750
* Add `CONFIG.APP_URL` to allow for customisable redirects on login/registration by @ml-evs in https://github.com/the-grey-group/datalab/pull/749
* Fix StyledInput component (v2) by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/751
* Bump version numbers by @ml-evs in https://github.com/the-grey-group/datalab/pull/753
* Add a Tabular data block that can handle simple CSVs and text files by @ml-evs in https://github.com/the-grey-group/datalab/pull/592
* Remove GET-out of route permissions by @ml-evs in https://github.com/the-grey-group/datalab/pull/754
* Tweak mount points, production Docker entrypoint and development environment by @ml-evs in https://github.com/the-grey-group/datalab/pull/763
* Default to ORCID ID as display name when ORCID user's name is private by @ml-evs in https://github.com/the-grey-group/datalab/pull/769
* Add process lock for remote filesystem scraper by @ml-evs in https://github.com/the-grey-group/datalab/pull/562
* Bump version number to v0.4.0 by @ml-evs in https://github.com/the-grey-group/datalab/pull/770

### New Contributors
* @BenjaminCharmes made their first contribution in https://github.com/the-grey-group/datalab/pull/627
* @vrajpatel9988 made their first contribution in https://github.com/the-grey-group/datalab/pull/661

**Full Changelog**: https://github.com/the-grey-group/datalab/compare/v0.3.2...v0.4.0

## v0.3.2 (February 2024)

This is a build hotfix for 0.3.x, where the incorrect versions of `navani` and `galvani` were being installed in docker builds (leading to missing support for ECLab >= 11.50).

### What's Changed

* Force galvani and navani update in lockfile by @ml-evs in https://github.com/the-grey-group/datalab/pull/602


**Full Changelog**: https://github.com/the-grey-group/datalab/compare/v0.3.1...v0.3.2

## v0.3.1 (February 2024)

This release makes a few fixes relative to 0.3.0, primarily around file uploads and internal database storage.

It also adds the ability for data blocks to pass errors and warnings to the front-end, which can be useful for helping describe incompatibilities in data, analysis or plotting dynamically.

### What's Changed

* Pin prettier version in Webapp to same version that is specified in pre-commit by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/589
* Downgrade pre-commit prettier by @ml-evs in https://github.com/the-grey-group/datalab/pull/593
* CSS cleanup by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/588
* Fix issue where plot data was always stored in db by @ml-evs in https://github.com/the-grey-group/datalab/pull/599
* Add ability for block errors and warnings to be passed through API to UI by @ml-evs in https://github.com/the-grey-group/datalab/pull/590
* Fix issue where previously uploaded file cannot be replaced by @ml-evs in https://github.com/the-grey-group/datalab/pull/594

**Full Changelog**: https://github.com/the-grey-group/datalab/compare/v0.3.0...v0.3.1

## v0.3.0 (February 2024)

This is the long overdue v0.3.0 release of datalab, which coincides with many new deployments popping up. It is strongly recommended to upgrade and continue to keep up-to-date with releases as they come out. There are no intentional breaking changes between this release and the previous release candidates, so please report any issues you come across on the [GitHub issue tracker](https://github.com/the-grey-group/datalab/issues).

Thanks to new contributor @elbee99 who has added support for Raman spectroscopy, plus new contributors with as-of-yet unreleased changes!

- Support for Biologic data files created with the most recent versions of ECLab 11.50+, plus enhanced support for Arbin data files
- A new 1D Raman block that can parse both Renishaw WDF and Oxford Instrument's spectra
- Ability to group samples and other entries into collections
- Support for new authentication methods, such as magic links via email
- Significant refactoring and modularization to ease the process of new contributions
- Simplified deployment procedure via Docker
- Automated snapshot backups


### What's changed?

* Add concept of user manager permissions by @ml-evs in https://github.com/the-grey-group/datalab/pull/417
* Add UI for collections, fix local graphs and improve tables by @ml-evs in https://github.com/the-grey-group/datalab/pull/404
* Adjust default echem subsampling by @ml-evs in https://github.com/the-grey-group/datalab/pull/426
* Version bumps and linting tweaks by @ml-evs in https://github.com/the-grey-group/datalab/pull/429
* Remote filesystem scanning improvements by @ml-evs in https://github.com/the-grey-group/datalab/pull/430
* Implemented Raman block by @elbee99 in https://github.com/the-grey-group/datalab/pull/422
* Move echem block to its own app submodule by @ml-evs in https://github.com/the-grey-group/datalab/pull/433
* Switch from flake8+isort to ruff by @ml-evs in https://github.com/the-grey-group/datalab/pull/434
* Update vue/cli to v5 by @ml-evs in https://github.com/the-grey-group/datalab/pull/432
* Tweak to remote file system caching for improved page loads by @ml-evs in https://github.com/the-grey-group/datalab/pull/435
* Enable Arbin res file parsing by adding mdbtools/0.7.1 build to server Dockerfile  by @ml-evs in https://github.com/the-grey-group/datalab/pull/436
* Better sanitize inputs for plot cycle selector by @ml-evs in https://github.com/the-grey-group/datalab/pull/438
* Add sample/user/cell counters to deployment about page by @ml-evs in https://github.com/the-grey-group/datalab/pull/383
* Fix last modified timezone and make value dynamic by @ml-evs in https://github.com/the-grey-group/datalab/pull/439
* Restructure NMR block module and add tests by @ml-evs in https://github.com/the-grey-group/datalab/pull/441
* Add basic permissions to files  by @ml-evs in https://github.com/the-grey-group/datalab/pull/445
* Fix broken README link and update affiliations by @ml-evs in https://github.com/the-grey-group/datalab/pull/448
* Manual overhaul of API docs by @ml-evs in https://github.com/the-grey-group/datalab/pull/451
* Fix bug where user cannot be created with blank display name by @ml-evs in https://github.com/the-grey-group/datalab/pull/456
* Bump navani and try to accommodate other deps by @ml-evs in https://github.com/the-grey-group/datalab/pull/457
* Update INSTALL.md by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/458
* Add subtitled intro video to README by @ml-evs in https://github.com/the-grey-group/datalab/pull/459
* Bump @babel/traverse from 7.22.10 to 7.23.2 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/463
* Bump apollo-server-core from 3.12.0 to 3.12.1 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/446
* Bump tinymce from 5.10.7 to 5.10.8 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/465
* Support .wdf files for 1D Raman by @elbee99 in https://github.com/the-grey-group/datalab/pull/466
* Add more details to README by @ml-evs in https://github.com/the-grey-group/datalab/pull/479
* Adding limits on file uploads by @ml-evs in https://github.com/the-grey-group/datalab/pull/475
* Improve login/logout UI to support multiple authentication mechanisms by @ml-evs in https://github.com/the-grey-group/datalab/pull/384
* Remove unnecessary scope for GitHub OAuth by @ml-evs in https://github.com/the-grey-group/datalab/pull/483
* Tweak to deployed documentation by @ml-evs in https://github.com/the-grey-group/datalab/pull/485
* Revamp installation docs with additional configuration/administration/deployment info by @ml-evs in https://github.com/the-grey-group/datalab/pull/490
* [pre-commit.ci] pre-commit autoupdate by @pre-commit-ci in https://github.com/the-grey-group/datalab/pull/493
* Bump browserify-sign from 4.2.1 to 4.2.2 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/480
* Rework e2e tests by @ml-evs in https://github.com/the-grey-group/datalab/pull/504
* CI build optimisations by @ml-evs in https://github.com/the-grey-group/datalab/pull/497
* Fix file permissions issues by @ml-evs in https://github.com/the-grey-group/datalab/pull/511
* Labspec 1D Raman compatibility by @elbee99 in https://github.com/the-grey-group/datalab/pull/477
* Make sure cypress cloud runs are recorded by @ml-evs in https://github.com/the-grey-group/datalab/pull/515
* Clarify refcode prefix docs and config by @ml-evs in https://github.com/the-grey-group/datalab/pull/516
* Add note about GitHub callback URL in docs by @ml-evs in https://github.com/the-grey-group/datalab/pull/517
* Bump to cypress 13 and remove flaky tests in CI by @ml-evs in https://github.com/the-grey-group/datalab/pull/519
* Additionally e2e test Firefox & Chrome by default by @ml-evs in https://github.com/the-grey-group/datalab/pull/521
* Improve GitHub OAuth connection by @ml-evs in https://github.com/the-grey-group/datalab/pull/523
* Fix scope order for GitHub OAuth app by @ml-evs in https://github.com/the-grey-group/datalab/pull/525
* Generate default `SECRET_KEY` from platform-specific info by @ml-evs in https://github.com/the-grey-group/datalab/pull/527
* Make Flask session lifetime configurable by @ml-evs in https://github.com/the-grey-group/datalab/pull/526
* Add ability to register and sign-in via email magic links by @ml-evs in https://github.com/the-grey-group/datalab/pull/484
* Check and warn for missing secrets in server startup logs by @ml-evs in https://github.com/the-grey-group/datalab/pull/529
* Miscellaneous tidying by @ml-evs in https://github.com/the-grey-group/datalab/pull/532
* remove option to add a "Test Block" on the edit page by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/535
* Promote `invoke` to a real dependency rather than dev dependency by @ml-evs in https://github.com/the-grey-group/datalab/pull/541
* Fix `y_options` bug when plotting 1D Raman by @ml-evs in https://github.com/the-grey-group/datalab/pull/542
* Native support for automatic backups by @ml-evs in https://github.com/the-grey-group/datalab/pull/467
* Add rotating file log handler and simplify streamed log messages by @ml-evs in https://github.com/the-grey-group/datalab/pull/545
* Update backup docs by @ml-evs in https://github.com/the-grey-group/datalab/pull/544
* Bump follow-redirects from 1.15.2 to 1.15.4 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/533
* Bump tinymce from 5.10.8 to 5.10.9 in /webapp by @dependabot in https://github.com/the-grey-group/datalab/pull/508
* Update galvani to 0.3.0 by @ml-evs in https://github.com/the-grey-group/datalab/pull/551
* Pin `openai` to 0.28 until we can migrate by @ml-evs in https://github.com/the-grey-group/datalab/pull/555
* Bump aiohttp from 3.9.1 to 3.9.2 in /pydatalab by @dependabot in https://github.com/the-grey-group/datalab/pull/559
* Add UI for adding an existing item to an existing collection by @ml-evs in https://github.com/the-grey-group/datalab/pull/553
* Bump navani to support ECLab >= 11.50 by @ml-evs in https://github.com/the-grey-group/datalab/pull/563
* [pre-commit.ci] pre-commit autoupdate by @pre-commit-ci in https://github.com/the-grey-group/datalab/pull/564
* Add spacing above logo by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/575
* Tweaks and bugfixes for collection assignment UI, badge styles and navbar by @jdbocarsly in https://github.com/the-grey-group/datalab/pull/566
* Add drop shadow to badge hover  by @ml-evs in https://github.com/the-grey-group/datalab/pull/579
* Upgrade mdbtools per new galvani version by @ml-evs in https://github.com/the-grey-group/datalab/pull/581
* Disable ORCID sign-in UI for now by @ml-evs in https://github.com/the-grey-group/datalab/pull/580
* Prepare 0.3.0 release by @ml-evs in https://github.com/the-grey-group/datalab/pull/583

### New Contributors
* @elbee99 made their first contribution in https://github.com/the-grey-group/datalab/pull/422
* @pre-commit-ci made their first contribution in https://github.com/the-grey-group/datalab/pull/493

**Full Changelog**: https://github.com/the-grey-group/datalab/compare/v0.2.5...v0.3.0
