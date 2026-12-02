---
title: Fixed slow search in production
skills: [python, postgres, performance, debugging]
result: "search went from 4s to 300ms"
when: 2025
---

<!-- Write the short version first: 3-4 sentences, how you would say it out loud.
     Then the full STAR version below. -->

## Short version
Search in our app was very slow, and support got a lot of tickets. I profiled the queries and found a missing index in Postgres. I added it, plus caching for the top queries. Search went from 4 seconds to 300 milliseconds, and the tickets stopped.

## Situation
Users said search was very slow. Support got many tickets.

## Task
I had to find why and fix it without downtime.

## Action
I profiled the queries, found a missing index in Postgres, and added it.
I also added caching for the top queries.

## Result
Search went from 4s to 300ms. Tickets about search stopped.
