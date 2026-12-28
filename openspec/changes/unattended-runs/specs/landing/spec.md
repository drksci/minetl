# Spec Delta

## MODIFIED Requirements

### Requirement: Polite and bounded fetching
The requests of one source to a host SHALL be a pause apart, and one run SHALL send a host one request at a time, whatever the source. A transient failure SHALL be retried with backoff. A refusal SHALL NOT be retried: the access ladder of D83 is followed. A block stands unless the owner decided otherwise for that source (D175). Each wait for the server's next bytes SHALL be bounded; the total time of one answer is not.

#### Scenario: Transient failure
- **WHEN** a request returns 503, then 504, then 200
- **THEN** the body is returned once, after a longer wait each time

#### Scenario: Refusal
- **WHEN** a request returns 401, 403 or 451
- **THEN** the same request is not sent again

#### Scenario: A silent server
- **WHEN** a server sends nothing for the read timeout, 120 seconds unless the entry says otherwise
- **THEN** the request ends as `transient`, and is not retried after the source's time cap

#### Scenario: A slow and steady answer
- **WHEN** an answer keeps arriving, however slowly, and the source's time cap passes
- **THEN** it is received to its end, and its host is held until then

#### Scenario: Files on a host that no entry names
- **WHEN** two collections of one run have their files on the same third host
- **THEN** no two requests to that host are under way at once, and each begins the host's pause after the last one ended

### Requirement: Every command remembers a failing host
`run`, `check`, `land`, `add` and `discover` SHALL NOT ask a host that has failed three times in a day with no answer between, and SHALL record whether it answered; a silence or a refusal is a failure. `add` and `discover` count any error while they list as one, and the check of a draft as `check` does. The five and `probe` share the record. For `run`, an attempt on a source counts once, and one that received pages before its time cap is an answer.

#### Scenario: Two sources of one host
- **WHEN** three checks of sources on one host have ended because it did not answer, and another source of that host is checked
- **THEN** it sends no request and says why

#### Scenario: The host answers again
- **WHEN** a host answers after two failures
- **THEN** the count starts again

#### Scenario: Only the check of a draft fails
- **WHEN** a host serves its listing to `add` or `discover` and refuses the page that the draft's check asks for
- **THEN** the refusal is recorded as the host's last answer

#### Scenario: A draft that nothing was sent for
- **WHEN** a draft cannot be built, or its client has stopped asking the host
- **THEN** nothing is recorded of the host

#### Scenario: A dead host in a run
- **WHEN** a run has five sources due on a host that does not answer
- **THEN** three are tried, no request is sent for the other two, which are not said to have failed, and sources of other hosts are fetched

#### Scenario: What a run left alone is said
- **WHEN** a run has left a host alone
- **THEN** `run` and `status` name the host, until when, and how many sources wait for it

### Requirement: Landing by hand and a run exclude each other
`land` SHALL take the lock of the store that `run` takes, and SHALL ask for nothing while another holds it.

#### Scenario: A run is working
- **WHEN** `land` is started while `run` works on the store
- **THEN** it says so and since when, sends no request, and exits 1

### Requirement: Each cadence has its own period
A source SHALL be asked again after the period its entry's cadence names: every run, a day, a week, 30 days, half a year
or a year. One that is `one-off` or `frozen` SHALL be asked again only when a person names it in `run --accept`, or when
its entry asks the publisher for something else than its last fetch did. A cadence with no known period SHALL be asked
weekly. A period SHALL count as over twelve hours before its end, or at half of it when that is less.

#### Scenario: A yearly source
- **WHEN** a source whose cadence is `annual` was fetched 364 days ago
- **THEN** `run` asks its publisher for nothing, and a day later it is due

#### Scenario: A source that was published once
- **WHEN** the options of a `one-off` source that was fetched years ago are changed
- **THEN** the next run fetches it once, and a changed title alone fetches nothing

#### Scenario: A daily source and a daily timer
- **WHEN** a run is started at about the same time each day, some minutes earlier or later
- **THEN** a source whose cadence is `daily` is asked in each of them

### Requirement: A source may be asked on every run
An entry with the cadence `always` SHALL be due whenever `run` is started, subject to the wait that follows a failed attempt.

#### Scenario: Unchanged since the last run
- **WHEN** `run` is started twice in a minute and the file has not changed
- **THEN** the second run asks once, receives no body and writes no snapshot

## ADDED Requirements

### Requirement: A failed source waits for another day
A source whose last attempt failed or was held SHALL be asked again after one day, and after two, four and then seven days as attempts go on failing, whatever the cause and whatever its cadence. A turn that ended at the time cap with something received is not a failure. `run --accept <source>` SHALL ask at once, and a source whose entry or connector changed since its last attempt SHALL be asked at the next run.

#### Scenario: Held, with a weak change marker
- **WHEN** a source is held in every attempt and `run` is started each day for two weeks
- **THEN** it is fetched on days 0, 1, 3 and 7 and not on the days between

#### Scenario: Asked twice in a day
- **WHEN** a source fails and `run` is started again an hour later
- **THEN** no request is made for it, and `status` says when it is tried next

#### Scenario: Mended in the meantime
- **WHEN** a source is held or failed for a wrong shape, and its entry or its connector is corrected
- **THEN** the next run asks for it, whatever is left of its wait

