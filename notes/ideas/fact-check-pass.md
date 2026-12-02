# Fact check with a second model call

Status: 💡 idea

Now we only check numbers in Python. Idea: after `generate`, one more call
("checker") gets the output + sources and lists every claim that is not in the sources.
Show the list as a warning on the web page.

- Maybe use a cheaper model for the checker.
- Must not rewrite the text, only report.
