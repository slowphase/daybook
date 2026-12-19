![daybook. — Your teaching day, organised.](docs/assets/daybook-hero.png)

<p align="center">
  <a href="https://github.com/slowphase/daybook/releases/latest"><img alt="Release v1.0.0" src="docs/assets/release.svg"></a>
  <a href="LICENSE"><img alt="MIT licence" src="docs/assets/licence.svg"></a>
  <a href="INSTALL.md"><img alt="Docker Compose" src="docs/assets/docker.svg"></a>
  <a href="#your-server-your-data"><img alt="Self-hosted" src="docs/assets/hosting.svg"></a>
</p>

**Daybook is a free, open-source, self-hosted teacher planner.** Open your day to see what you’re teaching, where you’re going and what you planned. From a lesson, jump straight to the class, its markbook or the seating plan for that room.

[Download the latest release](https://github.com/slowphase/daybook/releases/latest) · [Install Daybook](INSTALL.md) · [Back up and restore](BACKUP.md)

## Your teaching day, organised.

Planner opens on today’s date. Write lesson notes directly into the day, tick off completed lessons and switch to Week to see what’s coming up. Weekly tasks and a scratchpad sit alongside your lessons. Unfinished tasks roll forward, and you can open the same panel from Timetable.

![Planner in Graphite Teal dark mode showing Monday’s lessons, weekly tasks and scratchpad](docs/assets/planner.png)

## From the timetable to the classroom

### Timetable

Set a one-week, A/B or longer teaching cycle. Choose a starting date, adjust for holidays and use different bell times on short days. Move a single lesson to another room without changing every week’s timetable. Its notes stay with it.

[![Week A timetable with colour-coded classes, rooms, breaks, duties and a shorter Wednesday](docs/assets/timetable.png)](docs/assets/timetable.png)

### Classes and seating plans

Add students individually or preview a CSV roster before importing. Record when a student joins, leaves or returns to a class. Enrolment changes preserve earlier marks and class history.

Build a room layout once and reuse it across classes. Keep several named plans for each class and room, with one active plan at a time. Lock placements, shuffle the remaining students and open a view-only plan while teaching.

[![A fictional science class in teaching view with 20 students seated in Lab 1](docs/assets/seating.png)](docs/assets/seating.png)

### Markbooks and reporting

Track a quiz in one column or group a practical’s score, criterion, percentage, grade and feedback under one heading. A genuine zero stays distinct from a blank, absence, exemption or not-applicable result.

Choose how assessments and terms contribute to a report. Save a snapshot to keep the calculation, original result and any manual grade override together, even when marks change later. Export term markbooks and combined reports as CSV or XLSX.

[![Populated 8A Science markbook with grouped Field study columns and scores for other assessments](docs/assets/markbook.png)](docs/assets/markbook.png)

### Appearance and smaller screens

Graphite Teal dark is the default. Choose from six colour schemes and use light, dark or system appearance. Your class colours stay independent of the theme.

| Lagoon in light mode | Compact Week view |
|:---:|:---:|
| [![Day planner and weekly panel in Lagoon light mode](docs/assets/light.png)](docs/assets/light.png) | [<img src="docs/assets/tablet-week.png" alt="Week view in a portrait tablet-sized browser viewport" width="200">](docs/assets/tablet-week.png) |

All screenshots use fictional teaching data. The tablet image shows a browser viewport. Physical iPad, Home Screen, Apple Pencil and classroom workflow checks are deferred to January 2027.

### A new academic year

Start fresh or select structures to reuse, such as bell schedules, room layouts, classes and assessment templates. Preview the changes before creating the year. Previous years remain accessible, and marks, lesson notes, reporting results and seating assignments stay in their original year.

## Your server, your data

Daybook runs on your own server. The React and TypeScript interface talks to a FastAPI backend. A central SQLite database manages accounts, and each teacher has a separate SQLite teaching database. SQLAlchemy and Alembic handle database access and migrations.

You control storage, access and recovery. Daybook supports encrypted backups, individual workspace restoration and complete installation recovery. You choose the schedule, retention, off-site destination and monitoring service. Keep recovery credentials separate from backups and practise restoring before relying on them.

No paid subscription or particular cloud provider is required. Daybook needs a connection to your server for editing. Only static application assets are cached for the web app.

## Getting started

1. **Prepare a host.** Use Linux amd64, Docker Engine with Compose, a local filesystem with reliable locking and an HTTPS reverse proxy. You’ll need Docker administration privileges, a dedicated filesystem identity, TLS certificates and network access to fetch the pinned build inputs.
2. **[Follow the installation guide](INSTALL.md).** Verify the release checksum, configure the public origin and private directories, build the image, initialise the installation and create the first administrator in a terminal.
3. **[Set up recovery](BACKUP.md).** Prepare the age encryption keys and separate authentication key, schedule backups and test an isolated restore. Review the [security guidance](SECURITY.md) before adding records.
4. **Set up your teaching workspace.** Create a teacher account in Settings, sign in and enter your terms, cycle anchor and bell times. Try one class with fictional students first.

For ongoing operation, see [maintenance, upgrades and rollback](INSTALL.md#maintenance), [recovery procedures](BACKUP.md) and the [release notes](RELEASE.md).

**Spreadsheet compatibility.** Native Excel checks cover the en-AU locale. Other locales remain unverified. Import CSV identifiers as text to preserve leading zeroes. Daybook refuses XLSX exports that would lose required numeric precision.

## Contributors

<a href="https://github.com/slowphase"><img src="https://avatars.githubusercontent.com/u/209427747?s=128" alt="slowphase on GitHub" width="64" height="64"></a>

**[@slowphase](https://github.com/slowphase)** created and maintains Daybook and is responsible for the concept, product design, specification, testing and project oversight.

To help with Daybook, read the [contribution guide](CONTRIBUTING.md). Please use fictional examples in reports and follow the [private reporting guidance](SECURITY.md) for security issues.

## Licence

Daybook is released under the [MIT licence](LICENSE). See [third-party licences and attributions](THIRD_PARTY_LICENSES.md) for the libraries, icons and tools it uses.
