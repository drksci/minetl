# documentation Specification

## Purpose

How minetl explains itself: a guide with a page and a drawing for each part, whose reference pages are written from the
code and the catalogue.

## Requirements

### Requirement: Each part of the source layer has a page
The repository SHALL hold a guide with a page, with at least one drawing, for the source layer, the connectors, a run, the data model, adding a source and corrections, and a page that lists the sources. The front page SHALL lead to it.

#### Scenario: A reader looks for a state
- **WHEN** `status` can give a source a state
- **THEN** the page on a run says what that state means and what moves the source on

#### Scenario: A page has moved
- **WHEN** a page of the guide links to a file or heading of the repository that is not there
- **THEN** a test fails and names the link

### Requirement: What the code knows is not written by hand
The reference of the connectors, and the reasons for which a source is not read, SHALL be written by a command from the code, and a test SHALL fail when a page differs from what the command would write.

#### Scenario: An option is added to a connector
- **WHEN** a connector gains an option and the guide is not written again
- **THEN** the test fails and names the command to run

#### Scenario: A source that is not read
- **WHEN** a reader wants to know why a catalogue entry is not read
- **THEN** the guide says what the entry's reason means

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

### Requirement: How to write a connector is shown by one that works
The guide SHALL have a page with a whole connector of each shape, every member of the classes a connector is built on, and how it is tested. The connectors it shows SHALL be run by the contract suite that every connector passes, and the page SHALL be written from their files.

#### Scenario: The base class gains a member
- **WHEN** a member is added to the class connectors are built on and has no words for the guide
- **THEN** a test fails and names the class

#### Scenario: An example stops working
- **WHEN** a change to the framework breaks an example connector
- **THEN** the contract suite fails on that example

### Requirement: Every example of a setting is one the program accepts
Each connector's part of the guide SHALL show a catalogue entry that uses it, where there is one. A test SHALL load every YAML example of the guide as the program loads its own files.

#### Scenario: An option is renamed
- **WHEN** an option that an example uses is renamed
- **THEN** the test fails and names the page

### Requirement: Names in the guide are single words
Each page and each heading of the guide SHALL be one word. A name taken from the code, such as a command or a connector, is kept as it is.

#### Scenario: A heading is a phrase
- **WHEN** a page of the guide has a heading of more than one word that is not a name from the code
- **THEN** a test fails and names it

### Requirement: The guide shows how to use the command line
The guide SHALL have a page on the command line that covers installing it, a first use, the task each command is for, the environment and the exit codes. A page on something that can be run SHALL show the commands for it.

#### Scenario: A reader has a task
- **WHEN** a reader wants to release a hold
- **THEN** the command line page names the command and links to the page on holds

### Requirement: The documentation begins with the two layers
The start page, the README and Concepts SHALL say, before any other part of the design, what the source layer and the unify layer are, how they differ, and which of them is built.

#### Scenario: A first visit
- **WHEN** a reader opens the start page
- **THEN** they see what each layer holds, and one record shown in both, before any link to a detailed page

### Requirement: The guide says what decides loading
The guide SHALL have one page on what decides which data is taken from publishers, when, how much and in what order, and one on what decides which records get a missing value filled. Each SHALL say what is built.

#### Scenario: A part that is only designed
- **WHEN** a reader looks for how to fill a value for some sites only
- **THEN** the page says how a rule will express it, and that it is not built

### Requirement: The guide explains loading by example
The guide SHALL explain sync, backfill, listing, on demand and gap filling, the first two and the last by worked examples with drawings. It SHALL follow a request for a missing value from an application to the run that fills it, and say what stops the same work being done twice, what a change makes again, and how the cost of a run is known beforehand. Of each part it SHALL say whether it is built.

#### Scenario: A reader asks what happens when a value is missing
- **WHEN** a reader looks for what an application gets for a value that nobody has loaded
- **THEN** the page shows that it gets the reason for the gap at once, when a read leaves a request, and which rule or run would fill it

