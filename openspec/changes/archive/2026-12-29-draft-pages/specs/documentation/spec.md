## MODIFIED Requirements

### Requirement: The website is made from the repository
The documentation website SHALL have a page for every document under `docs/`, for the contributing guide, for each requirement in force and for every document of an open change, made from those files. No such page SHALL be committed a second time. Of the documents, only the README is meant to be read on GitHub.

#### Scenario: A page of the guide changes
- **WHEN** a change to `docs/guide` is merged to `main`
- **THEN** the website shows it without any other step

#### Scenario: A document is added
- **WHEN** a Markdown file is added under `docs/`
- **THEN** it has a page and a place in the menu, or the check fails and says what is missing

#### Scenario: The README leads to a page that is not there
- **WHEN** the README links to an address of the website that has no page
- **THEN** the check fails and names the link

#### Scenario: A link to a file that is not a document
- **WHEN** a page links to a file of the repository that the website does not show
- **THEN** the website's link leads to that file on GitHub

## ADDED Requirements

### Requirement: What is not in force is marked as a draft
A page that describes work proposed, approved but not finished, on hold or planned SHALL carry a draft mark in the menu and a notice at its top that says which of these it is.

#### Scenario: A change is proposed
- **WHEN** a change is added to `openspec/changes` and merged
- **THEN** its proposal, design, tasks and requirements have pages under Drafts, each with the notice

#### Scenario: A change is archived
- **WHEN** a change is archived
- **THEN** its pages are gone from Drafts, and its requirements are under Requirements without the mark
