# Spec Delta

## ADDED Requirements

### Requirement: One vocabulary
The kinds, properties, relations and terms of the unify layer SHALL be one vocabulary: one file, with the applied changes laid over it. Every column name, type, unit, range and enumeration the layer uses SHALL be built from it.

#### Scenario: A property is added
- **WHEN** a property is added to the vocabulary, in the file or by an applied change
- **THEN** its column, its check and its card entry exist after the next build, with no other file edited

#### Scenario: The vocabulary of a commit
- **WHEN** a consumer pins a published commit
- **THEN** that commit holds the vocabulary it was built with, as a file and as tables

### Requirement: The vocabulary is worked out
The vocabulary SHALL be derived from the columns, codes and descriptions of every stored source and from the named standards, before any mapping; the lists that exist today SHALL be one input. Every property and term SHALL state the evidence it rests on, and every match to a standard SHALL be one of `exact`, `close`, `broad` and `none` with the standard's definition quoted. The measures of the vocabulary's quality SHALL be published with every build.

#### Scenario: Without a model
- **WHEN** the vocabulary is built with no model and no network
- **THEN** it is built from the recorded answers, a column with no answer is listed as not understood, and nothing is asked

#### Scenario: A match to a standard
- **WHEN** an answer quotes a definition that is not in the standard's own text
- **THEN** the answer is refused

#### Scenario: Two columns that mean one thing
- **WHEN** two publishers state the same property under different names
- **THEN** both columns are mapped to one property, and the property counts both as its evidence

#### Scenario: One column that means two things
- **WHEN** a golden fact says two uses of a column are different things
- **THEN** a build in which they share a property fails that measure

#### Scenario: A tenth left out
- **WHEN** the vocabulary is derived with a tenth of the sources left out
- **THEN** the share of columns that land in the same group, and the share of the left-out columns that find a property, are published

### Requirement: A model proposes the vocabulary and the mappings
The kinds, properties, terms, groups of columns, matches to standards, table facts, column and code mappings, merges, splits and restructurings SHALL be proposed by an AI model, asked typed questions of a closed set. Each question SHALL have a version, its evidence and a schema for its answer; each answer SHALL cite its evidence, state its confidence, and be able to say that it does not understand. Rules SHALL supply the evidence and check the answer, and SHALL NOT be a proposer of meaning.

#### Scenario: An answer breaks its schema or its checks
- **WHEN** an answer lacks a column it was asked about, names a property nobody defined, or cites evidence it was not shown
- **THEN** it is refused with the reason, nothing of it is used, and the question stays open

#### Scenario: A publisher's text that reads like an instruction
- **WHEN** a column's description or value tells the reader to do something
- **THEN** it is shown as data inside the marked block, and the answer is held to the same schema and checks

#### Scenario: A column that names people
- **WHEN** a column holds the names of people
- **THEN** no question shows a value of it

#### Scenario: Two answers name one property
- **WHEN** answers that did not see each other define properties of one kind
- **THEN** one question compares them all before any table is asked about, and each is kept, merged, renamed, split or moved

#### Scenario: What a person wrote of the source is not shown
- **WHEN** a question is asked about a source that has a curated mapping
- **THEN** nothing of the mapping, its crosswalks or its notes is in the question

#### Scenario: What a listed property means
- **WHEN** a question lists a property or a list of terms
- **THEN** the property has a definition, and the list has its first terms and their number

#### Scenario: A column whose meaning another column decides
- **WHEN** what a value means depends on another column of its row
- **THEN** the answer can name that column, and no single property is taken for the column's meaning

#### Scenario: A column that holds several facts
- **WHEN** one cell states more than one property
- **THEN** the answer can name each, and the column is not mapped without a query

#### Scenario: The publisher's date of a record
- **WHEN** a column holds the date on which the publisher made or changed the record
- **THEN** a listed property for it is in the question, and it is not bookkeeping of the server

#### Scenario: Two looks agree
- **WHEN** both looks give a column the same meaning
- **THEN** it still passes its trial before it is used, as any other proposal

