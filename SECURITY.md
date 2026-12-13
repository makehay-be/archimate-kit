# Security Policy

## Supported versions

Only the latest release of archimate-kit receives security fixes. Please
upgrade before you report an issue.

## Reporting a vulnerability

Please do not report security issues in public issues, pull requests or
discussions.

Report them privately through GitHub instead: open the **Security** tab of this
repository and choose **Report a vulnerability**. GitHub's documentation
explains
[how private vulnerability reporting works](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability).

Please include:

- the version of archimate-kit and of Python you used;
- a minimal spec or the steps that reproduce the issue;
- what happens, and what you expected to happen instead.

The maintainer follows up in the private advisory. Once a fix is released, the
advisory is published, crediting you unless you prefer to stay anonymous.

## Scope

archimate-kit runs locally. It uses only the Python standard library and makes
no network connections. Issues we consider security vulnerabilities include:

- a crafted spec that leads to code execution;
- a crafted spec that makes the plugin read or write files outside the paths
  you gave it;
- generated output (SVG, `.drawio`, `.archimate`) that contains active content,
  such as a script, injected through the labels in a spec.

Out of scope:

- A crash, a hang or a wrong diagram on a malformed spec. That is a bug: please
  open a regular issue.
- A share link that exposes the model. The link carries the whole model by
  design, so anyone who has it can read the model; share it as you would share
  the model itself.
- Vulnerabilities in Python, in an external rasterizer, in Archi, in draw.io or
  in Claude Code. Please report those to their own projects.
