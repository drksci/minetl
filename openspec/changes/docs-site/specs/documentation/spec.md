## ADDED Requirements

### Requirement: The website is made from the repository
The documentation website SHALL have a page for every document under `docs/`, for the contributing guide and for each requirement in force, made from those files. No such page SHALL be committed a second time. Of the documents, only the README is meant to be read on GitHub.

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

### Requirement: Broken documentation is not published
A pull request that touches the documentation SHALL be checked, and the website SHALL be published only when the generated parts agree with the code, every link between pages leads somewhere, and every drawing draws.

#### Scenario: A drawing has a mistake
- **WHEN** a label or an arrow in the text of a drawing is not in what is drawn
- **THEN** the check fails, and names the section and what is missing

#### Scenario: A page is too wide for a phone
- **WHEN** a page is wider than a screen of 390 pixels
- **THEN** the check fails and names the page

### Requirement: Drawings follow the page
Every drawing and figure of the documentation SHALL be drawn from text or as vector graphics, in the colours of the reader's light or dark theme. Only a screenshot may be a raster image.

#### Scenario: A figure is added as a PNG
- **WHEN** a page shows a raster image that is not marked as a screenshot
- **THEN** the check fails and names the page

### Requirement: A source can be looked up
The website SHALL list every catalogued source, and let a reader narrow the list by words, country, connector and whether it is read.

#### Scenario: A source that is not read
- **WHEN** a reader looks for a source that is not read
- **THEN** it is in the list, with the reason

### Requirement: The roadmap follows the work
The roadmap SHALL show how far each open change is from its tasks in OpenSpec, and no other list of work SHALL be kept.

#### Scenario: A task is ticked
- **WHEN** a task of an open change is ticked and merged
- **THEN** the roadmap shows the new count

### Requirement: Every mechanism of what is built is explained
The guide SHALL explain each mechanism of the source layer that is built: how an entry finds its connector, each way a source is loaded, how a change is noticed, how a stopped fetch goes on, every check and hold, how data is published, and the policies all of it works under. What is planned and not built SHALL be called so.

#### Scenario: An error class or a storage mode is added
- **WHEN** an error class, a storage mode or the status of a unit is added to `contracts` and the guide does not explain it
- **THEN** a test fails and names it

### Requirement: Settings, limits and commands are written from the code
The guide SHALL list every setting of a catalogue entry that changes what is done with it, every limit a run keeps to and every command with its options, written from the models, constants and program that hold them.

#### Scenario: A limit is changed
- **WHEN** a constant that the guide lists is changed and the page is not written again
- **THEN** a test fails and says which command writes it

#### Scenario: A setting is added
- **WHEN** a field is added to the entry's model and the guide has no words for it
- **THEN** a test fails and names the field