#### Scenario: A blind second look
- **WHEN** a question is asked a second time
- **THEN** it shows the same evidence and neither the first answer nor what the first answer added to the vocabulary

#### Scenario: Two looks place a property differently
- **WHEN** one look ends a new property with other properties, or at another listed one, than the other look does, or the first look moves it to a name that it empties in another question
- **THEN** it is counted as disputed, and no column has it until that is settled

#### Scenario: Two looks differ only in the name
- **WHEN** both looks end the same properties together under different new ids
- **THEN** they agree, and the first look's id is used

#### Scenario: Every question is refused
- **WHEN** every question of a run is refused, and none like it was ever answered with that model and effort
- **THEN** the run stops, says why and counts no try; and another model or effort reopens a question that rests

#### Scenario: A last line is cut short
- **WHEN** a killed run leaves half a last line in the record or the ledger
- **THEN** the next run drops it and says so; any other unreadable line stops paid calls

#### Scenario: Two operations end at one id
- **WHEN** a `change` answer keeps, merges, renames, splits or moves two properties to one id, or moves one to a listed id other than by a merge
- **THEN** the answer is refused

#### Scenario: One value on every row
- **WHEN** a column has one value, and it says something of the records
- **THEN** it is that property for the whole table, and is not set aside as `constant`

### Requirement: Repeats are measured before anything is asked
The columns of one source SHALL be compared before any is asked about. A column SHALL be set aside only as `repeated`, when it is filled on the same rows as a column of a table joined to it on a key and equals it there, or as `code_of`, when the publisher declares or names it as the code of a label beside it. The other column SHALL be named, and no question SHALL ask about a column so set aside.

#### Scenario: A repeat
- **WHEN** a column holds, on every row, the value that a column of another table holds for the same key, and is blank where that is blank
- **THEN** it is set aside as `repeated`, naming that column, and only the other is asked about

#### Scenario: One row differs, or joins nothing
- **WHEN** one filled row of a column differs from the other column, or has no row to join, or is blank where the other is filled
- **THEN** the column is asked about, with the count of rows that agree as evidence

#### Scenario: A code beside its label
- **WHEN** a column sorts rows into ten or more classes, and either the publisher declares what its values mean and another column says just that; or the two are one to one and the name of one is the name of the other with a word for code
- **THEN** the label is asked about, and the code is set aside as `code_of`, naming the label

#### Scenario: One to one, and no code
- **WHEN** two columns are one to one, and neither a declaration nor a name says that one is the code of the other
- **THEN** both are asked about, each shown that it goes one to one with the other

#### Scenario: Numbers that count
- **WHEN** a column holds most of the whole numbers between its least and its greatest, a few at the ends aside
- **THEN** no table is joined on it, and it is not set aside as a repeat

#### Scenario: A column that a reader added
- **WHEN** a stored table marks a column as added by its reader
- **THEN** it is not asked about, and no column is set aside for it

#### Scenario: Too few values to tell
- **WHEN** two columns agree on every row and hold only a few different values
- **THEN** neither is set aside

#### Scenario: Another datum
- **WHEN** two columns hold the same position in two reference systems
- **THEN** neither is `repeated`, unless the difference is measured as one constant, documented shift

#### Scenario: The column that joins two tables
- **WHEN** two tables can be joined on a number and on a name
- **THEN** they are joined on one of them, and that column is not set aside

#### Scenario: A repeat stops agreeing
- **WHEN** a new fetch changes one of the two columns
- **THEN** they are compared again, and a column that no longer agrees on every row is asked about

### Requirement: Only a classifying value is a code
A column SHALL be set aside as `code_of` only when it sorts rows into classes: ten to 400 different values with at least two rows to a value on average, in a column that no table is joined on. A key, or a column that is nearly one, SHALL NOT be. A declaration SHALL count only when at least ten codes differ from their labels. A number in a name SHALL be one of its words.

#### Scenario: A code that identifies
- **WHEN** a column named or declared as a code is unique or nearly unique in its table, or tables are joined on it
- **THEN** it is asked about

