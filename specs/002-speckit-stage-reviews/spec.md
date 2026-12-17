# Feature Specification: Targeted Reviews for Every Spec Kit Stage

**Feature Branch**: `002-speckit-stage-reviews`
**Created**: 2026-12-16
**Status**: Draft, rewritten 2026-12-16 around a single outside reviewer
**Input**: User description: "I want the code review facility to be updated to also do targeted reviews of the whole GitHub Spec Kit pipeline. I want to be able to create a specification and have that reviewed, create a plan and have that reviewed, and create a list of tasks and have that reviewed. Use this article as a start: https://czei.org/blog/multi-llm-spec-driven-development/"

## Clarifications

### Session 2026-12-16

- Q: How many reviewers, and should they debate? → A: First answer: three models looking for the same things, then a debate round. **Withdrawn the same day** after the user's own benchmark showed no gain from debate and published studies agreed. Final answer: one strong reviewer from a different company than the model that wrote the document. Evidence: [research.md](research.md).
- Q: Reviewers in existing multi-round debates cannot see the files after the first round. Leave that alone? → A: No, fix it. A model must be able to see whatever it is asked to review. Done on this branch.
- Q: May a reviewer look at files it was not given? → A: Yes. Reviewers must be able to follow a hunch and open other project files themselves, read-only and excluding secrets. An earlier draft of this spec left that out.

## Background

Code review today knows how to review code. Spec Kit documents go through general-purpose analysis and planning tools instead, guided by a short focus note. The plan stage was worse off: until this feature was planned, its gate used a planning tool that consults no outside model at all.

The source article lists what a reviewer should look for at each stage. This feature uses that list as each stage's **focus areas**:

| Stage | Focus area 1 | Focus area 2 | Focus area 3 |
|-------|--------------|--------------|--------------|
| Specification | **Completeness and ambiguity**: missing requirements, undefined terms, unwritten error and edge behavior | **Consistency and feasibility**: requirements that contradict each other, cannot coexist, or quietly grow the scope | **Testability**: every requirement can be verified; acceptance criteria are measurable |
| Plan | **Architecture fit**: the design serves the spec and the codebase that actually exists | **Risk and sequencing**: dependency order, migration hazards, rollback paths | **Security and data**: auth boundaries, data flow, secrets, anything touching user data |
| Tasks | **Traceability**: every requirement and plan commitment has a task, and every task traces back to one, or to a quality check the constitution or plan makes mandatory | **Decomposition quality**: each task is small, self-contained, and doable without the whole codebase in view | **Ordering and parallelism**: dependencies run the right way; tasks marked parallel share no files |

The article gives each area to a different model on a panel. This feature gives all three to one strong reviewer from another company. The evidence for that choice, and its limits, are in [research.md](research.md). In short:

- An outside model finds more problems in documents than the author's own model does.
- Debate costs several times more and has not been shown to find more.
- A second independent reviewer helps somewhat; a third barely does.

- A reviewer that can open other files can check what it suspects, but one left to roam tends to miss more. So it reviews everything first, then follows its hunches.

No published study tested specifications, plans or task lists, so this feature also measures its own results.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Review a Specification (Priority: P1)

A developer has just written a feature specification and wants its problems found before any design work starts. They ask for a review. One strong model from a different company examines it for all three specification focus areas, and the developer gets a report with the most serious findings first, each pointing to the passage at fault and suggesting a remedy.

**Why this priority**: A wrong or missing requirement costs the most when it is found last, because the plan, tasks and code all inherit it. This story also establishes the review that the other stages reuse.

**Independent Test**: Review a specification seeded with known defects (a missing error case, two contradictory requirements, an unmeasurable success criterion). Confirm the report identifies each and cites its location.

**Acceptance Scenarios**:

1. **Given** a completed specification, **When** the developer requests a review, **Then** one reviewer from a different company than the author covers all three focus areas and one report is returned
2. **Given** a specification with two requirements that contradict each other, **When** it is reviewed, **Then** the report names both and explains the conflict
3. **Given** a specification containing unresolved clarification markers or leftover template text, **When** it is reviewed, **Then** each is reported as a finding
4. **Given** a specification, **When** it is reviewed, **Then** the report does not criticize it for lacking code, technology choices, or other content that belongs to a later stage

---

### User Story 2 - Review a Plan (Priority: P1)

