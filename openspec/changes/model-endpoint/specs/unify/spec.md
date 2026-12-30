# Spec Delta

## ADDED Requirements

### Requirement: A route for each kind of question
The settings SHALL name, for each kind of question and each look, the endpoint that answers and its model. An endpoint SHALL be a session, the Claude API, or an address that speaks the OpenAI-compatible chat protocol. A changed route SHALL ask no answered question again.

#### Scenario: Two kinds, two endpoints
- **WHEN** one kind of question is routed to a model on this machine and another to a cloud model
- **THEN** each question is sent to its own endpoint and to no other, and both are counted against the same caps

#### Scenario: The old form of the settings
- **WHEN** the settings name one provider for the whole file
- **THEN** loading fails and names the key that is no longer read

#### Scenario: The route is changed
- **WHEN** a kind that has answers is routed to another endpoint or model
- **THEN** nothing is asked again

### Requirement: What is sent, and where
Only a question as it would be shown to any model SHALL be sent. Plain `http` SHALL be used only to this machine or a private network; every other address SHALL be `https`. A key SHALL be named by an environment variable and sent only to the endpoint that names it.

#### Scenario: A public address over http
- **WHEN** an endpoint's address is `http` and resolves to a public address
- **THEN** nothing is sent, and the message names the endpoint

#### Scenario: An endpoint with no key
- **WHEN** an endpoint names no key
- **THEN** the request carries no credential, whatever the environment holds

#### Scenario: A redirect
- **WHEN** an endpoint answers with a redirect
- **THEN** it is not followed, and the call is recorded as failed

### Requirement: Nothing is sent but the question
Asking a model SHALL open no connection but to the endpoint of the question's route: none for telemetry, for a check of versions or for prices.

#### Scenario: A library that would look for a newer release
- **WHEN** a question is asked through a library that checks for newer releases by default
- **THEN** no connection is opened but to the endpoint

### Requirement: Every model has a price, and the caps hold for every endpoint
A call SHALL be sent only when a price is listed for its model at its endpoint, and after it is written down at the most it can cost. A model on our own machine SHALL have a listed price of nothing.

#### Scenario: No price
- **WHEN** a route names a model with no price at its endpoint
- **THEN** nothing is written or sent, and the message names the missing price

#### Scenario: A model on this machine
- **WHEN** a question is answered by a model whose listed price is nothing
- **THEN** the call is recorded with a cost of 0, and no cap is reduced

#### Scenario: A reply that does not say what was used
- **WHEN** a priced call ends and its reply gives no count of tokens
- **THEN** it stays counted at the most it could cost

### Requirement: An answer is checked whoever enforces its form
An answer SHALL be read and checked against its schema and its checks by minetl, whether or not the endpoint enforced the schema.

#### Scenario: An endpoint that enforces nothing
- **WHEN** an endpoint that cannot enforce a schema gives an answer that breaks it
- **THEN** the answer is refused with the reason, and the question stays open

#### Scenario: A refusal
- **WHEN** the reply is a refusal or was filtered
- **THEN** it is recorded as a refusal with its cost, and the next question is asked

### Requirement: Calls on record stay read
A call recorded before a change to who answers SHALL be read as it was written, and its question SHALL NOT be asked again.

#### Scenario: The record of an earlier provider
- **WHEN** the store holds calls that were recorded before the routes were set
- **THEN** every one is read, and none of their questions is open

### Requirement: An answer leads to the exact model
The record of a call SHALL name the endpoint, the model as set and as the reply names it, and, for a model on our own machine, the declared revision and SHA-256 of its file.

#### Scenario: Another model answered
- **WHEN** the reply names another model than the route's
- **THEN** the call is recorded with both names, and its answer is not used

#### Scenario: A local model that is not declared
- **WHEN** a route names a model on our own machine that has no declared revision
- **THEN** loading fails and names the route

### Requirement: A model is scored before its answers are used
The answers of a model SHALL be used only after that model, at that revision, has been scored on the curated mappings with one source left out, and while its precision is at or above the bar.

#### Scenario: A model that has not been scored
- **WHEN** a model that has no score answers a question
- **THEN** its answer is recorded and shown as a candidate, and changes nothing

#### Scenario: A new revision
- **WHEN** the file of a local model is replaced by another revision
- **THEN** it is scored again before any of its answers is used
