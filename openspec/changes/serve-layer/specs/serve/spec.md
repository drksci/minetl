# Spec Delta

## ADDED Requirements

### Requirement: The files are the truth
The serve layer SHALL answer only from files of a published commit of the repository, and SHALL hold no fact that is not in them. Every file it reads SHALL be readable by anyone without the service.

#### Scenario: The service is lost
- **WHEN** the service and its caches are deleted and deployed again
- **THEN** every answer is the same as before, and nothing was lost

#### Scenario: A reader without the service
- **WHEN** a reader fetches a shard from the repository directly
- **THEN** it is plain JSON, one thing a line, in the shape the published schema describes

### Requirement: A thing is found without a scan
The run SHALL write, in the same commit as the unified tables, shard files chosen by a hash of a thing's id and part files listed with their boxes, so that one thing or the things in a box are found by reading whole files of bounded size. The service MUST NOT read Parquet.

#### Scenario: One thing by id
- **WHEN** a caller asks for a thing by its id
- **THEN** the service reads one shard and answers with that thing

#### Scenario: A record that is part of a site
- **WHEN** a caller asks for the id of a record that is a member of a site
- **THEN** the answer leads to the site, from the `member` table, and no list of aliases exists

#### Scenario: The things in a box
- **WHEN** a caller asks for a kind within a box
- **THEN** the service reads only parts whose boxes meet it, at most four for one page, and gives a link to the next page

#### Scenario: Nothing changed
- **WHEN** a run finds the unified tables unchanged
- **THEN** it writes no shard and uploads none

### Requirement: Two faces from one vocabulary
The service SHALL offer a REST face in the shape of OGC API Features Part 1 Core, described by OpenAPI, and a GraphQL schema with named operations. The JSON Schema, the GraphQL schema and the OpenAPI document SHALL be generated from the unify layer's vocabulary and published in every commit; none SHALL be written by hand.

#### Scenario: A property is added
- **WHEN** a property is added to the vocabulary
- **THEN** it is in the answers and in all three schemas after the next run, with no file of the service edited and no deploy

#### Scenario: A named operation
- **WHEN** a caller sends the name of a listed operation with `GET`
- **THEN** it is answered, and the answer is cached like any other

#### Scenario: An operation that is not listed
- **WHEN** a caller sends a GraphQL query that is not on the list
- **THEN** it is refused

#### Scenario: A thing with no position
- **WHEN** a thing has no position
- **THEN** it is served by the same face, with no geometry

### Requirement: The caller says what it accepts
A caller SHALL be able to name the origins it accepts and the least confidence. For each property the answer SHALL be the first of the published values, in the unify layer's order, that the caller accepts. The service MUST NOT reorder, merge or compute values.

#### Scenario: The default
- **WHEN** a caller names no filter
- **THEN** each property has the value the unify layer shows, with its origin, source and confidence

#### Scenario: A value the filter leaves out
- **WHEN** the only values of a property are of an origin the caller does not accept
- **THEN** the property has no value and says `excluded` with that origin, and does not say `missing`

#### Scenario: What there is
- **WHEN** a caller asks for a kind's coverage
- **THEN** it gets, for each property, the count of values of each origin and of each missing reason, and no thing was read

### Requirement: A value says how it was made
A shown value SHALL say how it was made, by whom, with what, from what and when, beside its origin and confidence. `how` SHALL be one of `column`, `correction`, `formula`, `reading` and `model`. All of it SHALL come from the value's statement.

#### Scenario: A value that a polyfill read in a letter
- **WHEN** a caller reads a value that a rule took from a scanned page
- **THEN** it gets `reading`, the rule's name, the file, the page and the words, and the confidence

#### Scenario: A value that a model gave
- **WHEN** a caller reads a value whose origin is `inferred`
- **THEN** `by` names the rule, and `with` the model and the version of its prompt

### Requirement: A missing value says why
A property with no value SHALL carry the unify layer's missing reason, unchanged.

#### Scenario: Nobody asked
- **WHEN** a property of a thing was never looked for
- **THEN** the answer says `not_asked`

### Requirement: A query without a budget answers at once and does no work
A query whose budget is 0, and any address read with `GET`, SHALL be answered from what is published, with the reason for every missing value, and SHALL NOT fetch from a publisher, start a fill or wait for one. The only thing it MAY write, besides the cache, is a claim.

#### Scenario: A crawler
- **WHEN** every address of the service is read
- **THEN** no publisher is asked for anything, no fill starts, and each answer is given at once

#### Scenario: The list of claims is lost or fails
- **WHEN** a claim cannot be written
- **THEN** the answer is the same, and a later read makes the claim

### Requirement: Running the query is the request
A query SHALL be able to give a budget, and SHALL need no other call to have its gaps filled. Without a directive the answer SHALL be given when the work is done. With `@defer` or `@stream` the known values SHALL come first, and each fill in the same answer when it is done. The lightest polyfill that fits SHALL be used for each gap. Work that has started SHALL be finished and kept when the caller leaves. Where the work cannot be done while the answer is open, the cell SHALL say `pending`.

#### Scenario: Sync
- **WHEN** a query with enough budget asks for a missing value and has no directive
- **THEN** one answer is given, with the value and how it was made

#### Scenario: Async
- **WHEN** the same query defers the missing field
- **THEN** the known fields are sent first, and the value follows in the same answer

#### Scenario: Rows read out of documents
- **WHEN** a query streams a list that a model reads out of four pages, one of which has nothing
- **THEN** each row is sent when its page is read, and the empty page is recorded and not read again

#### Scenario: The budget is too small
- **WHEN** no polyfill of a gap fits what is left of the budget
- **THEN** the gap stays, says so, and keeps its proposals

