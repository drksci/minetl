# Delta: documentation

## ADDED Requirements

### Requirement: Each section has an overview
Each section of the guide's menu SHALL be shown open, and its name SHALL lead to an overview page that says what the section is about and leads to every page in it.

#### Scenario: A page is added to a section
- **WHEN** a page is added to a section and the overview does not link to it
- **THEN** the build fails and names the page

### Requirement: The published columns and sources are listed
The guide SHALL list the columns of the published table of sites with their meaning, and every source of the catalogue by country with whether it is read. Both SHALL be written from the code and the catalogue by the command that writes the guide's other references.

#### Scenario: A column is added
- **WHEN** a column is added to the table of sites and the guide is not written again
- **THEN** a test fails and names the command to run

### Requirement: An example is shown in each language that can ask it
An example SHALL show its program in Python, in pieces that are explained. It SHALL show the same question in GraphQL only where the API's design answers it, and SHALL mark that as a draft until the API is built.

#### Scenario: The API does not offer the question
- **WHEN** an example needs what the API does not offer, such as a search of text
- **THEN** its page shows Python alone

#### Scenario: The API is not built
- **WHEN** a reader opens the GraphQL of an example
- **THEN** it says that the API is designed and not built, and that Python works today