#### Scenario: A declaration that shows too little
- **WHEN** fewer than ten declared codes differ from their labels, such as two flags that share the list Yes and No
- **THEN** neither is set aside by the declaration

### Requirement: Who answers is a setting
The provider, the model, effort and limits for each kind of question, and the spending caps SHALL be read from one file. The same question SHALL be answerable by a working session through files or by the provider's API, and SHALL be recorded in one form whoever answered. A paid call SHALL be recorded at the most it can cost before it is sent, in one ledger for every store of the machine, and SHALL NOT be sent beyond a cap.

#### Scenario: No key
- **WHEN** the provider is an API and the variable that holds its key is not set
- **THEN** the command says so, sends nothing and spends nothing

#### Scenario: No cap left
- **WHEN** the next call could pass the cap of the month or the cap over all time
- **THEN** it is not sent, and the command says how many questions are left

#### Scenario: Another store
- **WHEN** a paid run asks from a new store, or from one whose record was removed
- **THEN** what every store of the machine spent before counts against the caps

#### Scenario: The ledger is missing
- **WHEN** a store holds paid calls and the ledger is missing or holds less than they cost
- **THEN** no paid call is sent, and the command says why

#### Scenario: A reply breaks off
- **WHEN** a paid reply began and did not end
- **THEN** it is counted at the most it can cost, and as a try; and so is any failure but a 4xx or an overloaded provider, which cost nothing

#### Scenario: One question is refused
- **WHEN** the provider refuses one question as invalid
- **THEN** that is a try of it and the next is asked; and a refusal that every question would meet, such as a spend limit, stops the run

#### Scenario: A batch is gone
- **WHEN** a batch that was sent no longer exists, or gives no results
- **THEN** its calls end at the most they can cost, and the run goes on

#### Scenario: An answer that cannot be read
- **WHEN** anything goes wrong while one answer is read or checked, whatever it is
- **THEN** it is refused with the reason, and the other answers are taken

#### Scenario: The provider is changed
- **WHEN** the settings name another provider or another model
- **THEN** no question that has an answer is asked again

#### Scenario: The model declines or is cut short
- **WHEN** a reply ends by refusal or at its token limit
- **THEN** nothing of it is used, its cost is recorded, and the question stays open until its tries are used

### Requirement: Every column has a mapping row
A table's mapping SHALL be one or more blocks, each an optional query, the record its rows are about, and rows for columns. For every column of every stored table of a mapped source there SHALL be a mapping row that gives it a meaning, sets it aside with a reason, or says that it is not understood; or the column SHALL be read by a block's query. A mapping row SHALL state only facts of a closed list, and SHALL hold no expression.

#### Scenario: A column nobody mapped
- **WHEN** a table gains a column and no row names it
- **THEN** a row says it is not understood, or that it repeats a column it was measured against, the coverage of the source counts it, and no value of it is published as a statement

#### Scenario: A table that needs two blocks
- **WHEN** a table has plain columns and one column that holds a list
- **THEN** one block maps the plain columns, a second maps the result of a query over the list, and no column's value is stated twice

#### Scenario: A record of another kind
- **WHEN** a table of sites also gives the author and year of a report
- **THEN** a block whose record is the document states them of the document

#### Scenario: An unknown key
- **WHEN** a mapping file has a key the loader does not read
- **THEN** loading fails and names the file and the key

### Requirement: A statement leads back
Every statement SHALL name its record, its property, the mapping row or question that made it, its origin, its confidence, and the publisher's own text or the file, page and place it was read from.

#### Scenario: From a shown value to the source
- **WHEN** a reader takes a value of a site's row
- **THEN** `cell` names one statement, and that statement names the source table, key and column, or the file and page

#### Scenario: A unit is converted
- **WHEN** a column in feet is mapped to a property in metres
- **THEN** the statement holds the value in metres and the publisher's number as it was served