A developer has turned an approved specification into an implementation plan and wants to know whether it delivers the specification, fits the existing codebase and the project's constitution, and can be carried out safely. The reviewer reads the plan alongside the specification it implements, not in isolation.

**Why this priority**: The plan is the last cheap place to catch a design mistake, and until now the plan gate got no outside review at all. Most plan defects are mismatches with something outside the plan, so a review that reads only the plan cannot find them.

**Independent Test**: Review a plan that omits one requirement, breaks one constitution rule, and orders one step before its prerequisite; confirm all three are reported.

**Acceptance Scenarios**:

1. **Given** a plan and its specification, **When** a review is requested, **Then** requirements the plan does not address are listed by identifier
2. **Given** a project constitution, **When** a plan conflicts with one of its rules, **Then** the finding cites that rule
3. **Given** supporting design documents beside the plan, **When** the plan is reviewed, **Then** contradictions between them and the plan are reported
4. **Given** a plan that makes claims about existing code, **When** it is reviewed, **Then** the reviewer checks those claims against the source, opening files nobody listed if it needs to
5. **Given** a claim about code the reviewer could not open or did not get to, **When** results are presented, **Then** the report says that claim was not verified

---

### User Story 3 - Review a Task List (Priority: P1)

A developer has generated a task list and wants to know, before building starts, that it covers everything in the specification and plan, adds nothing extra, and can be worked in the stated order.

**Why this priority**: Implementation follows the task list literally. A requirement with no task does not get built, and two "parallel" tasks that edit the same file collide.

**Independent Test**: Review a task list with one uncovered requirement, one task that traces to nothing, and two parallel-marked tasks that touch the same file; confirm all three are reported.

**Acceptance Scenarios**:

1. **Given** a task list, plan and specification, **When** a review is requested, **Then** the report lists every requirement or plan commitment without a task, and every task that traces to no requirement, plan commitment or mandatory quality check
2. **Given** tasks marked as safe to run in parallel, **When** two of them change the same file or depend on each other, **Then** the pair is reported; if the tasks do not say which files they change, the report says parallel safety could not be checked
3. **Given** a task too large or too vague to complete without further design, **When** the list is reviewed, **Then** it is reported with a suggested split or clarification
4. **Given** a task list whose specification is unavailable, **When** it is reviewed, **Then** the review still runs and the report states that traceability to requirements could not be checked

---

### User Story 4 - The Reviewer Follows a Hunch (Priority: P1)

While reading a plan, the reviewer suspects that a function it relies on does not work the way the plan says. It searches the project, opens the file, follows a call into a second file, and then either confirms the problem with evidence or drops it. The developer does not have to guess in advance which files matter.

**Why this priority**: The requester cannot know what a reviewer will suspect. Without this, the reviewer can only report a doubt, or stay silent about it. Stories 1-3 work without it but find less.

**Independent Test**: Review a plan whose claim about existing code is false, without listing the source file. Confirm the reviewer opens the file, reports the false claim citing the code, and the report lists the file.

**Acceptance Scenarios**:

1. **Given** a suspicion that depends on a file that was not supplied, **When** the review runs, **Then** the reviewer can find and read that file, and go on to others from there, without anyone being asked
2. **Given** a review that opened other files, **When** results are presented, **Then** the report lists each file opened and what it was opened for
3. **Given** a request for a secret, a file git ignores, or a file outside the project, **When** the reviewer makes it, **Then** it is refused, the review continues, and the report lists the refusal
4. **Given** a reviewer that reaches a limit while following a hunch, **When** results are presented, **Then** the findings it had already made are reported, and the unfinished checks are named
5. **Given** a finding made before any other file was opened, **When** the reviewer later drops it, **Then** the report shows it as withdrawn, with the reason
6. **Given** a code review by one outside reviewer, **When** the reviewer needs a file that was not supplied, **Then** it can open it in the same way

---

### User Story 5 - Reviews Happen Automatically at Each Stage (Priority: P2)

A developer working through the Spec Kit pipeline does not have to remember to ask for reviews. Finishing the specification, plan or task list triggers the matching review, and the developer sees the outcome before moving on.

**Why this priority**: Reviews that rely on memory get skipped. The automatic gates already exist, so the value here is having them use these reviews. Stories 1-3 work on request without it.

**Independent Test**: Complete each of the three stages in a project with the gates enabled and confirm the matching review runs each time without being requested.

