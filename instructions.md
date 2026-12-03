# APPLICATION INSTRUCTIONS

## Goal

A scheduled task to go out to Internet and find latest product recalls for automobiles in the US and send an email daily

## Instructions

- create a Windows scheduled task that runs daily at 06:00
- task runs a Python script to go out to Internet and find latest automotive recalls (anything new announced in last 24 hours)
- generate an email with links to latest recall(s)
- each line is a new recall with Title and link to news
- do not duplicate recall notifications
- keep a cache of latest week's worth of recalls

## Files

.gitignore = ignore cache files and any binaries
.readme.md = instructions on set-up, configuration, and use
_cache = directory containing cached data
_cache/recalls.txt = file containing past week's worth of recall information
recalls.py = actual Python script for running scheduled task
