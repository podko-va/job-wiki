Read the job post below. Return JSON only, with this shape:

{
  "keywords": ["..."],
  "must_have": ["..."],
  "nice_to_have": ["..."],
  "tone": "..."
}

- keywords: 8 to 15 short lowercase tags for skills and tools in this job
  (examples: "python", "rag", "aws", "mentoring", "observability").
  These tags are used to find the person's matching stories.
  When a tag from this list fits, use it exactly: {{tags}}
- must_have: the required things, as short phrases, in the job post's own words.
- nice_to_have: the "bonus" / "preferred" things, short phrases. Empty list if none.
- tone: one short sentence about how the company talks
  (for example: "formal enterprise", "small startup, casual", "mission-driven nonprofit").

JOB POST:
{{job_post}}
