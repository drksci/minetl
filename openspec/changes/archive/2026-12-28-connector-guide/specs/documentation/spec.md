## ADDED Requirements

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
