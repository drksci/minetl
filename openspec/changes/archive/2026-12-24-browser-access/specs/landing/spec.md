# Spec Delta

## Purpose

Defines how a source is checked and fetched and how its responses are stored exactly as served, so that
every later step works from immutable local bytes and never from the publisher.

## ADDED Requirements

### Requirement: The browser step
When the plain request is refused, `check`, `land`, `run`, `add` and `discover` SHALL ask a headless browser, which
identifies itself as it is, for the whole address, query included. It MUST NOT solve a CAPTCHA, log in or use
credentials, and a challenge it does not pass by itself is a refusal. `probe` MUST NOT have this step behind its plain
request. Without the browser on the machine the step is a refusal that says so, and the run goes on.

#### Scenario: Refused, then answered
- **WHEN** a host refuses the plain request and serves the browser
- **THEN** the units are landed

#### Scenario: No browser here
- **WHEN** node, playwright-core or Chrome is missing
- **THEN** the source is refused with that reason and the other sources are fetched

### Requirement: The browser keeps the body as served
The browser step SHALL keep the bytes as served, whether the browser would download or show them, and MUST NOT keep a
rendered page. A web page in place of a file is a refusal. A body over the size limit is not kept.

#### Scenario: A web page instead of a file
- **WHEN** the browser is shown an HTML page and nothing else follows it
- **THEN** nothing is stored and the source is refused

### Requirement: The snapshot names the step
A snapshot SHALL name the steps other than the plain request that answered. The names MUST NOT change its id or make a
new snapshot.

#### Scenario: A browsed source
- **WHEN** units are landed by the browser
- **THEN** the snapshot names the browser step

#### Scenario: The same bytes by another step
- **WHEN** a source landed by the plain request is later landed by the browser, unchanged
- **THEN** no new snapshot is written

### Requirement: One browser session for each host
A command SHALL use one browser for its whole run, with one in-memory session for each host, so that a site's check runs
once. After the browser has answered for a host, later fetches from it SHALL go to the session, one at a time with the
host's pause; hosts MUST NOT wait for one another.

#### Scenario: Ten downloads
- **WHEN** ten files are fetched from a host that sets a cookie by a check on its first page
- **THEN** the check runs once and the plain request is asked once

### Requirement: Nothing of the session is kept
Cookies MUST NOT leave the browser session: they are not copied to another client, stored or logged, and no profile is
kept on disk. The browser SHALL be gone when the command ends, however it ends.

#### Scenario: After a run
- **WHEN** a run that used a host's cookie ends
- **THEN** no cookie value is in the store, the snapshots or the log

#### Scenario: The command is interrupted
- **WHEN** a command is interrupted while the browser is waiting for a host
- **THEN** no browser process is left

### Requirement: A blocked source has been tested beside a browser
An entry marked `not_filled: blocked` SHALL give in its note the date of a `probe --compare` whose control site passed, and what our client and a headless browser each got. An entry whose data is on a host that refused both SHALL be marked `blocked` unless the owner decided otherwise (D175). One whose data's host answers SHALL NOT be; a web page that answers and only links to a refusing host is still blocked.

#### Scenario: Refused to both
- **WHEN** a host refuses our client and the headless browser, and the control site passes
- **THEN** the entry's note gives the date and both answers, and the entry is `not_filled: blocked`

#### Scenario: The browser passes
- **WHEN** a host refuses our client and serves the source's data to the headless browser
- **THEN** the entry is not marked blocked and the source is fetched through the browser step
