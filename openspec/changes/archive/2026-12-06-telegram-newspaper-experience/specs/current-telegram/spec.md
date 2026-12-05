## ADDED Requirements

### Requirement: Latest reads a saved issue without starting work
`/latest` MUST return the newest saved, non-demo digest issue containing selected
news for the paired radar. It MUST preserve the issue's story text and original
source links. It MUST NOT start collection or editorial inference. Empty
diagnostic runs and fictional demos remain accessible through History.

#### Scenario: A saved issue contains selected news
- GIVEN a non-demo digest issue with selected material is saved for the paired radar
- WHEN the user requests `/latest`
- THEN the newest such issue MUST be returned with its original source links
- AND no collection or inference job MUST be started

#### Scenario: No saved issue contains selected news
- GIVEN the paired radar has no saved non-demo issue containing selected news
- WHEN the user requests `/latest`
- THEN the bot MUST explain that no saved news issue is available
- AND MUST NOT create a report or start collection