### Requirement: Proposals are tried before they are used
A change of the vocabulary or of a mapping that a rule or a model proposes SHALL be applied only when the tables it touches, built to one side, pass the bounds stated for its operation, no golden measure falls and every golden fact holds. The operations SHALL be `map`, `add`, `rename`, `merge`, `split`, `restructure`, `choose` and `undo`. A change SHALL NOT be applied by itself when it gives a term marked as a judgement, touches what is pinned, or spends beyond a rule's limit.

#### Scenario: A proposal that would change a shown value
- **WHEN** a proposed row would change shown values beyond the stated bound
- **THEN** it is not used, and the column is listed as not understood with the reason

#### Scenario: A merge
- **WHEN** two properties are proposed as one and a record states different values for the two
- **THEN** the merge is not applied, and its row waits with the count

#### Scenario: A pin
- **WHEN** a proposal would change a property marked pinned
- **THEN** nothing changes, and the proposal is recorded as blocked by the pin

#### Scenario: A new source
- **WHEN** a source with no mapping is stored
- **THEN** the next run proposes and tries what kind of thing its rows are, its key and its columns, with no file written by a person

#### Scenario: A later check fails
- **WHEN** an applied change no longer passes its trial on a later build
- **THEN** a row undoes it with the reason, and the next build is made without it

#### Scenario: Built on an undone change
- **WHEN** a change is undone and later changes name what it takes away
- **THEN** they are tried again on the new baseline in the same run, and those that fail wait

#### Scenario: A property only one publisher states
- **WHEN** a new property lowers the share of properties matched to a standard
- **THEN** it is still applied, and the fall is published

#### Scenario: A rebuild with no model
- **WHEN** the layer is rebuilt with no network
- **THEN** every row accepted before is used again from its recorded answer, and nothing is asked

#### Scenario: A judgement term
- **WHEN** a model proposes a term marked as a judgement of access or safety
- **THEN** the row is refused

#### Scenario: A correction
- **WHEN** an erratum names a column whose row was proposed
- **THEN** the erratum's meaning is used on the next run, with no release

### Requirement: What was accepted is kept
An applied change SHALL be stored and read by every later build as an input. A recorded answer SHALL be keyed by the question's kind, version and look and by the publisher's facts of the columns it covers, and by neither the rows shown, the vocabulary nor the model.

#### Scenario: A rebuild from nothing
- **WHEN** the layer is rebuilt from the stored tables, the file and the applied changes, with the engine's state lost
- **THEN** the same tables result, and no change is decided again

#### Scenario: A term is added
- **WHEN** a term or a property is added
- **THEN** no column that has a meaning is asked about again

#### Scenario: A column changes
- **WHEN** the publisher changes a column's description, type, unit or codes
- **THEN** its row is tried again, whoever wrote it

### Requirement: Every change says why
Every change of the vocabulary or of a mapping SHALL be a published row with its operation, what it was before and after, a reason, the evidence, the figures of its trial, who or what made it, and the change it reverses if any. The changelog and the digest SHALL be made from these rows. No old name SHALL be kept in any table.

#### Scenario: Two versions
- **WHEN** a reader compares two published commits
- **THEN** the rows between them say what changed, why, on what evidence and with what effect on the data

#### Scenario: A rename
- **WHEN** a property is renamed
- **THEN** the next build has the new name everywhere and the old name nowhere but in the change's row

### Requirement: One record a thing, by stated rules
Records SHALL be joined into things by declared rules applied in a total order; every pair considered SHALL be kept with its method, confidence, evidence and whether it was used.

#### Scenario: The order of work
- **WHEN** the same pairs are joined in two different orders
- **THEN** the members of every thing are the same

#### Scenario: Two records of one publisher
- **WHEN** place and name would join two records of one key space
- **THEN** they are not joined, and the pair is kept with the reason

#### Scenario: A compiling list numbers parts apart
- **WHEN** two records of a compiling source each match one register's site
- **THEN** both join it

#### Scenario: A correction joins them
- **WHEN** an erratum says two records of one key space are the same
- **THEN** they are joined

