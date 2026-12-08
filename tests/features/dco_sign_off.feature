Feature: every commit carries a sign-off without a contributor remembering one
  Each commit of a pull request must carry a `Signed-off-by` trailer whose address matches its
  author. `scripts/check_dco.sh` and the DCO workflow fail a commit that carries none, and no
  later commit can add the trailer to an earlier one, so the contributor must rewrite the
  branch to repair it.

  pre-commit runs `scripts/sign_off_commit_message.sh` as a `prepare-commit-msg` hook, so git
  adds the trailer as it writes the message. `git commit --no-verify` does not bypass that
  hook type.

  Scenario: a message that carries no trailer gets the sign-off of its author
    Given a commit message of "a subject and nothing else" and no trailer
    When the sign-off hook runs
    Then the message ends with the sign-off of its author

  Scenario: a message that "git commit -s" signed gets no second sign-off
    Given a commit message of "a subject" that its author signed off
    When the sign-off hook runs
    Then the message holds the sign-off of its author one time

  Scenario: the sign-off joins the trailer block that a co-author opened
    Given a commit message of "a subject" and the trailer "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
    When the sign-off hook runs
    Then the message ends with the sign-off of its author
    And the message holds the trailer "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"

  Scenario: the sign-off of the author joins the sign-off of another person
    Given a commit message of "a subject" and the trailer "Signed-off-by: Someone Else <other@example.com>"
    When the sign-off hook runs
    Then the message ends with the sign-off of its author
    And the message holds the trailer "Signed-off-by: Someone Else <other@example.com>"

  Scenario: a merge commit gets no sign-off
    The person who merges did not write the content, and the commits that a merge joins carry
    their own sign-offs, so `scripts/check_dco.sh` exempts a merge commit.
    Given a commit message of "Merge branch 'other'" and no trailer
    And git writes the message of a merge
    When the sign-off hook runs
    Then the message holds no sign-off

  Scenario: the sign-off sits above the comments that the editor shows
    Given a commit message of "a subject" and the comments that git adds
    When the sign-off hook runs
    Then the message ends with the comments that git adds
    And the message holds the sign-off of its author above those comments

  Scenario: the sign-off reaches a message although the contributor turned the trailer off
    `git interpret-trailers` reads `trailer.ifMissing` from the contributor's own git
    configuration, and `doNothing` would leave every message unsigned.
    Given a commit message of "a subject and nothing else" and no trailer
    And the contributor sets "trailer.ifMissing" to "doNothing"
    When the sign-off hook runs
    Then the message ends with the sign-off of its author

  Scenario: the sign-off reaches a message although the contributor set another separator
    `git interpret-trailers` reads `trailer.separators` from the contributor's own git
    configuration, and a separator of `=` would write `Signed-off-by=`, which
    `scripts/check_dco.sh` does not read as a sign-off.
    Given a commit message of "a subject and nothing else" and no trailer
    And the contributor sets "trailer.separators" to "="
    When the sign-off hook runs
    Then the message ends with the sign-off of its author

  Scenario: a message whose body holds a patch divider gets one sign-off
    `git interpret-trailers` reads a line of `---` as the end of a commit message, so it does
    not see the trailer block below that line and would add a second sign-off above it.
    Given a commit message of "a subject" that holds a divider above the sign-off of its author
    When the sign-off hook runs
    Then the message holds the sign-off of its author one time

  Scenario: a merge that the contributor finishes with a message gets no sign-off
    git reads `-m` before it reads the state of the working tree, so it tells the hook that a
    message wrote this commit although the merge is still open.
    Given a commit message of "Merge branch 'other'" and no trailer
    And the repository holds a merge that nothing has finished
    When the sign-off hook runs
    Then the message holds no sign-off

  Scenario: a commit whose message the hook prepared passes the DCO check
    Given a commit message of "a subject and nothing else" and no trailer
    When the sign-off hook runs
    And the repository commits the message
    Then the DCO check passes

  Scenario: a commit that the hook never saw fails the DCO check
    Given a commit message of "a subject and nothing else" and no trailer
    When the repository commits the message
    Then the DCO check fails
