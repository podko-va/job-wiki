---
title: Moved deploys to an AWS pipeline
skills: [aws, ci/cd, github actions, docker]
result: "deploy time from 1 hour to 10 minutes"
when: 2024
---

<!-- Write the short version first: 3-4 sentences, how you would say it out loud.
     Then the full STAR version below. -->

## Short version
Our deploys were manual and took an hour. I built a GitHub Actions pipeline that builds Docker images and pushes them to AWS. Now a deploy takes 10 minutes, and anyone on the team can run it.

## Situation
Deploys were manual and took one hour.

## Task
Automate deploys.

## Action
I built a GitHub Actions pipeline with Docker images pushed to AWS.

## Result
Deploys take 10 minutes and anyone on the team can run them.