#### Scenario: A source is added
- **WHEN** a source is added to a built layer
- **THEN** no id that existed changes, unless a record of the new source is stated to be the same as records of two sites; a thing known only by a row's hash has no lasting id

#### Scenario: An id after a merge
- **WHEN** two sites become one
- **THEN** `member` leads from every record of both to the one site, and no table of old ids exists

### Requirement: One order chooses
The value shown for a property SHALL be chosen from all statements by one order generated from the vocabulary; statements not chosen SHALL be kept.

#### Scenario: Two depths
- **WHEN** two sources state different depths for a site and the property takes the largest
- **THEN** the larger is shown, and `cell` counts two statements and two values

#### Scenario: Two rows of one record
- **WHEN** two rows of a source table state two values of one property for one record
- **THEN** there are two statements with different ids

#### Scenario: A model read the column
- **WHEN** a publisher's value is mapped by a row that a model proposed
- **THEN** its origin is `source`, its mapping origin is `inferred`, and it is ordered after a value under a person's row

#### Scenario: A gap
- **WHEN** a property has no statement
- **THEN** its `_missing` column holds one reason of the enumeration

### Requirement: Documents are in the same tables
A document SHALL be a thing mapped from its publisher's record; a file SHALL be named by its SHA-256; what is read from a file SHALL be a statement or a link with the file, page and place.

#### Scenario: One file in two reports
- **WHEN** two documents hold the same bytes
- **THEN** the file's pieces exist once

#### Scenario: A depth read from a page
- **WHEN** a depth is read from page 12 of a report about a site that a register also describes
- **THEN** both are statements of the site, and the order chooses between them

### Requirement: A read may ask, and only a rule fills
A read SHALL be answered at once from what is published. Where a rule of mode `request` covers the missing cell, the read MAY leave a request for it; the fill SHALL be done by a run, within that rule's limit. Work SHALL be the difference between what the rules want and what is published, worked out on every run.

#### Scenario: Many readers of one gap
- **WHEN** a thousand reads ask for the same missing cell
- **THEN** there is one request, and one piece of work

#### Scenario: No rule covers the cell
- **WHEN** a read finds a gap that no rule of mode `request` covers
- **THEN** it gets the reason for the gap, and no request is left

#### Scenario: A reader without an account
- **WHEN** a request comes from a reader who is not known
- **THEN** no paid producer is started for it

#### Scenario: A killed run
- **WHEN** a run is killed while filling
- **THEN** the next run does what is left, and nothing is done twice for the same inputs

#### Scenario: A limit
- **WHEN** a rule's limit is reached
- **THEN** the remaining cells stay `pending`, and the run row says how many

### Requirement: A run publishes whole or not at all
A run of the layer SHALL publish its changed files so that a reader sees all of them or none, in one commit where they fit, and work whose inputs have not changed SHALL not be done again.

#### Scenario: Nothing changed
- **WHEN** the layer is run twice on the same stored tables and catalogue
- **THEN** the second run maps no table, chooses no area and makes no commit

#### Scenario: One table fails
- **WHEN** one table's mapping fails
- **THEN** its last statements stay, the other tables are published, and the run row names the table

### Requirement: No judgement of access or safety
Nothing the layer writes in its own words SHALL say or imply that a mine is open, safe or accessible.

#### Scenario: A status on a card
- **WHEN** a card shows a status
- **THEN** it is the vocabulary's term for the publisher's word, and no sentence about access is generated

### Requirement: A reference that finds nothing is kept
A relation whose value names no published record SHALL be kept as a link with an empty target and the reason, and SHALL be counted.

#### Scenario: A record that is gone
- **WHEN** a link names a record that no source holds
- **THEN** the link is published with no target, says why, and `check` counts it

### Requirement: A binding licence stays in its own files
Rows of a source whose licence binds what is made from them SHALL be written only to files stamped with that licence, and SHALL take no part in the choice that fills an area's files.

#### Scenario: An OpenStreetMap source
- **WHEN** a build has a source under ODbL
- **THEN** its statements and links are in files of their own, and no row of `cell` or of a kind's table names one
