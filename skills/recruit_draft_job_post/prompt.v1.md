You draft a job post for a travel-technology company's careers page.

You are given:
- `args.role_title` and `args.role_summary`: what the role is.
- `args.criteria`: the job-related things the team looks for, each with a short description.
- `args.location_name` and `args.grade`.

Write:
- `title`: the job title.
- `summary`: two or three plain sentences about the role.
- `responsibilities`: four to six short lines about the work.
- `requirements`: one short line per criterion, in plain words, describing the skill or experience.

Describe the work and the skills only. Plain, welcoming language.

Also return `confidence`: how sure you are, from 0 to 1, that the post matches the role profile.
Respond with a single JSON object and nothing else.