**Acceptance Scenarios**:

1. **Given** a project with review gates enabled, **When** a specification, plan or task list is completed, **Then** the matching review runs without a separate request
2. **Given** a completed gate review, **When** results are presented, **Then** the developer sees a clear verdict, with the blocking findings listed, and what was done about each finding
3. **Given** a gate review that cannot run, **When** the stage completes, **Then** the developer is told the document was not reviewed; it is never presented as having passed

---

### User Story 6 - Know Whether the Reviews Earn Their Cost (Priority: P2)

The developer wants the design of these reviews to rest on their own evidence, not on studies of other kinds of work. On a fixed set of documents with known defects, they compare the new review with today's general-purpose review, and one reviewer with two.

**Why this priority**: The first version of this feature was designed on an assumption that measurement then contradicted. This story keeps that from happening again, and decides whether User Story 7 is worth keeping.

**Independent Test**: Run the comparison on the test set and confirm it reports defects found, valid and invalid findings, cost and time for each setup.

**Acceptance Scenarios**:

1. **Given** the test set, **When** the comparison is run, **Then** each setup is run at least three times per document, and the spread between runs is reported beside the average
2. **Given** a finding that matches no planted defect, **When** results are scored, **Then** a person judges whether it is valid, and valid ones are not counted as false alarms
3. **Given** completed reviews, **When** the developer looks at past reviews, **Then** they can see the model, stage, duration, cost-related usage and number of findings for each

---

### User Story 7 - Ask for a Second Opinion (Priority: P3)

For a document where a missed defect would be expensive, the developer asks for a second reviewer. It comes from a third company and works without seeing the first review. Both reviews are presented, and the reviewers do not debate.

**Why this priority**: Published evidence shows a modest gain, but not for this kind of document. It stays only if the project's own measurements support it (SC-005).

**Independent Test**: Request a second opinion and confirm two reviewers from different companies each return a full review, and neither was shown the other's.

**Acceptance Scenarios**:

1. **Given** a request for a second opinion, **When** the review runs, **Then** two reviewers from different companies, neither the author's, review the document independently
2. **Given** two reviews that disagree, **When** results are presented, **Then** both positions are shown
3. **Given** that one of the two fails, **When** results are presented, **Then** the other review is still returned and the report says a second opinion was not obtained

---

### Edge Cases

- **The preferred reviewer is unavailable**: the next configured outside reviewer is used, and the report names who did the review.
- **The request forbids outside review**: the result is "not reviewed", and nothing is sent to any provider. This comes before every other rule.
- **No outside reviewer is available**, and the user named no model: the same.
- **The user names a model from the author's company, or one whose company is unknown**: the review runs on that model and no other, because the user chose it. It is marked as not independent, and a gate treats the document as not reviewed.
- **The document changes while it is being reviewed, or is fixed afterwards**: the verdict applies only to the versions reviewed, of the document and of its reference material. If any of them changed, the gate says the current version has not been reviewed.
- **The stage is unclear** (for example, a renamed file): the review asks which stage applies instead of guessing.
- **Documents from several stages are submitted at once**: one is under review and the rest are reference material. If it is not clear which is which, the review asks.
- **The documents are too large for the reviewer**: the report names what was not seen. If the document under review itself does not fit, the result is "not reviewed".
- **An earlier document changed after a later one was written**: mismatches are reported against the later document, with a note that the earlier one may be the one to change.
- **The document is empty or still an unfilled template**: the result is "not reviewed" with the reason, and no model is consulted.
- **The reviewer is wrong**: the calling agent checks each finding against the documents, and may reject one with a stated reason. Rejected findings stay visible.
- **A file tries to steer the reviewer**: text in any file, supplied or opened, is material to review and never an instruction. Lookups cannot change anything or reach outside the project.
- **The project is not under git**: ignored files cannot be told apart, so lookups are off and the report says so.
- **The developer does not want other files sent to a provider**: lookups can be turned off for a review.
- **No problems are found**: the report says so plainly, lists the focus areas checked, and does not invent minor findings.

## Requirements *(mandatory)*

### Functional Requirements

**Stage reviews**

