# Templates

Empty forms for every file the app reads. Copy one into `wiki/` (your private folder),
then fill it in. Text inside `<!-- -->` is a note for you. It is never sent to the model.

| Template | Copy to | What it is |
|---|---|---|
| [me/resume-master.md](me/resume-master.md) | `wiki/me/resume-master.md` | Your full resume: every job, every bullet. The app picks and cuts from it. |
| [me/stories/00-story.md](me/stories/00-story.md) | `wiki/me/stories/01-short-name.md` | One STAR story per file. Make as many as you have. |
| [me/tmay.md](me/tmay.md) | `wiki/me/tmay.md` | "Tell me about yourself": full and short versions. |
| [me/skills.md](me/skills.md) | `wiki/me/skills.md` | Optional. Skills with proof: where you used each one. |
| [me/question-map.md](me/question-map.md) | `wiki/me/question-map.md` | Optional. Which story answers which common question. For you only. |
| [jobs/company-role/job.md](jobs/company-role/job.md) | `wiki/jobs/<company-role>/job.md` | The job post + status. The web page makes this for you. |
| [jobs/company-role/company.md](jobs/company-role/company.md) | `wiki/jobs/<company-role>/company.md` | Optional. What you know about the company. |
| [jobs/company-role/notes.md](jobs/company-role/notes.md) | `wiki/jobs/<company-role>/notes.md` | Optional. Your notes: recruiter call, salary, people. |
| [jobs/company-role/application.md](jobs/company-role/application.md) | `wiki/jobs/<company-role>/application.md` | Your answers to their application form. You can also edit it in the browser. |

## Rules that make the output good

- **Only true facts.** The model uses only what is in these files. It must not invent anything.
- **Write numbers.** "Cut load time from 4s to 300ms" is better than "made it faster".
- **[Square brackets] = a gap.** Write `[how many users?]` when you don't know yet.
  The model never puts brackets in a resume, and the app lists all open gaps for you.
- **Your own words.** The model keeps your phrases, so write the way you talk.
