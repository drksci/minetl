# Spec Delta

## ADDED Requirements

### Requirement: A supplied certificate serves its listed host alone
Where a server omits its intermediate certificate, the client SHALL complete the chain from the one listed for that host by name. A connection to any other host, by a redirect too, MUST NOT trust it. The chain SHALL end at a public root, and verification and the check of the host's name MUST NOT be turned off.

#### Scenario: A listed host
- **WHEN** a listed host sends its own certificate alone
- **THEN** the request verifies, and the same request to an unlisted host fails

#### Scenario: A redirect to another host
- **WHEN** a listed host redirects to an unlisted one that sends its own certificate alone
- **THEN** the request fails, and nothing is read

#### Scenario: A wrong certificate
- **WHEN** a listed host sends a certificate that has expired, names another host or was signed by another intermediate
- **THEN** the request fails
