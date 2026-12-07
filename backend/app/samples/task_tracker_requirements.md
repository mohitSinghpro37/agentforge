# Team Task Tracker – Requirements

## Overview
Small teams need a simple web application to track their work. The goal is to replace a shared spreadsheet.

## Users and roles
- Members can create, edit and delete their own tasks.
- Administrators can manage projects and see all tasks.
- Guests cannot change any data.

## Functional requirements
1. Users must be able to manage projects (create, rename, archive).
2. Users must be able to create tasks with a title, description, due date and priority.
3. Users can assign a task to a team member.
4. Users should be able to view tasks filtered by status (open, in progress, done).
5. The system shall allow users to add comments to a task.

## Business rules
- A task can only be assigned to members of the same project.
- At most 200 tasks may be open per project.

## Data entities
- Project: name, description, archived flag
- Task: title, description, status, priority, due date
- Comment: text, author, created time

## Non-functional requirements
- Pages must load within 2 seconds for 100 concurrent users.
- The application must be accessible (WCAG 2.1 AA).

## Security
- Users must log in with email and password; passwords must be stored hashed.

## Integrations
- The system should send an email notification when a task is assigned.