#### Scenario: A part that is only designed
- **WHEN** an example uses a part that is not built
- **THEN** the example is marked as designed

### Requirement: The website is the guide
The documentation website SHALL be made from the guide in `docs/guide` and the contributing guide, and SHALL show no working paper of the repository. No such page SHALL be committed a second time. Of the documents, only the README is meant to be read on GitHub.

#### Scenario: A page of the guide changes
- **WHEN** a change to `docs/guide` is merged to `main`
- **THEN** the website shows it without any other step

#### Scenario: A page is added to the guide
- **WHEN** a Markdown file is added to `docs/guide` and the menu does not have it
- **THEN** the check fails and names the file

#### Scenario: The README leads to a page that is not there
- **WHEN** the README links to an address of the website that has no page
- **THEN** the check fails and names the link

#### Scenario: A link to a file that is not a document
- **WHEN** a page links to a file of the repository that the website does not show
- **THEN** the website's link leads to that file on GitHub

### Requirement: The roadmap says what works
The roadmap SHALL say, for a reader outside the project, what works, what is being built and what comes next, and SHALL link to the pages of the parts it names.

#### Scenario: A part is finished
- **WHEN** a part that was being built is merged and works
- **THEN** the same pull request moves it on the roadmap and takes the draft mark from its page

### Requirement: Planned work is a draft in its place
What is planned and not built SHALL be described in the guide, on a page marked as a draft or in a section marked as a draft on the page it belongs to. The guide SHALL NOT send a reader to a plan or a design file of the repository for it.

#### Scenario: A reader opens a planned part
- **WHEN** a reader opens the page of a part that is not built
- **THEN** the menu and the top of the page say that it is a draft

### Requirement: What has a shape is shown first
A part of the guide that explains a mapping, a match, a choice, a flow or a change over time SHALL lead with a figure that works one example through. A colour SHALL mean the same thing in every figure.

#### Scenario: A page names a figure that does not exist
- **WHEN** a page asks for a figure that is not defined
- **THEN** the build fails and names it

### Requirement: The guide is written for readers outside
The guide SHALL hold no internal notes: no numbers of decisions, names of sprints, or history of what was replaced. Its examples SHALL be ones a person who works with maps, data or AI understands without knowing mining, and a made-up example SHALL be called so.

#### Scenario: A mining word is needed
- **WHEN** a page first uses a word that only mining uses
- **THEN** it says what the word means

### Requirement: A design has one living copy
What is built SHALL be explained in the guide, and the design of what is not built SHALL be in an open OpenSpec change. The repository SHALL NOT keep a second plan or glossary beside them.

#### Scenario: A part of a design is built
- **WHEN** a change that holds a design is finished and archived
- **THEN** the guide explains the part, and no other document in use describes it

### Requirement: A topic has one page
The guide SHALL be grouped by the path the data takes, and each topic SHALL be explained on one page only; any other page that needs it SHALL link there.

#### Scenario: A reader looks for what happens on a failure
- **WHEN** a reader looks for the classes of failure, holds or how to diagnose a source
- **THEN** all of it is on the page about runs

### Requirement: The guide holds no copy of the current data
The guide SHALL explain how the model, the sources and the tables work, and SHALL lead to the live page for what is in them today.

#### Scenario: A property is added to the ontology
- **WHEN** a run adds a property or a source
- **THEN** no page of the guide has to change

### Requirement: A claim in the guide can be checked
A statement of fact in the guide SHALL be true of the code, or be a measurement with its date, or be marked as designed. A comparison with another product SHALL link to that product's own documentation where it has any, and the guide SHALL say which of its claims have not been measured.

#### Scenario: A reader asks for proof
- **WHEN** a reader looks for evidence that minetl does better than another tool
- **THEN** the page says what was measured and when, what was not, and which test would settle it

#### Scenario: A part is only designed
- **WHEN** a page describes a part that is not built
- **THEN** it is marked where it is described, and not only at the top of the page if other parts of the page are built