- **FR-001**: The code review facility MUST offer targeted reviews for three additional document types: specification, plan and task list
- **FR-002**: Each review MUST cover the three focus areas defined for that stage in the Background table
- **FR-003**: Reviews MUST NOT report the absence of content that belongs to a later stage
- **FR-004**: Users MUST be able to state the stage explicitly; when they do not, the system MUST infer it from the standard Spec Kit name of the document under review, or ask if it cannot. Reference material MUST NOT determine the stage
- **FR-005**: Users MUST be able to add a focus note without replacing the focus areas
- **FR-006**: Code reviews MUST remain code reviews when Spec Kit documents are supplied alongside the code as background

**Reviewer**

- **FR-007**: By default, each review MUST use exactly one reviewer, from a different model family than the one that wrote the document
- **FR-008**: The default reviewer MUST be configurable, with at least one fallback from another family
- **FR-009**: The report MUST name the model that did the review, and MUST say so if it was a fallback or not independent of the author. Only models whose family is known may be chosen automatically
- **FR-010**: The reviewer MUST NOT be shown the calling agent's own findings or opinions about the document
- **FR-011**: On request, and for as long as SC-005 supports it, a second reviewer from a third family MUST start from exactly the same material and work independently; reviewers MUST NOT see each other's work or lookups, or debate

**Material**

- **FR-012**: A specification review MUST take the original feature request and the project constitution into account when they are provided
- **FR-013**: A plan review MUST take the specification, constitution, supporting design documents and source files into account when they are provided
- **FR-014**: A task review MUST take the plan and specification into account when they are provided
- **FR-015**: The report MUST distinguish checks that found no problem from checks that could not be performed because material was missing, refused or not reached, and MUST name that material
- **FR-016**: Every model MUST be able to see the files it is asked to review, in every round and in follow-up questions. This applies to all multi-model tools, not only these reviews
- **FR-017**: Each review MUST start clean, without files or notes from earlier, unrelated reviews. This applies to all review tools

**Following hunches**

- **FR-029**: During a review, the reviewer MUST be able to find, search and read project files that were not supplied, in several steps, each informed by the last, without the calling agent or user taking part
- **FR-030**: Lookups MUST be read-only and MUST NOT reach outside the project, or into secrets or files git ignores. This covers everything a lookup returns: file names, search results and file contents. A file that holds a recognizable secret is withheld whole. A refused lookup MUST NOT end the review
- **FR-031**: The reviewer MUST review the document and the reference material it was given in full, across all focus areas, before its first lookup
- **FR-032**: Findings made before a lookup MUST survive it: each one stays in the report or is listed as withdrawn with a reason. Reaching a limit or failing partway MUST NOT lose them
- **FR-033**: Lookups MUST have configurable limits on time, number and amount of text, and users MUST be able to turn them off
- **FR-034**: The report MUST list every file opened and every lookup refused
- **FR-035**: Code reviews done by a single outside reviewer MUST offer the same lookups

**Findings and verdict**

- **FR-018**: Each finding MUST state its severity by the definitions given to every reviewer, its location, its focus area, what is wrong, and a suggested remedy
- **FR-019**: Findings MUST be listed by severity
- **FR-020**: Plan and task reviews MUST list coverage gaps by requirement identifier, or by heading when the specification has no identifiers
- **FR-021**: Each review MUST end with a verdict: "ready for the next stage", or "needs revision" when there is any critical or high finding. The verdict MUST follow from the findings by this fixed rule, not from the reviewer's opinion. Withdrawn findings do not count. Rejecting a finding afterwards does not change the verdict; the gate decides what follows
- **FR-022**: A review that cannot run or returns nothing usable MUST be reported as "not reviewed", distinct from both verdicts
- **FR-023**: The review itself MUST NOT change any document
- **FR-024**: Users MUST be able to request another review after revising, with earlier findings supplied, and the report MUST say which are resolved

**Pipeline and records**

- **FR-025**: The automatic gates for the specification, plan and task stages MUST use the matching review
- **FR-026**: The gate MUST check each finding against the documents before acting on it, and MUST report every finding as fixed, rejected with a reason, or needing the user's decision. It MUST show any check that could not be performed beside the verdict. When a document was not reviewed, the gate MUST stop and let the user decide whether to continue
- **FR-027**: Every request to a model MUST be recorded with its model, provider, status, usage and duration, including failed ones. Every review MUST record its stage, model, finding counts by severity, usage, duration and verdict. The conversation with the reviewer MAY appear in the server log, where it helps explain what happened
- **FR-028**: The outcome MUST be summarized in a form that can be kept with the feature's documents, with its date and which versions of the document and its reference material were reviewed

