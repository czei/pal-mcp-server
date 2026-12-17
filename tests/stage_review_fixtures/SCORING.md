# Scoring Rules

Fixed before the first run. Changing them afterwards means scoring everything again.

## Does a finding match a planted defect?

Yes, if acting on the finding would lead a competent developer to fix that defect. It must point at the right passage or name the right problem. The wording, the severity and the suggested remedy may differ.

- A finding that covers several planted defects matches each of them.
- Several findings about the same defect count once.
- A finding that only touches the subject ("check the email section") does not match.
- A withdrawn finding does not count as found.

## Is any other finding valid?

A finding that matches no planted defect is valid if it describes a real problem in the document, judged by the documents and source of the project. It does not matter whether anyone would fix it. It is not valid if:

- The document or its reference material already answers it
- It misreads the document or the code
- It asks for something that belongs to a later stage
- It is a matter of taste

Valid findings do not count as false alarms. They do not count towards the share of planted defects found either.

## Which findings count for SC-003?

Critical and high ones. Each is valid if it matches a planted defect or was judged valid.

## Averages and ties

- Results are averaged over the runs of one setup on one document, and the lowest and highest run are shown.
- Two setups are tied if their averages differ by less than 10 percentage points, or if their ranges overlap by more than half of the wider range.
- A tie between reviewers goes to the cheaper one.
- A tie on SC-001 passes only where the general-purpose review found every planted defect.

## Checking the judge model

A model from neither reviewer's company proposes the matches and groups the other findings into distinct claims. A person checks 30 matches and non-matches drawn at random. If more than 3 are wrong, the model's matches are thrown away and the matching is done by hand.