### Requirement: A wait that a host asks for is kept
When a host answers with a time after which it may be asked again, no request SHALL be sent to it before then, by any source of the run. A time longer than `backoff.retry_after_cap_s` SHALL end the attempt, and later commands SHALL leave the host alone until it has passed.

#### Scenario: An hour
- **WHEN** a host answers 429 and names an hour
- **THEN** the attempt ends as `transient` with no retry, a run 30 minutes later sends the host nothing, and one two hours later asks it

#### Scenario: Half a minute
- **WHEN** a host answers 429 and names 30 seconds
- **THEN** the request is sent again after them, and no other request goes to the host meanwhile

### Requirement: Only a page that may be too large is halved
A failing page SHALL be asked for at half the size after a timeout, a body that was cut short, a server error or an answer that does not parse. It SHALL NOT be after a 429, nor when no connection to the host could be made.

#### Scenario: Too many requests
- **WHEN** every try of a page is answered 429
- **THEN** the fetch fails, and the page was asked for at one size only

#### Scenario: A page that takes too long
- **WHEN** a page of 2,000 rows times out and one of 1,000 is answered
- **THEN** the source is fetched

### Requirement: A stored file that cannot be read costs its own source
A stored table that cannot be read SHALL be made again from the stored bodies, with no request. Where that cannot be done the source SHALL fail by name, nothing of it that is public SHALL be removed or changed, and the run SHALL go on with every other source to its end.

#### Scenario: A spoiled table
- **WHEN** the stored table of one of two sources is cut short, and `run` is started
- **THEN** its table is made again, no request is made for it, and both sources are published

#### Scenario: A spoiled snapshot
- **WHEN** a snapshot of one of two sources cannot be read
- **THEN** the other is published, the first's files and card in the source dataset and that dataset's README stay as they were, and `status` names the first

#### Scenario: The stored sites are spoiled
- **WHEN** the stored table of sites cannot be read
- **THEN** no site is given a new id, the public shared tables stay, and `status` says that a person is needed

### Requirement: A source whose entry cannot be read is held
When the catalogue entry of a stored source cannot be read, nothing of the source SHALL be published or removed, and `status` SHALL name it.

#### Scenario: An unrelated mistake under a hold
- **WHEN** a source is held for a missing column and its entry then gets a misspelt key
- **THEN** its new tables are not published

### Requirement: A country file that cannot be read costs its own country
When a file of catalogue entries is not valid YAML, its sources SHALL be neither asked nor changed, in public or in the store, and the shared tables SHALL stay as they are. Every other source SHALL be fetched and published. `run` and `status` SHALL name the file once and exit 1.

#### Scenario: One of two countries
- **WHEN** one of two country files has a broken line
- **THEN** the sources of the other are fetched and published, and no public file loses a source of the first

### Requirement: A refused credential stops publishing alone
When the Hub refuses the credential, at the first request or a later one, the run SHALL still fetch, store and decode all that is due and SHALL send nothing more. No source SHALL be said to have failed for it. `status` SHALL say at once that a person is needed, and the run SHALL exit 2.

#### Scenario: An expired token
- **WHEN** the Hub answers 401 to the first request of a run with three sources due
- **THEN** all three are fetched and decoded, and the next run with a good token publishes them with no request to a publisher

### Requirement: An upload that fails is the Hub's fault until shown otherwise
A file that could not be uploaded, for whatever answer or none, SHALL be treated as the Hub not being reached.

#### Scenario: The storage behind the Hub is down
- **WHEN** the Hub answers and every upload of a file fails
- **THEN** the sources wait, none is said to fail, and the next run sends them

### Requirement: Every run ends
A source whose turns end at the time cap SHALL have at most four turns in a run, and SHALL go on in the next one. A source of tables that has given no whole fetch in a week of such turns SHALL be listed by `status` as needing a person.

#### Scenario: A marker that changes while it is read
- **WHEN** a source takes longer than its time cap and its change marker is new at every turn
- **THEN** the run ends after four turns of it, with every other source done

### Requirement: No fetch starts without room for it
A run SHALL start a fetch only while the disks of the store and of the work folder have free what the fetches side by side may hold. When they have not, the fetches under way SHALL end in order, no other SHALL start, and the run SHALL say so and exit 2.

#### Scenario: The disk fills up half-way
- **WHEN** the disk falls below that amount after the first of three sources
- **THEN** the first is stored and recorded, no request is made for the others, and they are still due

### Requirement: A run that could not work says so
A fault that is no source's SHALL end a run with its summary, the kind of error and the place in our code, but not the error's text, and with exit code 2. `status` SHALL say it until a run has gone well. A run that finds another one working SHALL say since when that one works, change nothing and exit 1.

#### Scenario: A fault of ours
- **WHEN** an error that no source caused is raised in the middle of a run
- **THEN** the counts by state are printed, and `status` afterwards says when the run stopped and where

#### Scenario: Another run is working
- **WHEN** `run` is started while another has held the store for two days
- **THEN** it names the time since when, asks for nothing, and exits 1

### Requirement: The engine sends no usage data
No command SHALL let the engine send usage data, whether or not the environment says so and whichever module is loaded first.

#### Scenario: Nothing set in the environment
- **WHEN** a command is started without the engine's own setting in the environment
- **THEN** the setting is in force before the engine is loaded