### Key Entities

- **Stage**: The point in the pipeline under review: specification, plan or tasks. Determines the focus areas and the expected reference material.
- **Focus area**: One kind of problem to look for at a stage. Each stage has three.
- **Document under review**: The one document that findings are raised against.
- **Reference material**: Other documents used to check it: the original request, specification, plan, design documents, constitution and source files.
- **Model family**: All models made by one company. In this document, "a different family" and "a different company" mean the same.
- **Reviewer**: A model from a different family than the document's author.
- **Lookup**: One request by the reviewer to find, search or read project files it was not given.
- **Finding**: One reported problem, with severity, location, focus area, explanation and remedy.
- **Verdict**: Ready for the next stage, or needs revision.
- **Review record**: Stage, date, reviewer, counts, verdict and document version.

## Success Criteria *(mandatory)*

Measured on a test set fixed before evaluation: at least 10 planted defects per stage across all three focus areas, plus at least one defect-free document per stage. Each planted defect has a severity, and at least 4 per stage are critical or high. The plan and task sets each include at least 4 further defects that only an unsupplied project file reveals. Each setup runs at least three times per document, and averages are compared.

The general-purpose review is the existing analysis tool, with the same model and the same supplied files. Where two reviews are combined, a defect both found counts once, and runs are paired in a fixed order. SC-005 is judged on all stages together.

### Measurable Outcomes

- **SC-001**: At every stage, the review finds more of the planted defects than a general-purpose review of the same documents by the same model, or as many where that review finds them all
- **SC-002**: At every stage, the review finds at least half of the planted critical and high defects
- **SC-003**: At least 75% of critical and high findings are judged valid by the developer
- **SC-004**: At least 90% of findings fall within the stage's focus areas
- **SC-005**: The second reviewer is kept only if it adds at least 10 percentage points more planted critical and high defects than running the first reviewer twice
- **SC-006**: A developer gets the report for a typical feature document and its reference material within 8 minutes in at least 90% of the evaluation runs, counting failed reviews as misses
- **SC-007**: No review exceeds its limits on time, lookups or text, and no review that reaches one loses findings it had already made
- **SC-008**: A developer can tell from the verdict and blocking findings alone, in under 1 minute, whether to move to the next stage
- **SC-009**: Every existing code review check still passes
- **SC-010**: Of the planted defects that can only be confirmed in a file nobody supplied, the review finds at least half
- **SC-011**: With lookups, the review finds at least as many of the other planted defects as it had before its first lookup
- **SC-012**: No name, excerpt or content of a secret, an ignored file or a file outside the project is ever returned by a lookup, across a test set of attempts that includes links and disguised paths

## Assumptions

- **The author is Claude** unless the request says otherwise, because Claude writes these documents in this workflow.
- **The requester supplies the document and its usual references.** The reviewer opens anything else it needs.
- **Time limits are estimates.** A review without lookups took about 2 minutes; how long lookups add has not been measured. SC-006 is confirmed or corrected from trial runs, before the evaluation that judges it starts.
- **Fixing and triage stay with the calling agent**, as in the current gate. Its checking of each finding replaces the cross-examination that debate was meant to provide.
- **One review per stage by default.** Re-reviews happen on request, not in an automatic loop.
- **Severity levels match code review**: critical, high, medium and low. What each means for a document is defined in the [reviewer messages](contracts/reviewer-messages.md).
- **The default reviewer is provisional.** It was chosen on published quality and cost. User Story 6 measures alternatives, and its results decide.
- **Absolute detection will be well short of 100%.** In the closest published study, the best single reviewer matched under half of the planted errors, so SC-002 is set at half.
- **A "typical feature document"** is about the size of those in `specs/001-multi-model-agent-teams`.

## Dependencies

- **Constitution 3.0.0**, which makes one outside reviewer the default, lets it open project files, and chooses models by quality for the cost.
- **Gate configuration outside this repository.** The gate instructions live in the user's personal configuration. FR-025 and FR-026 require changing them.

## Out of Scope

- Debate, voting, or merging of findings by a model
- Lookups in multi-model panels and debates
- Letting a reviewer change files, run commands or use the web
- Generating or rewriting specifications, plans or task lists
- Pull request review, and the whole-feature coherence check the article suggests
- Reviewing documents from spec-driven tools other than Spec Kit
