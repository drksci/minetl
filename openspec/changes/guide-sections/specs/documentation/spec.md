# Delta: documentation

## ADDED Requirements

### Requirement: Each section has an overview
Each section of the guide's menu SHALL be shown open, and its name SHALL lead to an overview page that says what the section is about and leads to every page in it.

#### Scenario: A page is added to a section
- **WHEN** a page is added to a section and the overview does not link to it
- **THEN** the build fails and names the page

### Requirement: An example is shown in each language that can ask it
A program SHALL be shown in Python, in pieces that are explained. A question about the data SHALL be shown in Python, and beside it in GraphQL only where the API's design answers it, marked as a draft until the API is built.

#### Scenario: The API does not offer the question
- **WHEN** an example needs what the API does not offer, such as a search of text
- **THEN** its page shows Python alone

#### Scenario: The API is not built
- **WHEN** a reader opens the GraphQL of an example
- **THEN** it says that the API is designed and not built, and that Python works today