#### Scenario: Watching the work
- **WHEN** a query streams `steps`
- **THEN** it is sent what was fetched, read, asked and checked, in the order it was done

### Requirement: A caller can learn the budget before asking
A gap SHALL list the polyfills that could fill it, lowest budget first, each with how, by whom, with what, from what, and its budget. A query that asks for cells without values SHALL get this plan and start nothing. A budget SHALL be one whole number, worked out by the producer of the value before it starts, and the same inputs SHALL give the same number. What it is worked out from SHALL NOT be part of the answer. The plan SHALL be in the answer's data, and not in headers of our own.

#### Scenario: What could fill a gap
- **WHEN** a thing with one missing property that two rules cover is asked for
- **THEN** the gap lists both, the lighter first, and nothing starts

#### Scenario: A budget for each record
- **WHEN** an operation asks for two properties of three sites, and one site lacks one of them and a rule could fill it
- **THEN** that site's budget is the rule's, the others' are 0, the page's is the sum, and a missing property that was not asked for adds nothing

#### Scenario: The same question twice
- **WHEN** the same plan is asked for twice of one published version
- **THEN** the budgets are the same numbers

### Requirement: Work with a budget needs a grant
A fill with a budget above 0 SHALL start only for a claim that came with a grant: a token signed by the owner that names the application, the rules it may use, the most it may use in all, and when it ends. The service SHALL be able to check a grant and not to issue one. A run SHALL stop at the smaller of what is left of the grant's budget and the rule's, SHALL keep to the limits of the source, and SHALL record what each grant has used.

#### Scenario: A grant runs out
- **WHEN** the next fill would pass the grant's budget
- **THEN** the fill is not made, the cell stays missing, and the run's report names the grant

#### Scenario: A grant for another rule
- **WHEN** a grant is used to ask for work of a rule it does not name
- **THEN** the service refuses it and lists nothing

#### Scenario: A false or expired grant
- **WHEN** the signature is wrong or the end has passed
- **THEN** the service refuses it, and an ordinary read still answers

### Requirement: A read may claim a fill, where a rule allows it
A read of one thing SHALL leave a claim for a missing cell only if the run marked that cell as covered by a rule whose mode is `request`. A claim SHALL be keyed by the thing and the property, so that repeated requests for one cell are one claim. Only a rule, with a limit, at a run, SHALL act on a claim. A claim without a valid grant MUST NOT start a fill with a budget above 0.

#### Scenario: A missing value a rule covers
- **WHEN** a thing is read whose cell is `not_asked` and carries a rule
- **THEN** the answer says `not_asked` at once, one claim exists for the cell, and the next run fills it inside the rule's limit

#### Scenario: A thousand readers
- **WHEN** the same missing cell is read a thousand times
- **THEN** there is one claim

#### Scenario: A cell no rule covers
- **WHEN** a thing is read whose missing cell carries no rule
- **THEN** no claim is made

#### Scenario: An anonymous reader and a paid fill
- **WHEN** the only claims for a cell are anonymous and the rule that covers it spends money
- **THEN** the run does not fill it, and says so

#### Scenario: A consumer claims many
- **WHEN** a consumer with a grant sends a list of cells
- **THEN** each is answered as listed, already listed, not needed or covered by no rule, and without a grant none is listed

#### Scenario: A page of many things
- **WHEN** a page of things is read
- **THEN** no claim is made

### Requirement: Every answer names its commit and its publishers
Every answer SHALL name the commit it was read at, and SHALL credit each source whose value is in it with its publisher and its licence as stated, or `not stated`. A caller SHALL be able to pin a commit.

#### Scenario: A pinned commit
- **WHEN** a caller names a commit
- **THEN** every value of the answer is of that commit

#### Scenario: A licence that is not stated
- **WHEN** a value comes from a source with no stated licence
- **THEN** the answer says `not stated` and names no licence

### Requirement: Nothing about access
Every answer SHALL carry one fixed notice that the data is not for navigation or safety and says nothing about whether a site may be entered. The service MUST NOT offer a field, parameter, sort or filter about access or safety.

#### Scenario: Any answer
- **WHEN** any answer about a thing is read
- **THEN** it carries the notice, and no word of ours says a site is open, safe or accessible

### Requirement: Cached by commit, with no store
The service SHALL cache by commit and address, SHALL learn of a new commit within a stated time without being told, and SHALL keep no database, pointer store or webhook. No answer SHALL stay in a cache of ours for more than a day after its source is withdrawn.

#### Scenario: A new commit
- **WHEN** a run publishes a commit
- **THEN** answers are of that commit within ten minutes, and no answer mixes two commits

#### Scenario: A thing that did not change
- **WHEN** a caller sends the ETag of a thing that is the same in a later commit
- **THEN** the answer is `304`

#### Scenario: The repository does not answer
- **WHEN** the repository fails and a shard is cached
- **THEN** the cached answer is given; with nothing cached, the answer is `503` with the time to wait

### Requirement: Bounded
A page SHALL hold at most 100 things, a request SHALL read at most 20 files, and a path of the service SHALL stay inside the free plan's limits as measured before it goes live.

#### Scenario: A wide box
- **WHEN** a caller asks for a box that meets many parts
- **THEN** it is answered a page at a time, and no single request reads more than four parts

### Requirement: Portable, and proven by vectors
The service SHALL use only the Fetch API and two seams, the repository and the cache. It SHALL run from a folder with no account. Its behaviour SHALL be stated as contract vectors that any implementation passes with no network.

#### Scenario: A laptop
- **WHEN** the service is started on a folder that holds a built repository
- **THEN** every vector passes

#### Scenario: Another host
- **WHEN** the service is moved to another host
- **THEN** only the two seams are written again, and no address, key or file changes
