<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->

# Installation

*datalab* is intended to be deployed on a persistent server accessible on the web that can act as a data management platform
for a group of researchers.

You may personally be looking for how to interact with an existing *datalab*
instance, in which case please check out the separate Python API package at
[datalab-org/datalab-api](https://github.com/datalab-org/datalab-python-api).

The instructions below outline how to make a development installation on your local machine.
We strongly recommend following the deployment instructions on [docs.datalab-org.io](https://docs.datalab-org.io/en/stable/deployment/) if you are deploying for use in production.

This repository consists of two components:

- a Flask-based Python web server (`pydatalab`) that communicates with the database backend
- a Vue.js web application for the user interface.

`pydatalab` can in principle be used without the web app frontend through its JSON API.

## Local (development) installation

To run *datalab*, you will need to install the environments for each component.

As is typical of server applications, *datalab* is primarily tested on Linux.
While unsupported, the instructions should also work on Windows (via [Windows Subsystem for Linux](https://learn.microsoft.com/en-us/windows/wsl/install), with limited support for plain Windows) or macOS.
For unsupported operating systems, we recommend the Docker-based installation instructions in [deployment.md](deployment.md).

Firstly, from the desired folder, clone this repository from GitHub to your local machine with `git clone https://github.com/datalab-org/datalab`.
If you are not familiar with `git` or GitHub, you can do worse than reading through the [GitHub getting started documentation](https://docs.github.com/en/get-started/start-your-journey/about-github-and-git).

Your local development *datalab* can be configured with all the options as a real *datalab*; these are expected in the same places as described in [Server configuration](https://docs.datalab-org.io/en/latest/config/), and can be set with environment variables or a config file, with additional config and secrets provided in `.env` files in the `pydatalab/`  and `webapp/` directories for development purposes.

There are two main options for creating a local installation:

1. Natively on your host machine, with a Python virtual environment for the server and Node.js for the web app.
2. Using Docker with docker compose for a consistent, reproducible environment.

### Docker development environment

!!! note "Docker version requirements"
    The Docker builds described here require a recent Docker Engine with the
    [Compose](https://docs.docker.com/compose/install/) (v2.37.0 or newer) and
    [buildx](https://docs.docker.com/build/concepts/overview/#buildx) plugins.
    The frontend images are built on top of the corresponding API image (to
    collect any plugin UI panels) via a `service:` build context, which is only
    resolved reliably when Compose builds with
    [Bake](https://docs.docker.com/guides/compose-bake/), the default since
    Compose v2.37.0.

    With older versions, building the frontend alone (e.g.,
    `docker compose --profile prod up --build app`) fails with
    `failed to solve: invalid reference format`. Either upgrade Docker, or
    opt in to Bake with `COMPOSE_BAKE=true` (Compose v2.33.0 or newer).
    You can check your versions with `docker compose version` and
    `docker buildx version`.

The complete development stack can be run with Docker Compose:

```shell
docker compose --profile dev up --build
```

This starts the web app at [http://localhost:8081](http://localhost:8081), the API at
[http://localhost:5001](http://localhost:5001), and MongoDB at
`mongodb://localhost:27018`. Changes under `pydatalab/` and `webapp/` are
bind-mounted into the containers and trigger the respective development servers to reload.

After registration, you can make yourself admin with the command
```shell
docker compose exec api-dev /opt/.venv/bin/invoke admin.change-user-role \
  --display-name "Your Name" --role admin
```

Stop the stack with `docker compose --profile dev down`. Add `--volumes` to also remove its
development database and uploaded files.

To run the e2e tests against this stack, start it in testing mode with
`PYDATALAB_TESTING=true docker compose --profile dev up --build`, then run
`yarn test:e2e:docker` from `webapp/`, which creates the e2e test users inside the `api-dev`
container.

### Native installation

#### `pydatalab` server installation

The instructions in this section will leave you with a running *datalab* server on your host machine, as implemented in the `pydatalab` Python package.

##### Database installation

*datalab* uses MongoDB as its database backend.
This requires a MongoDB server to be running on your desired host machine.

1. Install the free MongoDB community edition (v8 is the currently supported version) -- see the full instructions for your OS on the [MongoDB website](https://docs.mongodb.com/manual/installation/).
    * You can alternatively run the MongoDB via Docker using the config in this package with `docker compose up database`; if you run into platform-dependent permissions issues you can use a [`docker-compose.override.yml`](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/) file to adjust things for your system (see [deployment instructions](deployment.md) for more details of the Dockerised installation process).
    * For MacOS users, MongoDB is also available via [HomeBrew](https://github.com/mongodb/homebrew-brew).
    * You will need to ensure that MongoDB is running (rather than just installed) -- either run manually each time you run the `pydatalab` server set up MongoDB to run as a service on your computer.
    * If you wish to view the database directly, MongoDB has several GUIs, e.g. [MongoDB Compass](https://www.mongodb.com/products/compass) or [Studio 3T](https://robomongo.org/).

##### Python setup

The next step is to set up a Python environment that contains all of the required dependencies with the correct versions.
The currently supported versions can be found in the `pyproject.toml` file.
We strongly recommend using a tool to manage Python versions on your machine, to avoid breakages based on your OS's Python versioning (e.g., [`uv`](https://github.com/astral-sh/uv)).

###### Installation with `uv` or `venv`

We recommend using [`uv`](https://github.com/astral-sh/uv) (see the linked repository or the [uv documentation](https://docs.astral.sh/uv) for installation instructions) for managing your *datalab* installation.

You could also use the standard library `venv` module, but this will not allow you to install pinned dependencies as easily, and is significantly slower than `uv`.

1. Create a virtual environment for *datalab*, ideally inside the `pydatalab` directory.
    - For `uv`, you can run `uv sync` to automatically install a compatible Python version and the relevant dependencies into a virtual environment.
    - For `venv`, this can be done with `python -m venv .venv` for a pre-installed appropriate Python version.
    - Either way, you will be left with a folder called `.venv` in your `pydatalab` directory that bundles an entire Python environment.
2. Activate the virtual environment (again, optional for `uv`) and install dependencies. One can either use the loosely pinned dependencies in `pyproject.toml`, or the locked versions in `uv.lock`.

=== "Installation with `uv`"

    ```shell
    # EITHER: Install all dependencies with locked versions (recommended)
    uv sync --all-extras --dev --locked
    # OR: Install all dependencies with loosely pinned versions
    uv pip install -e '.[all]'
    ```

=== "Installation with `venv`"

    ```shell
    source .venv/bin/activate
    # Install all dependencies with loosely pinned versions
    pip install -e '.[all]'
    ```

###### Installing with plugins

If you would like to install *datalab* together with one or more plugins (e.g., custom data blocks from a third-party repository or a local checkout), create a `plugins.toml` file at the root of the repository (alongside `pydatalab/` and `webapp/`) declaring the plugin packages and their sources, then run:

```shell
cd pydatalab
uv run invoke dev.install
```

This merges `plugins.toml` into a working copy of `pyproject.toml` under `./build/`, re-locks dependencies, installs everything into the currently active *datalab* virtual environment, and collects any custom Vue panels when the webapp source is present. No separate panel collection command is required. The same task is used by the Docker builds and can be wired into the Ansible deployment role, so the `plugins.toml` you write locally is the same artifact used in production.

See the [plugins documentation](plugins.md) for the `plugins.toml` format and a full description of the install procedure.

###### Running the development server

Run the server from the `pydatalab` folder with either:

=== "Launching with `uv`"

    ```shell
    cd pydatalab
    uv run invoke dev.serve
    ```

=== "Launching with `venv`"

    ```shell
    cd pydatalab
    source .venv/bin/activate
    invoke dev.serve
    ```

This is a thin wrapper around `flask run` that defaults to port 5001 with `--reload` enabled and injects an insecure development secret key if `PYDATALAB_SECRET_KEY` is not already set in the environment.
Pass `--no-reload` to disable the Werkzeug reloader, or `--testing` to enable `CONFIG.TESTING` (required for logging in as test users — see below).
Unlike in deployments, where `CONFIG.DEBUG` is off by default, debug-level logs are enabled unless `PYDATALAB_DEBUG` is set (e.g., in `.env`); pass `--no-debug-logs` to disable them.

If you would rather invoke Flask directly, the equivalent command is:

```shell
uv run flask --app 'pydatalab.main' run --reload --port 5001
```

The server should now be accessible at [http://localhost:5001](http://localhost:5001).
If the server is running, navigating to this URL will display a simple dashboard.

Should you wish to contribute to/modify the Python code, you may wish to perform these extra steps:

1. From an activated virtual environment (or prepending `uv run`), run `pre-commit install` to begin using `pre-commit` to check all of your modifications when you run `git commit`.
    - The hooks that run on each commit can be found in the top-level `.pre-commit-config.yml` file.
1. From an activated virtual environment, the tests on the Python code can be run by executing `pytest` from the `pydatalab/` folder (or `uv run pytest`).

##### Additional notes

- If the Flask server is running when the source code is changed, it will generally hot-reload without needing to manually restart the server.
This can be controlled with the `--reload` flag to the `flask run` command.
- You may have to set `MONGO_URI` in your config file or environment variables (`PYDATALAB_MONGO_URI`) depending on your MongoDB setup, to e.g., `PYDATALAB_MONGO_URI=mongodb://localhost:27017/datalabvue`.

#### Web app

1. If you do not already have it, install `node.js` and the Node Package Manager (`npm`).
It is recommended not to install node using the official installer, since it is difficult to manage multiple versions or uninstall, and permissions issues may arise.
Instead, it is recommended to install and manage versions using the [node version manager (nvm)](https://github.com/nvm-sh/nvm#installing-and-updating): `nvm install --lts`.
You will need a version compatible with the `node` version listed in the `engines` section of `webapp/package.json`.

2. Once installed, use it to install the `yarn` package manager: `npm install --global yarn`
From this point on, the `npm` command is not needed - all package and script management for the webapp is handled using `yarn`.
3. Navigate to the `webapp/` directory in your local copy of this repository and run `yarn install` (requires ~400 MB of disk space).
4. Run the webapp from a development server with `yarn serve`.

##### Additional notes

Similar to the Flask development server, these steps will provide a development environment that serves the web app at [http://localhost:8081](http://localhost:8081) (by default) and automatically reloads it as changes are made to the source code.

Various other development scripts are available through `yarn`:

- `yarn lint`: Lint the JavaScript code using `eslint`, identifying issues and automatically fixing many. This linting process also runs automatically every time the development server reloads.
- `yarn test:component`: run the component tests using `cypress`. These test individual functions or components, and run headless by default.
- `yarn test:e2e`: run end-to-end tests using `cypress`. This will build and serve the app, and launch an instance of Chrome where the tests can be interactively viewed. Like the component tests, these tests can also be run without the GUI using `yarn test:e2e --headless`. Note: currently, the tests make requests to the server running on `localhost:5001`, which must be in testing mode (e.g., `uv run invoke dev.serve --testing`). The tests log in as test users created by the `dev.seed-e2e-users` invoke task, which Cypress runs itself via `uv`; this uses the database and secret key from `pydatalab/.env`, so the API must use the same settings (as it does when started with `dev.serve`). Set `DATALAB_E2E_SEED_COMMAND` to run it some other way; `yarn test:e2e:docker` does this for the Docker development environment (see above).
- `yarn build`: Compile an optimised, minimised, version of the app for production.

## Development notes

### Adding new dependencies

Previously, *datalab* used `pipenv` for dependency management, which enforced a
strict lockfile of dependencies that effectively forced all dependencies to be updated when
adding a new one.
This is no longer the case, and the `pyproject.toml` file is now the canonical
source of dependencies, with `uv.lock` providing the strict locked versions for
testing.
Now, we use the `uv` functionality to create lock files
(and thus it is assumed that you installed the package in a `uv` virtual
environment, as described above).

To add a new dependency, add it to the `pyproject.toml` file in the
appropriate section (e.g., `[project.optional-dependencies.server]` for general dependencies, or `[project.optional-dependencies.apps]` for block-specific dependencies).
Ideally, this should be added with a "tilde" version specifier (`~=`) to ensure
that the dependency is updated to the latest compatible version when the
underlying project updates.

Finally, recreate the lock files with:

```shell
uv lock
```
### Test server authentication/authorisation

There are two approaches to authentication when developing *datalab* features locally.

1. Test users with magic-link login URLs (recommended), which requires the server to run in testing mode
   (`uv run invoke dev.serve --testing`, or `PYDATALAB_TESTING=true`). Create some test users (active accounts
   with random `@datalab.test` email addresses) with:

   ```shell
   uv run invoke dev.create-test-user --count 3
   uv run invoke dev.create-test-user --role admin
   ```

   A specific user can be created or updated with
   `--username alice --display-name "Alice" --role manager`.

   Then list the test users with their roles, groups and login links:

   ```shell
   uv run invoke dev.list-test-users
   ```

   Each link is a login token (valid, and reusable, for one hour), minted directly
   instead of being sent by email, pointing at `PYDATALAB_APP_URL`. Open each link
   and confirm that you want to sign in, using a
   separate private browser window to test roles, groups and permissions as
   several users at once. The server only accepts these links for `@datalab.test`
   users; as this domain cannot receive email, they cannot be used to log in as a
   real user.
2. Local OAuth setup. This requires registering an OAuth app with one of the
   implemented providers (e.g., GitHub, ORCID), configuring the credentials
   locally (see the [configuration documentation](https://docs.datalab-org.io/en/latest/config/) for more details) and then logging into *datalab* normally.
   - In this case, the user will also need to be activated when it is created.
     This can be done by manually editing the user in the database (setting
     `account_status` to `'active'`), or by running the `admin.activate-user`
     invoke task.
   - For testing admin functionality, the user can also be promoted with
     the `admin.change-user-role` invoke task.

Finally, all API tests can be run with variable authentication.
There are [pytest fixtures](https://docs.pytest.org/en/7.1.x/how-to/fixtures.html) that provide
test clients for unauthenticated, unauthorized, normal user and admin user
access.
As many authorisation cases should be tested as possible.
