# Using tools

Tools are optional applications for analysing, comparing, or otherwise working
with data in datalab. Unlike a [data block](blocks/index.md), which displays data
attached to one item, a tool can work across several items or provide a complete
working environment.

This page explains how signed-in users open and use tools. Deployment
administrators should start with [Installing and maintaining plugins](plugins.md#installing-and-maintaining-plugins),
and developers with [Developing tool plugins](plugin-development/tool-plugin.md).

## Open a tool

1. To start without a selection, click **Tools** in the main navigation. Choose
   a tool from the quick list, or choose **All tools** to open the complete
   catalog.
2. To start with existing items, select rows in a supported table, open
   **Actions**, and choose the tool's action. Actions appear in the tables they
   support. An action can be disabled when you select too few or too many items.

If an action is missing, check **Tools → All tools**. A tool may be unavailable
to your account, disabled for this deployment, or missing from the installation.
Ask the deployment administrator if it is still absent.

Selected-items actions pass item refcodes as input. When the tool loads item
data through permission-aware datalab interfaces, your account's permissions
determine which data it can access.

## Tool types

| Type | Where it opens | What to expect |
|---|---|---|
| **In-app tool** | Below the normal datalab navigation | A focused interface that behaves like part of datalab |
| **Standalone tool** | A separate application, usually in a new tab | A complete application or working environment with its own interface |

An in-app tool uses your datalab browser session. A standalone tool can request
a delegated tool session to access your data at the standard user role.
Depending on the tool, relaunching can replace, reuse, or extend that session.
If the tool reports an expired session or HTTP 401, return to datalab and
launch it again.

Keep a standalone tool's launch URL private. It can contain a short-lived,
single-use launch code. Create long-lived item access in datalab, such as a
QR code for a physical sample.

Tool plugins are trusted extensions selected by the deployment administrator.
In particular, an in-app tool runs administrator-approved JavaScript inside the
signed-in datalab application.

## Available tool documentation

The tools installed on an instance vary. The following companion tools document
their own behavior:

- [Item comparison](https://matgenix.github.io/datalab-item-comparison-tool/)
  compares metadata and data blocks for selected items in datalab.
- [datalab-jupyter](https://github.com/Matgenix/datalab-jupyter#using-jupyterlab)
  opens JupyterLab as a standalone tool and can create a notebook for selected
  items.

For another tool, follow the documentation linked by its maintainers or contact
the administrator who installed it.
