# Spec Delta

## ADDED Requirements

### Requirement: Who said it, and why nothing is there
`origin` SHALL be one of `source`, `derived`, `inferred` and `curated`, where `curated` is said by a named person with a reason. `mapping_origin` SHALL say who gave a column its meaning, and be one of `curated`, `derived` and `inferred`. `missing` SHALL be one of `unknown`, `not_applicable`, `not_asked`, `pending`, `error`, `invalid` and `not_fillable`, where `unknown` means the publisher says that it is not known and `not_applicable` means the property does not apply to the record.

#### Scenario: A correction's origin
- **WHEN** a value comes from an erratum
- **THEN** its origin is `curated`

#### Scenario: The publisher says unknown
- **WHEN** a mapped column holds a value listed as meaning unknown
- **THEN** no value is stated and the reason is `unknown`

#### Scenario: A property that does not apply
- **WHEN** a record has no value for a property whose `applies` is false for it
- **THEN** the reason is `not_applicable`
