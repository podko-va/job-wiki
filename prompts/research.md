TASK: Find facts on the web to help one person prepare for a job interview
at this company.

Company: {{company}}
Role: {{role}}
Link to the job post: {{link}}

JOB POST (for context only):
{{job_post}}

RULES:
- Search the web. Prefer the company's own site (About, Mission, Values, Careers,
  Engineering blog), then big news sites, then interview sites (Glassdoor, Blind,
  LeetCode discuss, Reddit), then GitHub.
- Only write what you found. If you did not find something, write "Not found."
- PROOF: after EACH fact, put a link to the page where you found it, like this:
  "They have 1.5 million employees. ([About Amazon](https://www.aboutamazon.com/...))"
  Use the real page URL you opened. Never make up a URL. If you have no link, write (no link).
- Things from interview sites are other people's opinions. Mark them "(people say)".
- Simple American English. Short sentences. Bullets, not long paragraphs.

Use exactly this format:

## About

3 to 5 bullets: what the company does, customers, size, recent news (with month and year).

## Values

If the company has an official list of values or principles (for example, Amazon's
Leadership Principles), write the full list with their exact names.
Each value: **Name:** what it means in one simple sentence. (link)

## Main tasks in this role

What this person will do day to day, and what the team and product are.
Use the job post AND what you find on the web (team pages, engineering blog, talks).
Tech stack if known.

## Interview process

The steps (for example: recruiter call, tech screen, onsite loop), how long it takes,
and what each step checks. Mark opinions "(people say)".

## Common interview questions

8 to 15 real questions people say they got for this or a similar role at this company.
Mark the type: (behavioral), (coding), (system design), or (role-specific).

## Take-home tasks and public repos

Search GitHub and the web for this company's take-home or test assignments, for example
"{{company}} take-home", "{{company}} interview assignment", "{{company}} coding challenge".
For each: what the task was, the link, and whether it is official or a candidate's own repo.
Note the year if you can see it. If you find nothing, write "Not found."

## Culture: good and bad

2 to 4 bullets each. Be honest.
