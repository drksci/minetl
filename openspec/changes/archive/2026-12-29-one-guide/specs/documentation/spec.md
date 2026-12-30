## REMOVED Requirements

### Requirement: The website is made from the repository
**Reason**: the website shows the guide alone, and no working paper.
**Migration**: replaced by "The website is the guide".

### Requirement: The roadmap follows the work
**Reason**: counts of tasks mean nothing to a reader outside the project.
**Migration**: replaced by "The roadmap says what works".

## ADDED Requirements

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
